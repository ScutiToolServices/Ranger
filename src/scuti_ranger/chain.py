"""Ranger: try several engines until one returns a readable page."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable, Sequence
from dataclasses import replace

from .blocked import is_blocked
from .netguard import check_url
from .search import SearxngSearch
from .types import (
    AllFailed,
    Attempt,
    CrawlResult,
    Engine,
    EngineError,
    Page,
    PageMissing,
    ReadResult,
    Refused,
    SearchError,
    SearchHit,
)

_MAX_READ_CHARS = 100_000
_PER_ENGINE_READ_SECONDS = 30.0
_MAX_HIT_CHARS = 20_000


def _cut(text: str) -> str:
    return text[:_MAX_READ_CHARS]


class Ranger:
    """Try engines in order until one returns usable Markdown."""

    def __init__(
        self,
        engines: Sequence[Engine] | None = None,
        allow_private: bool = False,
        clock: Callable[[], float] | None = None,
        searcher: SearxngSearch | None = None,
    ) -> None:
        if engines is None:
            # Imported lazily: engine modules pull in heavy (optional) deps such
            # as scrapling, so `import scuti_ranger` works without them.
            from .engines import default_engines

            engines = default_engines(allow_private=allow_private)
        self._engines = list(engines)
        self._allow_private = allow_private
        self._clock = clock or time.monotonic
        self._searcher = searcher

    async def search(self, query: str, limit: int = 5, topic: str = "general", read: int = 0,
                     timeout: float = 90.0) -> list[SearchHit]:
        """Search the web; also read the first `read` hits. Slow or failed reads never lose the hits."""
        if not self._searcher:
            raise SearchError("unavailable", "No searcher configured")
        deadline = self._clock() + timeout
        try:
            async with asyncio.timeout(timeout):
                hits = await self._searcher.search(query, limit, topic, timeout=timeout)
        except TimeoutError as exc:
            raise SearchError("timeout", "Search timed out") from exc
        slots = asyncio.Semaphore(2)

        async def fetch(hit: SearchHit) -> SearchHit:
            try:
                async with asyncio.timeout(deadline - self._clock()):
                    async with slots:
                        result = await self.read(hit.url, timeout=max(0.0, deadline - self._clock()))
            except Exception:  # refused, missing, failed or out of time: keep the hit without its page
                return hit
            return replace(hit, markdown=result.page.markdown[:_MAX_HIT_CHARS])

        count = max(0, read)
        return list(await asyncio.gather(*(fetch(hit) for hit in hits[:count]))) + hits[count:]

    async def read(self, url: str, timeout: float = 120.0) -> ReadResult:
        checked_url = await check_url(url, allow_private=self._allow_private)
        tried: list[Attempt] = []
        engines = self._engines
        last = len(engines) - 1
        deadline = self._clock() + timeout
        for index, engine in enumerate(engines):
            if not await engine.available():
                tried.append(Attempt(engine=engine.name, reason="unavailable"))
                continue
            remaining = deadline - self._clock()
            if index < last:
                engine_timeout = min(_PER_ENGINE_READ_SECONDS, remaining)
            else:
                engine_timeout = remaining
            if engine_timeout <= 0:
                tried.append(Attempt(engine=engine.name, reason="timeout"))
                continue
            try:
                page = await engine.read(checked_url, engine_timeout)
            except PageMissing:
                raise
            except EngineError as error:
                tried.append(Attempt(engine=engine.name, reason=error.reason))
                continue
            if not page.markdown:
                tried.append(Attempt(engine=engine.name, reason="empty"))
                continue
            if is_blocked(page):
                tried.append(Attempt(engine=engine.name, reason="blocked"))
                continue
            return ReadResult(
                page=Page(
                    url=page.url,
                    markdown=_cut(page.markdown),
                    status=page.status,
                    title=page.title,
                ),
                engine=engine.name,
                tried=tuple(tried),
            )
        raise AllFailed(tried=tuple(tried))

    async def crawl(
        self, url: str, limit: int = 20, timeout: float = 300.0
    ) -> CrawlResult:
        checked_url = await check_url(url, allow_private=self._allow_private)
        tried: list[Attempt] = []
        engines = self._engines
        deadline = self._clock() + timeout
        for index, engine in enumerate(engines):
            if not await engine.available():
                tried.append(Attempt(engine=engine.name, reason="unavailable"))
                continue
            remaining = deadline - self._clock()
            if remaining <= 0:
                tried.append(Attempt(engine=engine.name, reason="timeout"))
                continue
            try:
                pages, complete = await engine.crawl(checked_url, limit, remaining)
            except PageMissing:
                raise
            except EngineError as error:
                tried.append(Attempt(engine=engine.name, reason=error.reason))
                continue
            good = [
                Page(url=p.url, markdown=_cut(p.markdown), status=p.status, title=p.title)
                for p in pages
                if p.markdown and not is_blocked(p)
            ]
            if good:
                return CrawlResult(
                    pages=tuple(good),
                    engine=engine.name,
                    complete=complete,
                    tried=tuple(tried),
                )
            tried.append(Attempt(engine=engine.name, reason="empty"))
        raise AllFailed(tried=tuple(tried))

    async def close(self) -> None:
        for engine in self._engines:
            with contextlib.suppress(Exception):
                await engine.close()
        if self._searcher:
            with contextlib.suppress(Exception):
                await self._searcher.close()
