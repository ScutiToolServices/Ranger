"""Detect challenge and block pages: Cloudflare, CAPTCHA, 403/429/503."""

from __future__ import annotations

from .types import Page

# A page shorter than this is treated as a challenge/interstitial page when it
# mentions challenge words. A long article that merely mentions them is not blocked.
_SHORT_PAGE_CHARS = 500

_CHALLENGE_WORDS = (
    "Just a moment",
    "Verify you are human",
    "access denied",
    "CAPTCHA",
)


def is_blocked(page: Page) -> bool:
    """True when `page` looks like a block or challenge page, not real content.

    A short page whose markdown mentions a challenge word is treated as blocked,
    but a long normal article that only mentions those words is not.
    """
    if page.status in (403, 429, 503):
        return True
    text = page.markdown or ""
    if len(text) < _SHORT_PAGE_CHARS and any(
        word.lower() in text.lower() for word in _CHALLENGE_WORDS
    ):
        return True
    return False
