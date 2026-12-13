"""Default engines for Ranger, imported lazily so `scrapling` is optional.

Importing `scuti_ranger` must work without `scrapling` installed, so the engine
modules are only imported here, when `Ranger` builds its default engines.
"""

from __future__ import annotations

from ..proxy import GuardProxy
from ..types import Engine


def default_engines(*, allow_private: bool = False) -> list[Engine]:
    """Built-in Firecrawl, then Scrapy and Scrapling sharing one GuardProxy."""
    from .firecrawl import FirecrawlEngine
    from .scrapy_engine import ScrapyEngine
    from .scrapling_engine import ScraplingEngine

    proxy = GuardProxy(allow_private=allow_private)
    return [
        FirecrawlEngine.builtin(allow_private=allow_private),
        ScrapyEngine(proxy),
        ScraplingEngine(proxy, max_concurrent=1),
    ]
