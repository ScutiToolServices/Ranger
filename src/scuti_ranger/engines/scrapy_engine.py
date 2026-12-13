"""Scrapy engine: one child process per job, every request through the guard proxy."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from contextlib import suppress
from pathlib import Path

from scuti_ranger.proxy import GuardProxy
from scuti_ranger.types import EngineError, Page, PageMissing

_PAGE_CHARS = 100_000
_WORKER = Path(__file__).resolve().with_name("scrapy_worker.py")


class ScrapyEngine:
    """Runs a Scrapy crawl in a child process, all traffic through the shared guard proxy."""

    name = "scrapy"

    def __init__(self, proxy: GuardProxy) -> None:
        self._proxy = proxy

    async def available(self) -> bool:
        try:
            return await asyncio.to_thread(_scrapy_present)
        except Exception:
            return False

    async def read(self, url: str, timeout: float) -> Page:
        result = await self._run("read", url, 1, timeout)
        if result.get("missing"):
            raise PageMissing(result["missing"])
        if result.get("error"):
            raise EngineError(result["error"], result.get("detail") or "the page could not be read")
        pages = result.get("pages") or []
        if pages:
            page = pages[0]
            return Page(url=page.get("url", url), markdown=(page.get("markdown") or "")[:_PAGE_CHARS],
                       status=page.get("status"), title=page.get("title") or "")
        # The page loaded but held no readable text: hand an empty page to the chain.
        return Page(url=url, markdown="", status=None)

    async def crawl(self, url: str, limit: int, timeout: float) -> tuple[list[Page], bool]:
        result = await self._run("crawl", url, limit, timeout)
        if result.get("missing"):
            raise PageMissing(result["missing"])
        if result.get("error"):
            raise EngineError(result["error"], result.get("detail") or "the crawl could not start")
        pages = [
            Page(url=p.get("url", ""), markdown=(p.get("markdown") or "")[:_PAGE_CHARS],
                 status=p.get("status"), title=p.get("title") or "")
            for p in (result.get("pages") or [])
        ]
        return pages, not result.get("partial", False)

    async def close(self) -> None:
        # Job processes are reaped by _run; only the shared proxy persists, and closing it twice is safe.
        await self._proxy.close()

    async def _run(self, operation: str, url: str, limit: int, timeout: float) -> dict:
        job = json.dumps({"operation": operation, "url": url, "limit": limit, "timeout": timeout,
                          "proxy": await self._proxy.start()}).encode("utf-8")
        process = await asyncio.create_subprocess_exec(
            sys.executable, str(_WORKER),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, _err = await asyncio.wait_for(process.communicate(job), timeout)
        except asyncio.TimeoutError:
            process.kill()
            with suppress(Exception):
                await process.wait()
            raise EngineError("timeout", "the scrape did not finish in time") from None
        except asyncio.CancelledError:
            process.kill()
            raise
        if process.returncode != 0:
            raise EngineError("error", "the scrape process failed")
        try:
            return json.loads(out.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            raise EngineError("error", "the scrape process returned no answer") from None


def _scrapy_present() -> bool:
    return importlib.util.find_spec("scrapy") is not None
