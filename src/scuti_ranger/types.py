"""Shared types and errors for Ranger.

The concrete pages and results, the `Engine` protocol every fetcher satisfies, and the
exceptions the chain and the engines raise. Page content is untrusted data: errors hold no
file paths and no keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Page:
    url: str
    markdown: str
    status: int | None = None
    title: str = ""


@dataclass(frozen=True)
class Attempt:
    engine: str
    reason: str            # "error" | "empty" | "blocked" | "unavailable" | "timeout"


@dataclass(frozen=True)
class ReadResult:
    page: Page
    engine: str
    tried: tuple[Attempt, ...] = ()


@dataclass(frozen=True)
class CrawlResult:
    pages: tuple[Page, ...]
    engine: str
    complete: bool
    tried: tuple[Attempt, ...] = ()


class Engine(Protocol):
    name: str
    async def available(self) -> bool: ...
    async def read(self, url: str, timeout: float) -> Page: ...
    async def crawl(self, url: str, limit: int, timeout: float) -> tuple[list[Page], bool]: ...
    async def close(self) -> None: ...


class EngineError(Exception):
    """This engine failed; the chain may try the next one."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


class PageMissing(Exception):
    """The page answered 404 or 410; stop without trying the next engine."""

    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


class Refused(Exception):
    """The URL is not allowed; stop without trying the next engine."""

    def __init__(self, message: str = "") -> None:
        super().__init__(message)
        self.message = message


class AllFailed(Exception):
    """Every engine failed; `tried` records why."""

    def __init__(self, tried: tuple[Attempt, ...]) -> None:
        super().__init__(tried)
        self.tried = tried


@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str
    snippet: str = ""
    markdown: str = ""


class SearchError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
