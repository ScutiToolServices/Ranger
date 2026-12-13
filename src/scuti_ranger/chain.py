"""Ranger: try several engines until one returns a readable page."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Sequence

from .blocked import is_blocked
from .netguard import check_url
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
)

_MAX_READ_CHARS = 100_000
_PER_ENGINE_READ_SECONDS = 30.0


def _cut(text: str) -> str:
    return text[:_MAX_READ_CHARS]


class Ranger:
    """Try engines in order until one returns usable Markdown."""

    def __init__(
        self,
        engines: Sequence[Engine] | None = None,
        allow_private: bool = False,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if engines is None:
            # Imported lazily: engine modules pull in heavy (optional) deps such
            # as scrapling, so `import scuti_ranger` works without them.
            from .engines import default_engines

            engines = default_engines(allow_private=allow_private)
        self._engines = list(engines)
        self._allow_private = allow_private
        self._clock = clock or time.monotonic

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
