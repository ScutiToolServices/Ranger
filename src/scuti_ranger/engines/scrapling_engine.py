"""Scrapling engine: a reused headless browser through the guard proxy.

One `AsyncStealthySession` (Chromium) is shared by every read and crawl, so a crawl is a
breadth-first loop over a single reused session rather than Scrapling's spider classes. The
browser is launched headless with Cloudflare solving on, QUIC off, WebRTC forced through the
proxy, and Chromium's loopback bypass removed, so local and private addresses go through
the guard proxy too.
"""

from __future__ import annotations

import asyncio
import os
import re
from collections import deque
from contextlib import suppress
from pathlib import Path
from time import monotonic
from urllib.parse import urldefrag, urljoin, urlsplit

from scuti_ranger.proxy import GuardProxy
from scuti_ranger.types import EngineError, Page, PageMissing

_PAGE_CHARS = 100_000
_PER_PAGE_CAP = 90.0  # seconds a single page may take during a crawl
_BROWSER_DIRS = ("chromium-*", "chromium_headless_shell-*")
# QUIC is UDP and skips the proxy. `<-loopback>` removes Chromium's built-in bypass of local and
# link-local addresses; an empty list would restore it.
_GUARD_FLAGS = ("--disable-quic", "--proxy-bypass-list=<-loopback>")
_BINARY = re.compile(r"\.(7z|avi|bin|bmp|css|dmg|docx?|exe|gif|gz|ico|iso|jpe?g|js|mov|mp[34]|pdf|png|pptx?|rar|"
                     r"svg|tar|tiff?|wav|webm|webp|woff2?|xlsx?|zip)$", re.IGNORECASE)


class ScraplingEngine:
    """A stealth browser fetcher behind the shared guard proxy."""

    name = "scrapling"

    def __init__(self, proxy: GuardProxy, max_concurrent: int = 1) -> None:
        self._proxy = proxy
        self._max_concurrent = max(1, int(max_concurrent))
        self._semaphore = asyncio.Semaphore(self._max_concurrent)
        self._session = None
        self._session_started = False
        self._session_lock = asyncio.Lock()
        self._available: bool = False
        self._available_checked = False

    async def available(self) -> bool:
        """False when scrapling itself or its browser is missing (cached after the first check)."""
        if self._available_checked:
            return self._available

        def probe() -> bool:
            try:
                import scrapling  # noqa: F401
                import patchright  # noqa: F401
            except Exception:
                return False
            return _browser_present()

        self._available = await asyncio.to_thread(probe)
        self._available_checked = True
        return self._available

    async def read(self, url: str, timeout: float) -> Page:
        async with self._semaphore:
            response = await self._fetch(url, timeout)
            if response.status in (404, 410):
                raise PageMissing(response.status)
            return Page(url=response.url, markdown=self._to_markdown(response),
                       status=response.status, title=self._title(response))

    async def crawl(self, url: str, limit: int, timeout: float) -> tuple[list[Page], bool]:
        """A breadth-first crawl of one host, at most `limit` pages, over a single reused session."""
        limit = max(1, int(limit))
        start_host = urlsplit(url).hostname
        pages: list[Page] = []
        complete = True
        if not start_host:
            return pages, complete

        async with self._semaphore:
            deadline = monotonic() + timeout
            frontier: deque[tuple[str, bool]] = deque([(url, True)])
            visited: set[str] = {url}
            while frontier and len(pages) < limit:
                if monotonic() >= deadline:
                    complete = False
                    break
                current, is_start = frontier.popleft()
                if urlsplit(current).hostname != start_host:
                    continue
                try:
                    response = await self._fetch(current, min(_PER_PAGE_CAP, deadline - monotonic()))
                except EngineError:
                    continue  # an unreachable page is dropped; the crawl keeps going
                if response.status in (404, 410):
                    if is_start:
                        raise PageMissing(response.status)
                    continue
                markdown = self._to_markdown(response)
                if not markdown:
                    continue
                pages.append(Page(url=response.url, markdown=markdown, status=response.status,
                                  title=self._title(response)))
                if len(pages) >= limit:
                    break
                for link in self._links(response, start_host):
                    if link not in visited:
                        visited.add(link)
                        frontier.append((link, False))
        return pages, complete

    async def close(self) -> None:
        if self._session is not None:
            with suppress(Exception):
                await self._session.close()
            self._session = None
            self._session_started = False

    # --- internals ----------------------------------------------------------

    async def _ensure_session(self) -> None:
        async with self._session_lock:
            await self._start_session()

    async def _start_session(self) -> None:
        if self._session_started:
            return
        from scrapling.engines._browsers._stealth import AsyncStealthySession

        try:
            self._session = AsyncStealthySession(
                headless=True,
                block_webrtc=True,
                disable_resources=True,
                max_pages=self._max_concurrent,
                proxy=await self._proxy.start(),
                extra_flags=list(_GUARD_FLAGS),
            )
            await self._session.start()
            self._session_started = True
        except Exception as e:
            raise EngineError("unavailable", f"the browser could not be started ({type(e).__name__})") from None

    async def _fetch(self, url: str, seconds: float):
        await self._ensure_session()
        ms = max(1000, int(seconds * 1000))
        try:
            return await asyncio.wait_for(
                self._session.fetch(url, solve_cloudflare=True, timeout=ms),
                timeout=seconds + 30,
            )
        except asyncio.TimeoutError:
            raise EngineError("timeout", "the page did not answer in time") from None
        except Exception as e:
            reason = "timeout" if "timeout" in type(e).__name__.lower() else "unavailable"
            raise EngineError(reason, f"the page could not be loaded ({type(e).__name__})") from None

    @staticmethod
    def _to_markdown(response) -> str:
        text = ""
        try:
            text = response.markdown(main_content_only=True)
        except Exception:
            try:
                text = response.get_all_text()
            except Exception:
                text = ""
        return (text or "").strip()[:_PAGE_CHARS]

    @staticmethod
    def _title(response) -> str:
        node = response.css("title").first
        return (node.text or "").strip() if node is not None else ""

    @staticmethod
    def _links(response, host: str):
        for anchor in response.css("a[href]"):
            href = (anchor.attrib.get("href", "") or "").strip()
            if not href or href.startswith(("#", "mailto:", "javascript:", "data:")):
                continue
            joined = urldefrag(urljoin(response.url, href)).url
            parts = urlsplit(joined)
            if parts.scheme in ("http", "https") and parts.hostname == host and not _BINARY.search(parts.path):
                yield joined


def _browser_cache_dirs() -> list[Path]:
    dirs: list[Path] = []
    override = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if override:
        dirs.append(Path(override))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "ms-playwright")
    dirs.append(Path.home() / ".cache" / "ms-playwright")
    return dirs


def _browser_present() -> bool:
    for base in _browser_cache_dirs():
        if not base.is_dir():
            continue
        for pattern in _BROWSER_DIRS:
            for candidate in base.glob(f"{pattern}/*/chrome*"):
                if candidate.is_file():
                    return True
    return False
