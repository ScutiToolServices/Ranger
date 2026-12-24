"""The Ranger service: admin page, HTTP API, MCP server, health check and crawl jobs.

Copies the settings-store / attempt-gate / first-run patterns from FirecrawlLocalService and the
MCP / token-middleware patterns from Bard. The `scuti_ranger` package is used only through the
interfaces in AGENTS.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import mimetypes
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from scuti_ranger.chain import AllFailed, PageMissing, Ranger, Refused
from scuti_ranger.engines.firecrawl import FirecrawlEngine
from scuti_ranger.engines.scrapy_engine import ScrapyEngine
from scuti_ranger.engines.scrapling_engine import ScraplingEngine
from scuti_ranger.proxy import GuardProxy
from scuti_ranger.search import SearxngSearch
from scuti_ranger.types import SearchError

from .jobs import JobManager, JobNotFound, QueueFull
from .mcp_server import build_mcp, current_owner
from .store import FIRECRAWL_MODES, SEARCH_MODES, SettingsStore, _sha256

logger = logging.getLogger(__name__)

# Built from frontend/ into the project root.
PAGE = Path(__file__).resolve().parents[3] / "web" / "index.html"
# Windows can register .js as plain text, which browsers refuse for a module.
mimetypes.add_type("text/javascript", ".js")
MAX_BODY_BYTES = 5 * 1024 * 1024
MIN_PASSWORD = 12
MAX_PASSWORD = 200
MAX_TOKEN_TEXT = 500
MAX_NAME = 64
ATTEMPTS = 5
BLOCK_SECONDS = 60.0
HEALTH_TTL = 10.0
DEFAULT_CRAWL_TIMEOUT = 300.0
MAX_CRAWL_TIMEOUT = 300.0
DEFAULT_SEARCH_LIMIT = 5
MAX_SEARCH_LIMIT = 20
MAX_SEARCH_TIMEOUT = 90.0
SEARCH_TOPICS = ("general", "news")
MAX_READ_DEPTH = 5


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class AttemptGate:
    """Checks one password or setup code at a time and blocks after too many wrong ones."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = asyncio.Lock()
        self._failures: list[float] = []

    async def check(self, verify) -> None:
        """Run the blocking `verify`; raise ApiError 401 when it fails, 429 while blocked."""
        async with self._lock:  # parallel guesses cannot slip past the count
            now = self._clock()
            self._failures = [at for at in self._failures if now - at < BLOCK_SECONDS]
            if len(self._failures) >= ATTEMPTS:
                raise ApiError(429, "Too many wrong tries. Wait a minute.")
            if not await asyncio.to_thread(verify):
                self._failures.append(now)
                raise ApiError(401, "Wrong password or setup code.")


class _RangerHolder:
    """A Ranger plus the engines it was built with, tracking in-flight calls so `close` waits for them."""

    def __init__(self, ranger: Ranger, engines: dict, proxy, searcher=None) -> None:
        self.ranger = ranger
        self.engines = engines
        self._proxy = proxy
        self._searcher = searcher
        self._lock = asyncio.Lock()
        self._running = 0
        self._idle = asyncio.Event()
        self._idle.set()

    async def read(self, url: str, timeout: float = 120.0):
        return await self._tracked(self.ranger.read, url, timeout)

    async def crawl(self, url: str, limit: int = 20, timeout: float = 300.0):
        return await self._tracked(self.ranger.crawl, url, limit, timeout)

    async def search(self, query: str, limit: int = 5, topic: str = "general",
                     read: int = 0, timeout: float = 90.0):
        return await self._tracked(self.ranger.search, query, limit=limit, topic=topic,
                                   read=read, timeout=timeout)

    @property
    def has_search(self) -> bool:
        return self._searcher is not None

    async def search_available(self) -> bool:
        if self._searcher is None:
            return False
        try:
            return bool(await asyncio.wait_for(self._searcher.available(), timeout=4.0))
        except Exception:
            return False

    async def _tracked(self, method, *args, **kwargs):
        async with self._lock:
            self._running += 1
            self._idle.clear()
        try:
            return await method(*args, **kwargs)
        finally:
            async with self._lock:
                self._running -= 1
                if self._running == 0:
                    self._idle.set()

    async def close(self) -> None:
        """Wait for the running calls on this Ranger to finish, then close the Ranger and its proxy."""
        await self._idle.wait()
        await self.ranger.close()  # closes the searcher too
        if self._proxy is not None:
            await self._proxy.close()


def _build_searcher(settings):
    """The search connector per mode: remote uses search_url, builtin uses SERVICE_SEARXNG_URL."""
    if settings.search_mode == "remote" and settings.search_url:
        return SearxngSearch(settings.search_url)
    if settings.search_mode == "builtin":
        env_url = os.environ.get("SERVICE_SEARXNG_URL", "").strip()
        if env_url:
            return SearxngSearch(env_url)
    return None


def build_bundle(settings) -> _RangerHolder:
    """Build a Ranger from `settings`: one GuardProxy shared by the local engines, Firecrawl per mode."""
    engines: list = []
    proxy = None
    if settings.scrapy_enabled or settings.stealth_enabled:
        proxy = GuardProxy(allow_private=settings.allow_private)
    if settings.firecrawl_mode == "builtin":
        engines.append(FirecrawlEngine.builtin(allow_private=settings.allow_private))
    elif settings.firecrawl_mode == "remote":
        engines.append(FirecrawlEngine.remote(settings.firecrawl_url, settings.firecrawl_token))
    if settings.scrapy_enabled:
        engines.append(ScrapyEngine(proxy))
    if settings.stealth_enabled:
        engines.append(ScraplingEngine(proxy, max_concurrent=settings.stealth_concurrency))
    searcher = _build_searcher(settings)
    ranger = Ranger(engines=engines, allow_private=settings.allow_private, searcher=searcher)
    return _RangerHolder(ranger, {engine.name: engine for engine in engines}, proxy, searcher)


class App:
    def __init__(self, store: SettingsStore, internal_token: str | None = None) -> None:
        self._store = store
        self._internal_token = internal_token or ""
        self._gate = AttemptGate()
        self._setup_gate = AttemptGate()
        self._setup_lock = asyncio.Lock()
        self._bundle_lock = asyncio.Lock()
        self._bundle: _RangerHolder | None = None
        self._jobs = JobManager(store)
        self._closing: set[asyncio.Task] = set()
        self._health_lock = asyncio.Lock()
        self._health_value: dict | None = None
        self._health_time = 0.0

    # --- engine availability (cached for /health) --------------------------------

    async def _cached_engines(self) -> dict:
        async with self._health_lock:
            now = time.monotonic()
            if self._health_value is not None and now - self._health_time < HEALTH_TTL:
                return self._health_value

            async def probe(name: str) -> tuple[str, bool]:
                engine = self._bundle.engines.get(name) if self._bundle else None
                if engine is None:
                    return name, False
                try:  # bound each probe so /health stays fast even if an engine is slow
                    return name, bool(await asyncio.wait_for(engine.available(), timeout=4.0))
                except Exception:
                    return name, False

            value = dict(await asyncio.gather(*(probe(n) for n in ("firecrawl", "scrapy", "scrapling"))))
            self._health_value = value
            self._health_time = now
            return value

    # --- public read / crawl used by the MCP tools --------------------------------

    async def ranger_read(self, url: str, timeout: float = 120.0):
        return await self._bundle.read(url, timeout)

    async def ranger_crawl(self, url: str, limit: int = 20, timeout: float = 90.0):
        return await self._bundle.crawl(url, limit, timeout)

    async def ranger_search(self, query: str, limit: int = 5, topic: str = "general",
                            read: int = 0, timeout: float = 90.0):
        return await self._bundle.search(query, limit=limit, topic=topic, read=read, timeout=timeout)

    # --- lifecycle ---------------------------------------------------------------

    async def start(self) -> None:
        settings = await asyncio.to_thread(self._store.ranger_settings)
        self._bundle = build_bundle(settings)
        await self._jobs.start(self._bundle)  # the holder, so a rebuild waits for running crawls

    async def stop(self) -> None:
        await self._jobs.stop()
        async with self._bundle_lock:
            bundle = self._bundle
            self._bundle = None
        if bundle:
            await bundle.close()
        await asyncio.gather(*self._closing, return_exceptions=True)

    async def _rebuild(self) -> None:
        """Swap in a freshly built Ranger and close the old one after its running calls finish."""
        settings = await asyncio.to_thread(self._store.ranger_settings)
        new_bundle = build_bundle(settings)
        async with self._bundle_lock:
            old = self._bundle
            self._bundle = new_bundle
        self._jobs.set_ranger(new_bundle)
        self._health_value = None
        if old:  # in the background: saving must not wait for running crawls
            task = asyncio.create_task(old.close())
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    # --- routes ------------------------------------------------------------------

    async def page(self, request: Request):
        if PAGE.exists():
            return FileResponse(PAGE, headers={"Cache-Control": "no-store"})
        return JSONResponse({"error": "The admin page is not installed."}, status_code=404)

    async def health(self, request: Request):
        bundle = self._bundle
        engines, search = await asyncio.gather(
            self._cached_engines(), bundle.search_available() if bundle else asyncio.sleep(0, result=False)
        )
        return JSONResponse({"status": "ok", "ready": any(engines.values()), "engines": engines,
                             "search": search})

    async def api_search(self, request: Request):
        data = await _body(request)
        query = _require_search_query(data)
        limit = _optional_search_limit(data.get("limit"))
        topic = _optional_search_topic(data.get("topic"))
        read = _optional_search_read(data.get("read"))
        timeout = _optional_search_timeout(data.get("timeout"))
        if not self._bundle or not self._bundle.has_search:
            raise ApiError(503, "Search is not set up. Set it on the admin page.")
        try:
            hits = await self._bundle.search(query, limit=limit, topic=topic, read=read, timeout=timeout)
        except SearchError as exc:
            if exc.reason == "unavailable":
                raise ApiError(503, "Search is not set up. Set it on the admin page.") from None
            raise ApiError(502, "The search failed.") from None
        except Exception:
            logger.exception("search failed")
            raise ApiError(500, "The search failed.") from None
        return JSONResponse({
            "query": query,
            "results": [{"title": h.title, "url": h.url, "snippet": h.snippet, "markdown": h.markdown}
                        for h in hits],
        })

    async def api_read(self, request: Request):
        data = await _body(request)
        url = _require_url(data)
        timeout = _optional_timeout(data.get("timeout"))
        try:
            result = await self._bundle.read(url, timeout)
        except Refused:
            raise ApiError(400, "That address is not allowed.")
        except PageMissing:
            raise ApiError(404, "The page was not found.")
        except AllFailed:
            raise ApiError(502, "Every engine failed to read that page.")
        except Exception:
            logger.exception("read failed")
            raise ApiError(500, "The read failed.")
        page = result.page
        return JSONResponse({
            "url": page.url, "title": page.title, "status": page.status, "markdown": page.markdown,
            "engine": result.engine, "tried": [{"engine": a.engine, "reason": a.reason} for a in result.tried],
        })

    async def api_crawl(self, request: Request):
        data = await _body(request)
        url = _require_url(data)
        limit = _require_limit(data.get("limit"))
        timeout = _optional_crawl_timeout(data.get("timeout"))
        try:
            job_id = await self._jobs.create(current_owner.get(), url, limit, timeout=timeout)
        except ValueError as exc:
            raise ApiError(400, str(exc))
        except QueueFull:
            raise ApiError(429, "The crawl queue is full. Try again shortly.")
        return JSONResponse({"id": job_id}, status_code=202)

    async def api_crawl_get(self, request: Request):
        owner = current_owner.get()
        try:
            reply = await self._jobs.get(request.path_params["id"], owner)
        except JobNotFound:
            raise ApiError(404, "No such crawl.")
        return JSONResponse(reply)

    async def api_crawl_delete(self, request: Request):
        owner = current_owner.get()
        try:
            await self._jobs.cancel(request.path_params["id"], owner)
        except JobNotFound:
            raise ApiError(404, "No such crawl.")
        return JSONResponse({"ok": True})

    async def admin_state(self, request: Request):
        return JSONResponse({"needs_setup": not await asyncio.to_thread(self._store.has_password)})

    async def admin_setup(self, request: Request):
        data = await _body(request)
        async with self._setup_lock:
            if await asyncio.to_thread(self._store.has_password):
                raise ApiError(409, "A password is already set.")
            code = str(data.get("code") or "").strip()
            await self._setup_gate.check(lambda: self._store.check_setup_code(code))
            await asyncio.to_thread(self._store.set_password, _new_password(data.get("password")))
        return JSONResponse({"ok": True})

    async def admin_settings(self, request: Request):
        await self._require_admin(request)
        if request.method == "PUT":
            await self._save_settings(await _body(request))
        s = await asyncio.to_thread(self._store.ranger_settings)
        return JSONResponse({
            "firecrawl_mode": s.firecrawl_mode,
            "firecrawl_url": s.firecrawl_url,
            "firecrawl_token_set": bool(s.firecrawl_token),
            "scrapy_enabled": s.scrapy_enabled,
            "stealth_enabled": s.stealth_enabled,
            "stealth_concurrency": s.stealth_concurrency,
            "allow_private": s.allow_private,
            "search_mode": s.search_mode,
            "search_url": s.search_url,
        })

    async def admin_tokens(self, request: Request):
        await self._require_admin(request)
        if request.method == "GET":
            return JSONResponse({"tokens": await asyncio.to_thread(self._store.list_tokens)})
        data = await _body(request)
        name = data.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME:
            raise ApiError(400, f"The name takes 1 to {MAX_NAME} characters.")
        expires_days = data.get("expires_days")
        if "expires_days" in data and (type(expires_days) is not int or not 1 <= expires_days <= 3650):
            raise ApiError(400, "Expiry must be an integer from 1 to 3650 days.")
        token_id, token = await asyncio.to_thread(
            self._store.create_token, name.strip(), expires_days)
        return JSONResponse({"id": token_id, "token": token}, headers={"Cache-Control": "no-store"})

    async def admin_token_delete(self, request: Request):
        await self._require_admin(request)
        if not await asyncio.to_thread(self._store.revoke_token, request.path_params["id"]):
            raise ApiError(404, "No such token.")
        return JSONResponse({"ok": True})

    async def admin_password(self, request: Request):
        await self._require_admin(request)
        await asyncio.to_thread(self._store.set_password, _new_password((await _body(request)).get("password")))
        return JSONResponse({"ok": True})

    async def admin_status(self, request: Request):
        await self._require_admin(request)
        bundle = self._bundle
        engines, search, jobs = await asyncio.gather(
            self._cached_engines(), bundle.search_available() if bundle else asyncio.sleep(0, result=False),
            self._jobs.counts(),
        )
        return JSONResponse({"engines": engines, "search": search, "jobs": jobs})

    # --- helpers -----------------------------------------------------------------

    async def _save_settings(self, data: dict) -> None:
        _validate_settings(data)
        current = await asyncio.to_thread(self._store.ranger_settings)
        # remote search needs a URL in the merged result: a PUT may set the mode and URL apart
        mode = data.get("search_mode", current.search_mode)
        url = data.get("search_url", current.search_url)
        if mode == "remote" and not url:
            raise ApiError(400, "search_mode remote needs a search_url.")
        try:
            await asyncio.to_thread(
                self._store.save_settings,
                firecrawl_mode=data.get("firecrawl_mode"),
                firecrawl_url=data.get("firecrawl_url"),
                firecrawl_token=data.get("firecrawl_token"),
                scrapy_enabled=data.get("scrapy_enabled"),
                stealth_enabled=data.get("stealth_enabled"),
                stealth_concurrency=data.get("stealth_concurrency"),
                allow_private=data.get("allow_private"),
                search_mode=data.get("search_mode"),
                search_url=data.get("search_url"),
            )
        except ValueError as exc:
            raise ApiError(400, str(exc))
        await self._rebuild()

    async def _require_admin(self, request: Request) -> None:
        password = request.headers.get("x-admin-password", "")
        if not password:
            raise ApiError(401, "Sign in first.")
        await self._gate.check(lambda: self._store.check_password(password))


def _require_url(data: dict) -> str:
    value = data.get("url")
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ApiError(400, "Send a http or https url.")
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ApiError(400, "Send a http or https url.")
    return value


def _optional_timeout(value) -> float:
    if value is None:
        return 120.0
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 300:
        raise ApiError(400, "timeout must be a positive number.")
    return float(value)


def _optional_crawl_timeout(value) -> float:
    if value is None:
        return DEFAULT_CRAWL_TIMEOUT
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= MAX_CRAWL_TIMEOUT:
        raise ApiError(400, "timeout must be a positive number.")
    return float(value)


def _require_limit(value) -> int:
    if value is None:
        return 20
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(400, "limit must be a whole number from 1 to 500.")
    if isinstance(value, float) and not value.is_integer():
        raise ApiError(400, "limit must be a whole number from 1 to 500.")
    limit = int(value)
    if not 1 <= limit <= 500:
        raise ApiError(400, "limit must be a whole number from 1 to 500.")
    return limit


def _new_password(value) -> str:
    # Printable ASCII only: the password travels in a request header.
    if not (isinstance(value, str) and MIN_PASSWORD <= len(value) <= MAX_PASSWORD
            and value.isascii() and value.isprintable() and value == value.strip()):
        raise ApiError(400, f"Use {MIN_PASSWORD} to {MAX_PASSWORD} letters, digits or symbols, "
                            "without spaces at the ends.")
    return value


def _require_search_query(data: dict) -> str:
    value = data.get("query")
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 500:
        raise ApiError(400, "Send a query of 1 to 500 characters.")
    return value.strip()


def _optional_search_limit(value) -> int:
    if value is None:
        return DEFAULT_SEARCH_LIMIT
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(400, f"limit must be a whole number from 1 to {MAX_SEARCH_LIMIT}.")
    if isinstance(value, float) and not value.is_integer():
        raise ApiError(400, f"limit must be a whole number from 1 to {MAX_SEARCH_LIMIT}.")
    limit = int(value)
    if not 1 <= limit <= MAX_SEARCH_LIMIT:
        raise ApiError(400, f"limit must be a whole number from 1 to {MAX_SEARCH_LIMIT}.")
    return limit


def _optional_search_topic(value) -> str:
    if value is None:
        return "general"
    if value not in SEARCH_TOPICS:
        raise ApiError(400, "topic must be general or news.")
    return value


def _optional_search_read(value) -> int:
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_READ_DEPTH:
        raise ApiError(400, f"read must be a whole number from 0 to {MAX_READ_DEPTH}.")
    return value


def _optional_search_timeout(value) -> float:
    if value is None:
        return MAX_SEARCH_TIMEOUT
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= MAX_SEARCH_TIMEOUT:
        raise ApiError(400, f"timeout must be a positive number of at most {MAX_SEARCH_TIMEOUT:g}.")
    return float(value)


def _validate_settings(data: dict) -> None:
    if "firecrawl_mode" in data and not isinstance(data["firecrawl_mode"], str):
        raise ApiError(400, "firecrawl_mode must be builtin, remote or off.")
    if "firecrawl_url" in data and not isinstance(data["firecrawl_url"], str):
        raise ApiError(400, "firecrawl_url must be a text address.")
    if data.get("firecrawl_url"):
        parts = urlsplit(data["firecrawl_url"])
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ApiError(400, "firecrawl_url must be a http or https address.")
    if "firecrawl_token" in data:
        token = data["firecrawl_token"]
        if not isinstance(token, str) or len(token) > MAX_TOKEN_TEXT:
            raise ApiError(400, "firecrawl_token must be text of at most 500 characters.")
    for key in ("scrapy_enabled", "stealth_enabled", "allow_private"):
        if key in data and not isinstance(data[key], bool):
            raise ApiError(400, f"{key} must be true or false.")
    if "stealth_concurrency" in data:
        value = data["stealth_concurrency"]
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4:
            raise ApiError(400, "stealth_concurrency must be a whole number from 1 to 4.")
    if "firecrawl_mode" in data and data["firecrawl_mode"] not in FIRECRAWL_MODES:
        raise ApiError(400, "firecrawl_mode must be builtin, remote or off.")
    if "search_mode" in data and not isinstance(data["search_mode"], str):
        raise ApiError(400, "search_mode must be builtin, remote or off.")
    if "search_url" in data and not isinstance(data["search_url"], str):
        raise ApiError(400, "search_url must be a text address.")
    if data.get("search_url"):
        try:
            parts = urlsplit(data["search_url"])
            valid = (parts.scheme in ("http", "https") and parts.hostname and
                     parts.username is None and parts.password is None and
                     not parts.query and not parts.fragment and parts.port != 0)
        except ValueError:
            valid = False
        if not valid:
            raise ApiError(400, "search_url must be a credential-free http or https base address.")
    if "search_mode" in data and data["search_mode"] not in SEARCH_MODES:
        raise ApiError(400, "search_mode must be builtin, remote or off.")


async def _body(request: Request) -> dict:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise ApiError(413, "The request is too large.")
    if not body:
        return {}
    try:
        data = json.loads(bytes(body))
    except ValueError:
        raise ApiError(400, "Send a JSON object.")
    if not isinstance(data, dict):
        raise ApiError(400, "Send a JSON object.")
    return data


def _protected(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/") or path.startswith("/api/")


def _token_from_scope(scope: dict) -> str:
    headers = dict(scope.get("headers") or {})
    auth = headers.get(b"authorization", b"").decode("latin-1")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return headers.get(b"x-internal-token", b"").decode("latin-1").strip()


class TokenMiddleware:
    """Require a named API token on /mcp and /api; store its hash as the caller's owner.

    The optional internal token (loaded once at start from `RANGER_INTERNAL_TOKEN_FILE`) is
    accepted like a named token but is never listed on the admin page and never logged.
    """

    def __init__(self, app, store: SettingsStore, internal_token: str = "") -> None:
        self.app = app
        self._store = store
        self._internal_token = internal_token

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket") and _protected(scope.get("path", "")):
            token = _token_from_scope(scope)
            if token and await self._accepted(token):
                owner_token = current_owner.set(_sha256(token))
                try:
                    await self.app(scope, receive, send)
                    return
                finally:
                    current_owner.reset(owner_token)
            body = b'{"error": "Send a valid API token."}'
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)

    async def _accepted(self, token: str) -> bool:
        """True when `token` matches a named token or the internal token (never an empty one)."""
        if not token:
            return False
        if self._internal_token and hmac.compare_digest(token.encode(), self._internal_token.encode()):
            return True
        return await asyncio.to_thread(self._store.check_token, token)


class ErrorMiddleware:
    """Turn ApiError and unexpected failures into JSON, so no traceback or path ever reaches a caller."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        except ApiError as exc:
            await self._json(exc.status, exc.message, send)
        except Exception:
            logger.exception("uncaught error")
            await self._json(500, "Something went wrong.", send)

    @staticmethod
    async def _json(status: int, message: str, send) -> None:
        body = json.dumps({"error": message}).encode("utf-8")
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def create_app(store: SettingsStore, internal_token: str = ""):
    app = App(store, internal_token=internal_token)
    base = build_mcp(app).streamable_http_app()

    base.router.routes.extend([
        Route("/", app.page),
        Mount("/assets", StaticFiles(directory=PAGE.parent / "assets", check_dir=False)),
        Route("/health", app.health),
        Route("/api/search", app.api_search, methods=["POST"]),
        Route("/api/read", app.api_read, methods=["POST"]),
        Route("/api/crawl", app.api_crawl, methods=["POST"]),
        Route("/api/crawl/{id}", app.api_crawl_get, methods=["GET"]),
        Route("/api/crawl/{id}", app.api_crawl_delete, methods=["DELETE"]),
        Route("/admin/api/state", app.admin_state),
        Route("/admin/api/setup", app.admin_setup, methods=["POST"]),
        Route("/admin/api/settings", app.admin_settings, methods=["GET", "PUT"]),
        Route("/admin/api/tokens", app.admin_tokens, methods=["GET", "POST"]),
        Route("/admin/api/tokens/{id}", app.admin_token_delete, methods=["DELETE"]),
        Route("/admin/api/password", app.admin_password, methods=["POST"]),
        Route("/admin/api/status", app.admin_status),
    ])

    # Wrap the MCP app's own lifespan (it may start the session manager) with our start/stop.
    inner_lifespan = base.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(application):
        if not await asyncio.to_thread(store.has_password):
            code = await asyncio.to_thread(store.setup_code)
            print(f"First run: open the admin page and enter the setup code {code}", flush=True)
        async with inner_lifespan(application):
            await app.start()
            try:
                yield
            finally:
                await app.stop()

    base.router.lifespan_context = lifespan
    base.add_middleware(TokenMiddleware, store=store, internal_token=internal_token)
    base.add_middleware(ErrorMiddleware)
    return base
