"""Firecrawl's v2 API engine: built-in (`firecrawl-local` child process) and remote.

The built-in engine starts `firecrawl-local serve` on a free loopback port on
first use and stops it on `close`; the remote engine talks to an existing
server. Both speak the same v2 API. Page content is untrusted data: the page's
own status decides `PageMissing` and error cases, and the token never reaches
errors or logs.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from urllib.parse import quote

import httpx

from scuti_ranger.engines.firecrawl_process import FirecrawlProcess
from scuti_ranger.types import EngineError, Page, PageMissing

MISSING_STATUSES = (404, 410)
POLL_SECONDS = 2.0
MIN_REQUEST_SECONDS = 5.0
HEALTH_SECONDS = 3.0


class FirecrawlEngine:
    """One Firecrawl server. Build it with `builtin` or `remote`."""

    name = "firecrawl"

    def __init__(self, *, base_url: str, token: str = "",
                 process: FirecrawlProcess | None = None, command: str | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._process = process
        self._command = command
        self._client: httpx.AsyncClient | None = None

    @classmethod
    def builtin(cls, allow_private: bool = False, command: str = "firecrawl-local") -> FirecrawlEngine:
        process = FirecrawlProcess(command=command, allow_private=allow_private)
        return cls(base_url=process.base_url, process=process, command=command)

    @classmethod
    def remote(cls, base_url: str, token: str = "") -> FirecrawlEngine:
        return cls(base_url=base_url, token=token)

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=self._base_url, trust_env=False)
        return self._client

    async def available(self) -> bool:
        if self._command is not None and shutil.which(self._command) is None:
            return False
        if self._process is not None:
            await self._process.restart_if_exited()
        return await self._healthy()

    async def _healthy(self) -> bool:
        try:
            response = await self.client.get("/health", timeout=HEALTH_SECONDS)
        except httpx.HTTPError:
            return False
        return response.status_code == 200

    async def read(self, url: str, timeout: float) -> Page:
        if self._process is not None:
            await self._process.restart_if_exited()
        reply = await self._request("POST", "/v2/scrape",
                                    {"url": url, "formats": ["markdown"], "onlyMainContent": True}, timeout)
        data = reply.get("data") or {}
        meta = data.get("metadata") or {}
        status = meta.get("statusCode")
        if status in MISSING_STATUSES:
            raise PageMissing(status)
        if isinstance(status, int) and status >= 400:
            raise EngineError("error", f"{self.name}: the page answered {status}")
        return Page(url, data.get("markdown") or "",
                    status=status if isinstance(status, int) else None,
                    title=meta.get("title") or "")

    async def crawl(self, url: str, limit: int, timeout: float) -> tuple[list[Page], bool]:
        if self._process is not None:
            await self._process.restart_if_exited()
        body = {"url": url, "limit": limit,
                "scrapeOptions": {"formats": ["markdown"], "onlyMainContent": True}}
        data = await self._request("POST", "/v2/crawl", body, timeout)
        job = data.get("id")
        if not job:
            raise EngineError("error", f"{self.name} did not return a crawl id")
        path = f"/v2/crawl/{quote(str(job), safe='')}"
        deadline = time.monotonic() + timeout
        items: list[dict] = []
        status = "scraping"
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                state = await self._request("GET", path, None, max(remaining, MIN_REQUEST_SECONDS))
                status = state.get("status", "scraping")
                items = state.get("data") or items
                if status != "scraping":
                    break
                await asyncio.sleep(min(POLL_SECONDS, remaining))
        except asyncio.CancelledError:
            await self._cancel(path)
            raise
        complete = status == "completed"
        pages = self._pages(items)
        statuses = [(item.get("metadata") or {}).get("statusCode") for item in items]
        if complete and statuses and all(code in MISSING_STATUSES for code in statuses):
            raise PageMissing(statuses[0])
        if not pages and not complete:
            await self._cancel(path)
        return (pages, complete)

    @staticmethod
    def _pages(items: list[dict]) -> list[Page]:
        pages: list[Page] = []
        for item in items:
            meta = item.get("metadata") or {}
            code = meta.get("statusCode")
            text = item.get("markdown") or ""
            if text.strip() and not (isinstance(code, int) and code >= 400):
                pages.append(Page(meta.get("sourceURL") or meta.get("url") or "(unknown address)",
                                  text,
                                  status=code if isinstance(code, int) else None,
                                  title=meta.get("title") or ""))
        return pages

    async def _cancel(self, path: str) -> None:
        try:
            await self._request("DELETE", path, None, MIN_REQUEST_SECONDS)
        except EngineError:
            pass

    async def _request(self, method: str, path: str, body: dict | None, timeout: float) -> dict:
        headers: dict[str, str] = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            response = await self.client.request(method, path, json=body, headers=headers, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise EngineError("timeout", f"{self.name} timed out") from exc
        except httpx.HTTPError as exc:
            raise EngineError("unavailable", f"{self.name} could not be reached") from exc
        try:
            data = response.json()
        except ValueError:
            raise EngineError("error", f"{self.name} sent an unreadable reply")
        if not isinstance(data, dict):
            raise EngineError("error", f"{self.name} sent an unreadable reply")
        if data.get("success") is False:
            error = str(data.get("error") or "unknown error")
            raise EngineError("error", f"{self.name} failed: {error[:200]}")
        return data

    async def close(self) -> None:
        if self._process is not None:
            await self._process.stop()
            self._process = None
        if self._client is not None:
            await self._client.aclose()
            self._client = None
