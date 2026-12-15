"""scuti_ranger: read and crawl web pages with several engines."""

from __future__ import annotations

from .blocked import is_blocked
from .chain import AllFailed, EngineError, PageMissing, Ranger, Refused
from .search import SearxngSearch
from .types import Attempt, CrawlResult, Engine, Page, ReadResult, SearchError, SearchHit

__all__ = [
    "Ranger",
    "Page",
    "Attempt",
    "ReadResult",
    "CrawlResult",
    "Engine",
    "EngineError",
    "PageMissing",
    "Refused",
    "AllFailed",
    "is_blocked",
    "SearxngSearch",
    "SearchHit",
    "SearchError",
]
