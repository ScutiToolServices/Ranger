"""Guard proxy: an HTTP/CONNECT proxy that only reaches addresses the guard has checked.

Binds to 127.0.0.1 on a random port. For every request it resolves the target host
itself, refuses if any of the addresses is not allowed, and opens the connection to
an address it actually checked (not a name that could re-resolve). Plain HTTP is
forwarded and CONNECT is tunnelled. It caps request headers and closes idle
connections.
"""

from __future__ import annotations

import asyncio
import ipaddress
from contextlib import suppress
from urllib.parse import urlsplit

from scuti_ranger.netguard import is_public_ip, resolve_host
from scuti_ranger.types import Refused

# The proxy is a pure guard; it must not be published to the network.
_BIND_HOST = "127.0.0.1"
_MAX_HEAD_BYTES = 16 * 1024  # limit on the request head
_IDLE_TIMEOUT = 30.0  # idle connections are closed
_CONNECT_TIMEOUT = 15.0
_RELAY_CHUNK = 64 * 1024

_STATUS_OK = b"HTTP/1.1 200 Connection Established\r\n\r\n"
_REFUSED = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_TOO_LARGE = b"HTTP/1.1 431 Request Header Fields Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_BAD_REQUEST = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_BAD_GATEWAY = b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


class GuardProxy:
    """A loopback-only HTTP/CONNECT proxy bound to the address guard."""

    def __init__(self, allow_private: bool = False):
        self._allow_private = allow_private
        self._server: asyncio.AbstractServer | None = None
        self._port: int | None = None
        self._active: set[asyncio.Task] = set()
        self._start_lock = asyncio.Lock()

    async def start(self) -> str:
        """Start the proxy (idempotent) and return its http:// URL on 127.0.0.1."""
        async with self._start_lock:
            if self._server is None:
                self._server = await asyncio.start_server(self._handle_client, _BIND_HOST, 0)
                self._port = self._server.sockets[0].getsockname()[1]
        return f"http://{_BIND_HOST}:{self._port}"

    async def close(self) -> None:
        """Stop the proxy and drop any in-flight connections."""
        server, self._server = self._server, None
        if server is not None:
            server.close()
        for task in list(self._active):
            task.cancel()
        if self._active:
            await asyncio.gather(*self._active, return_exceptions=True)
        self._active.clear()
        if server is not None:
            await server.wait_closed()
        self._port = None

    # --- internals ----------------------------------------------------------

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._active.add(task)
        try:
            await self._serve(reader, writer)
        except Exception:  # per-connection errors must not take the server down
            pass
        finally:
            self._active.discard(task)
            with suppress(Exception):
                writer.close()
                await writer.wait_closed()

    async def _serve(self, reader, writer) -> None:
        head = await self._read_head(reader, writer)
        if head is None:
            return  # idle, too large, or the client went away
        method, target, version, head_bytes = head
        if method == "CONNECT":
            await self._do_connect(reader, writer, target, version)
        else:
            await self._do_forward(reader, writer, method, target, version, head_bytes)

    async def _read_head(self, reader, writer):
        """The request head: (METHOD, target, version, raw head bytes), or None on refusal/idle."""
        buffer = b""
        while True:
            try:
                line = await asyncio.wait_for(reader.readline(), _IDLE_TIMEOUT)
            except (asyncio.TimeoutError, ConnectionError, OSError):
                return None
            if not line:
                return None  # client closed with no request
            buffer += line
            if len(buffer) > _MAX_HEAD_BYTES:
                await self._respond(writer, _TOO_LARGE)
                return None
            if line in (b"\r\n", b"\n"):
                break
        first_line = buffer.split(b"\n", 1)[0].rstrip(b"\r")
        parts = first_line.decode("latin-1").split(" ", 2)
        if len(parts) < 2:
            await self._respond(writer, _BAD_REQUEST)
            return None
        method = parts[0].upper()
        target = parts[1]
        version = parts[2] if len(parts) == 3 else "HTTP/1.1"
        return method, target, version, buffer

    async def _do_connect(self, reader, writer, target, version) -> None:
        """CONNECT host:port — tunnel the connection after checking the address."""
        host, port = self._split_authority(target)
        if host is None or port is None:
            await self._respond(writer, _BAD_REQUEST)
            return
        ip = await self._checked_address(host, port)
        if ip is None:
            await self._respond(writer, _REFUSED)
            return
        try:
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(ip, port), _CONNECT_TIMEOUT)
        except (OSError, asyncio.TimeoutError, Refused):
            await self._respond(writer, _BAD_GATEWAY)
            return
        await self._respond(writer, _STATUS_OK)
        # Relay both directions until either end closes.
        await asyncio.gather(
            self._pipe(reader, up_writer),  # client -> origin
            self._pipe(up_reader, writer),  # origin -> client
        )

    async def _do_forward(self, reader, writer, method, target, version, head_bytes) -> None:
        """Plain HTTP: forward the request to the origin and stream the response back."""
        host, port, path = self._parse_forward_target(target, head_bytes)
        if host is None:
            await self._respond(writer, _BAD_REQUEST)
            return
        ip = await self._checked_address(host, port)
        if ip is None:
            await self._respond(writer, _REFUSED)
            return
        try:
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(ip, port), _CONNECT_TIMEOUT)
        except (OSError, asyncio.TimeoutError, Refused):
            await self._respond(writer, _BAD_GATEWAY)
            return
        request = self._rebuild_request(method, path, host, port, version, head_bytes)
        up_writer.write(request)
        content_length = self._content_length(head_bytes)
        if content_length > 0:
            try:
                up_writer.write(await asyncio.wait_for(reader.readexactly(content_length), _IDLE_TIMEOUT))
            except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError):
                pass
        await up_writer.drain()
        # Connection: close is set on the request, so the origin closes after the body: relay to EOF.
        await self._pipe(up_reader, writer)
        with suppress(Exception):
            up_writer.close()
            await up_writer.wait_closed()

    async def _checked_address(self, host: str, port: int) -> str | None:
        """A single allowed address to connect to, or None if the host may not be reached."""
        try:
            ipaddress.ip_address(host)
            addresses = [host]
        except ValueError:
            addresses = await asyncio.get_running_loop().run_in_executor(None, resolve_host, host)
        if not addresses:
            return None
        if not self._allow_private and port not in (80, 443):
            return None
        allowed = [a for a in addresses if self._allow_private or is_public_ip(a)]
        if len(allowed) != len(addresses):
            return None  # some address is not allowed -> refuse the whole host
        return allowed[0]

    def _split_authority(self, target: str) -> tuple[str | None, int | None]:
        """CONNECT target `host:port` -> (host, port), defaulting the port to 443."""
        host, _, port = target.rpartition(":")
        if not host:
            return None, None
        port = int(port) if port.isdigit() else 443
        return host.strip("[]"), port

    def _parse_forward_target(self, target: str, head_bytes: bytes) -> tuple[str | None, int, str]:
        """A forward-proxy request target -> (host, port, origin-form path)."""
        if target.startswith(("http://", "https://")):
            parts = urlsplit(target)
            host = parts.hostname or ""
            port = parts.port or (443 if parts.scheme == "https" else 80)
            path = parts.path or "/"
            if parts.query:
                path = f"{path}?{parts.query}"
            return host or None, port, path
        # Origin-form path: the host comes from the Host header.
        host, port, _ = self._host_header(head_bytes)
        return host, port, target

    def _host_header(self, head_bytes: bytes) -> tuple[str | None, int, str]:
        for line in head_bytes.split(b"\r\n"):
            if line.lower().startswith(b"host:"):
                value = line.split(b":", 1)[1].strip().decode("latin-1", "replace")
                host, _, port = value.rpartition(":")
                if host:
                    return host, (int(port) if port.isdigit() else 80), value
                break
        return None, 80, ""

    def _content_length(self, head_bytes: bytes) -> int:
        for line in head_bytes.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                try:
                    return int(line.split(b":", 1)[1].strip())
                except ValueError:
                    return 0
        return 0

    def _rebuild_request(self, method, path, host, port, version, head_bytes) -> bytes:
        """The request for the origin: origin-form target, a Host, and Connection: close."""
        head_lines = head_bytes.split(b"\r\n")
        out = [f"{method} {path} {version}".encode("latin-1")]
        host_seen = connection_seen = False
        for line in head_lines[1:]:
            if not line.strip():
                continue
            low = line.lower()
            if low.startswith(b"proxy-"):
                continue  # proxy-specific headers do not reach the origin
            if low.startswith(b"connection:"):
                out.append(b"Connection: close")
                connection_seen = True
                continue
            if low.startswith(b"host:"):
                host_seen = True
            out.append(line)
        if not connection_seen:
            out.append(b"Connection: close")
        if not host_seen:
            host_value = host if port in (80, 443) else f"{host}:{port}"
            out.append(f"Host: {host_value}".encode("latin-1"))
        return b"\r\n".join(out) + b"\r\n\r\n"

    async def _pipe(self, reader, writer) -> None:
        """Copy bytes from reader to writer until EOF or an error, then close writer."""
        try:
            while True:
                chunk = await reader.read(_RELAY_CHUNK)
                if not chunk:
                    break
                writer.write(chunk)
                await writer.drain()
        except (ConnectionError, OSError, asyncio.IncompleteReadError, asyncio.CancelledError):
            pass
        finally:
            with suppress(Exception):
                writer.close()
                await writer.wait_closed()

    async def _respond(self, writer, data: bytes) -> None:
        with suppress(Exception):
            writer.write(data)
            await writer.drain()
