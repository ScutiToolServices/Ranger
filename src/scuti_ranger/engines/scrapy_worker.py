"""Runs one Scrapy job in its own process: a JSON job on stdin, a JSON answer on stdout.

Every request (the first, each link, each redirect, and the robots.txt lookup) is sent
through the guard proxy given in the job, so the address guard and the size limits apply
to the actual bytes. The Markdown conversion and link collection are copied from Citadel
Armory's web-research worker (read only)."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Collection
from dataclasses import dataclass, field
from urllib.parse import urldefrag, urlsplit

import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.downloadermiddlewares.httpproxy import HttpProxyMiddleware
from scrapy.exceptions import CloseSpider, IgnoreRequest
from scrapy.http import HtmlResponse, TextResponse

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_PAGE_CHARS = 100_000
MAX_DEPTH = 3
USER_AGENT = "ScutiRanger/1.0 (web research)"
_DROPPED_TAGS = ("script", "style", "nav", "footer", "noscript", "template", "svg")
_BINARY = re.compile(r"\.(7z|avi|bin|bmp|css|dmg|docx?|exe|gif|gz|ico|iso|jpe?g|js|mov|mp[34]|pdf|png|pptx?|rar|"
                     r"svg|tar|tiff?|wav|webm|webp|woff2?|xlsx?|zip)$", re.IGNORECASE)


@dataclass
class Job:
    operation: str            # "read" (one page) or "crawl" (breadth first up to `limit`)
    url: str
    limit: int
    timeout: float
    proxy: str = ""
    host: str = ""
    pages: list[dict] = field(default_factory=list)
    queued: set[str] = field(default_factory=set)
    seen: set[str] = field(default_factory=set)
    missing: int | None = None
    error: str | None = None
    detail: str = ""

    def fail(self, error: str, detail: str) -> None:
        self.error, self.detail = error, detail


class ProxyMiddleware:
    """Send every request through the guard proxy: the first page, links, redirects and robots.txt."""

    def __init__(self, proxy_url: str) -> None:
        self.proxy_url = proxy_url

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings.get("PROXY_URL", ""))

    def process_request(self, request, spider) -> None:
        if self.proxy_url and "proxy" not in request.meta:
            request.meta["proxy"] = self.proxy_url


def _markdown(response) -> tuple[str, str]:
    """(title, text) of a text response; HTML becomes Markdown without scripts, styles and furniture."""
    if not isinstance(response, TextResponse):
        return "", ""
    if not isinstance(response, HtmlResponse):
        return "", response.text[:MAX_PAGE_CHARS]
    from bs4 import BeautifulSoup
    from markdownify import MarkdownConverter

    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(_DROPPED_TAGS):
        tag.decompose()
    text = MarkdownConverter(heading_style="ATX").convert_soup(soup.body or soup)
    return title, re.sub(r"\n\s*\n+", "\n\n", text).strip()[:MAX_PAGE_CHARS]


def _site_links(response, host: str) -> Collection[tuple[str, str]]:
    """(address, anchor text) of each page link that stays on `host`."""
    def collect():
        if not isinstance(response, TextResponse):
            return
        for anchor in response.css("a[href]"):
            try:
                address = urldefrag(response.urljoin(anchor.attrib["href"].strip())).url
                parts = urlsplit(address)
            except ValueError:
                continue
            if parts.scheme in ("http", "https") and parts.hostname == host and not _BINARY.search(parts.path):
                yield address, " ".join(" ".join(anchor.css("::text").getall()).split())[:200]

    return collect()


def _crawl(job: Job) -> str:
    """Run the job and return Scrapy's finish reason."""

    class SiteSpider(scrapy.Spider):
        name = "site"

        def __init__(self, job: Job, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            self.job = job

        async def start(self):
            self.job.queued.add(self.job.url)
            yield scrapy.Request(self.job.url, callback=self.parse, errback=self.start_failed,
                                 meta={"is_start": True}, dont_filter=True)

        def parse(self, response):
            job = self.job
            is_start = response.meta.get("is_start", False)
            if response.status >= 400:
                if is_start:
                    if response.status in (404, 410):
                        job.missing = response.status
                    else:
                        job.fail("error", f"the page answered {response.status}")
                return
            host = urlsplit(response.url).hostname or ""
            if is_start:
                job.host = host
            elif host != job.host:  # redirected off the start site
                return
            if response.url in job.seen:
                return
            job.seen.add(response.url)
            title, text = _markdown(response)
            if text:
                job.pages.append({"url": response.url, "title": title, "status": response.status, "markdown": text})
            if len(job.pages) >= job.limit:
                raise CloseSpider("enough")
            if job.operation == "crawl":
                yield from self.follow(response)

        def follow(self, response):
            job = self.job
            for address, _title in _site_links(response, job.host):
                if len(job.queued) >= job.limit * 3:
                    return
                if address not in job.queued:
                    job.queued.add(address)
                    yield scrapy.Request(address, callback=self.parse, meta={"proxy": job.proxy})

        def start_failed(self, failure):
            job = self.job
            if failure.check(IgnoreRequest):  # robots.txt or the address guard
                job.fail("error", str(failure.value) or "robots.txt does not allow this page")
            elif "Timeout" in failure.type.__name__ or "TimedOut" in failure.type.__name__:
                job.fail("timeout", "the page did not answer in time")
            else:
                job.fail("unavailable", f"the page could not be reached ({failure.type.__name__})")

    settings = {
        "USER_AGENT": USER_AGENT,
        "ROBOTSTXT_OBEY": True,
        "HTTPPROXY_ENABLED": True,
        "PROXY_URL": job.proxy,
        "RETRY_ENABLED": False,
        "COOKIES_ENABLED": False,
        "HTTPERROR_ALLOW_ALL": True,
        "TELNETCONSOLE_ENABLED": False,
        "LOG_ENABLED": False,
        "REDIRECT_MAX_TIMES": 5,
        "CONCURRENT_REQUESTS": 4,
        "DEPTH_LIMIT": MAX_DEPTH,
        "DEPTH_PRIORITY": 1,  # breadth first
        "DOWNLOAD_MAXSIZE": MAX_RESPONSE_BYTES,
        # Leave time to answer with what was read before the parent kills the process.
        "CLOSESPIDER_TIMEOUT": max(5.0, job.timeout * 0.7),
        "DOWNLOAD_TIMEOUT": max(1.0, job.timeout * 0.2),
        "DOWNLOAD_HANDLERS": {"data": None, "file": None, "ftp": None, "s3": None},
        "DOWNLOADER_MIDDLEWARES": {
            ProxyMiddleware: 700,
            HttpProxyMiddleware: 750,
        },
    }
    process = CrawlerProcess(settings, install_root_handler=False)
    crawler = process.create_crawler(SiteSpider)
    process.crawl(crawler, job=job)
    process.start()
    return str(crawler.stats.get_value("finish_reason") if crawler.stats else "")


def run(raw: dict) -> dict:
    job = Job(raw["operation"], raw["url"], int(raw["limit"]), float(raw["timeout"]), raw.get("proxy", ""))
    reason = _crawl(job)
    partial = reason == "closespider_timeout"
    if not (job.pages or job.missing or job.error) and partial:
        job.fail("timeout", "the site did not answer in time")
    return {
        "pages": job.pages[: job.limit],
        "missing": job.missing,
        "error": job.error,
        "detail": job.detail,
        "partial": partial,
    }


def main() -> None:
    answer_to = sys.stdout
    sys.stdout = sys.stderr  # nothing else may mix into the answer
    answer = run(json.loads(sys.stdin.buffer.read()))
    answer_to.write(json.dumps(answer))
    answer_to.flush()


if __name__ == "__main__":
    main()
