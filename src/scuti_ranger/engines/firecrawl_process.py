"""Child process running `firecrawl-local serve` for the built-in Firecrawl engine."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from collections.abc import Mapping
from contextlib import suppress

import httpx

logger = logging.getLogger(__name__)

HEALTH_SECONDS = 5.0
POLL_SECONDS = 0.5
STOP_SECONDS = 10.0


def free_port() -> int:
    """Return a currently unused TCP port on loopback."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class FirecrawlProcess:
    """`firecrawl-local serve` as a child process, started on first use.

    The child inherits no `FIRECRAWL_` variables except `FIRECRAWL_CHROME_PATH`,
    and always gets `FIRECRAWL_CLOUD=off`. It is restarted when it exits and
    stopped on `stop`.
    """

    def __init__(self, command: str = "firecrawl-local", port: int | None = None,
                 allow_private: bool = False,
                 base_env: Mapping[str, str] | None = None) -> None:
        self._command = [command, "serve", "--host", "127.0.0.1", "--port", str(port or free_port())]
        if allow_private:
            self._command.append("--allow-private")
        env = dict(os.environ if base_env is None else base_env)
        self._env = {name: value for name, value in env.items()
                     if not name.startswith("FIRECRAWL_") or name == "FIRECRAWL_CHROME_PATH"}
        self._env["FIRECRAWL_CLOUD"] = "off"
        self._port = int(self._command[-1])
        self._process: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def start(self) -> None:
        """Start the child and wait until /health answers."""
        if self.running:
            return
        if self._process is not None:
            self._process = None
        try:
            self._process = await asyncio.create_subprocess_exec(*self._command, env=self._env)
        except OSError:
            self._process = None
            logger.exception("Firecrawl local could not start")
            return
        try:
            await asyncio.wait_for(self._wait_healthy(), timeout=HEALTH_SECONDS)
        except asyncio.TimeoutError:
            await self.stop()
            logger.warning("Firecrawl local did not become healthy")

    async def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=STOP_SECONDS)
        except asyncio.TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()

    async def restart_if_exited(self) -> None:
        """Start the child if it is not running (first use or after an exit)."""
        async with self._lock:  # two first calls must not start two children
            await self.start()

    async def _wait_healthy(self) -> None:
        async with httpx.AsyncClient(trust_env=False) as client:
            while True:
                try:
                    response = await client.get(f"{self.base_url}/health", timeout=2.0)
                except httpx.HTTPError:
                    response = None
                if response is not None and response.status_code == 200:
                    return
                if self._process is not None and self._process.returncode is not None:
                    return
                await asyncio.sleep(POLL_SECONDS)
