"""Which web addresses Ranger may open: public http(s) hosts only (SSRF guard).

The address check is copied from Citadel Armory's `public_address.py` (read only);
it is adapted to be async and to raise `Refused` instead of `ValueError`. Blocking
name lookups are run off the event loop.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

from scuti_ranger.types import Refused

MAX_URL_LENGTH = 2048
# What the default (public-only) guard allows as a port: no explicit port or 80/443.
ALLOWED_PORTS = (None, 80, 443)

_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")
_IPV4_COMPATIBLE = ipaddress.IPv6Network("::/96")


def _embedded_ipv4(address: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    """The IPv4 address hidden in an IPv4-mapped, NAT64 or IPv4-compatible IPv6 address."""
    if address.ipv4_mapped is not None:
        return address.ipv4_mapped
    if address in _NAT64 or (address in _IPV4_COMPATIBLE and int(address) > 1):  # not :: or ::1
        return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return None


def is_public_ip(ip: str) -> bool:
    """True only for globally routable unicast addresses; IPv4 embedded in IPv6 is unwrapped first."""
    try:
        address = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        embedded = _embedded_ipv4(address)
        if embedded is not None:
            address = embedded
    return address.is_global and not address.is_multicast


def resolve_host(host: str) -> list[str]:
    """Every address `host` maps to now: a literal IP is its own list, a name is resolved.

    Blocking: run it off the event loop.
    """
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return [str(info[4][0]) for info in infos]


def _addresses_allowed(host: str, allow_private: bool) -> bool:
    """True when every address the host currently resolves to may be opened."""
    addresses = resolve_host(host)
    if not addresses:
        return False
    if allow_private:
        return True
    return all(is_public_ip(address) for address in addresses)


def check_url_blocking(
    url: str,
    allow_private: bool = False,
    ports: tuple[int | None, ...] = ALLOWED_PORTS,
) -> str:
    """The trimmed URL when it is a web address every address of which may be opened; else Refused.

    Blocking (it resolves the host): run it off the event loop. `ports` is only applied when
    `allow_private` is off; with `allow_private` on, any port is allowed.
    """
    url = (url or "").strip()
    if len(url) > MAX_URL_LENGTH:
        raise Refused("url is too long")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Refused(f"url is not a valid address: {url!r}") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Refused(f"url must start with http:// or https://, not {url!r}")
    if parts.username or parts.password:
        raise Refused("url must not hold a user name or password")
    if not allow_private and port not in ports:
        raise Refused("url may only use the standard web ports 80 and 443")
    host = parts.hostname
    if not _addresses_allowed(host, allow_private):
        raise Refused(f"the host of {url!r} is not a public web address")
    return url


async def check_url(url: str, allow_private: bool = False) -> str:
    """`check_url_blocking` off the event loop; the interface the rest of the package uses."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: check_url_blocking(url, allow_private),
    )
