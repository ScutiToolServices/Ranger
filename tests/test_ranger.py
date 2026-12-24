"""Ranger: fallback chain, address guard, proxy, Scrapy engine, jobs and service routes."""

import asyncio
import hashlib
import re
import sqlite3
import time

import httpx
import pytest
from starlette.testclient import TestClient

from scuti_ranger import (AllFailed, EngineError, Page, PageMissing, Ranger, Refused, SearchError, SearchHit,
                          SearxngSearch)
from scuti_ranger.engines import default_engines
from scuti_ranger.engines.firecrawl import FirecrawlEngine
from scuti_ranger.engines.scrapy_engine import ScrapyEngine
from scuti_ranger.netguard import check_url, is_public_ip
from scuti_ranger.proxy import GuardProxy
from scuti_ranger.service import app as service
from scuti_ranger.service import run
from scuti_ranger.service.jobs import JobManager
from scuti_ranger.service.store import SettingsStore

URL = "http://93.184.215.14/"  # a public address literal: no DNS needed


class Fake:
    def __init__(self, name, result=None, available=True):
        self.name, self.result, self._available = name, result, available

    async def available(self):
        return self._available

    async def read(self, url, timeout):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    async def crawl(self, url, limit, timeout):
        return [await self.read(url, timeout)], True

    async def close(self):
        pass


async def test_chain_falls_back_until_a_readable_page():
    engines = [Fake("a", available=False), Fake("b", EngineError("timeout", "x")),
               Fake("c", Page(URL, "Just a moment...", status=200)), Fake("d", Page(URL, "x" * 200_000))]
    result = await Ranger(engines).read(URL)
    assert result.engine == "d" and len(result.page.markdown) == 100_000
    assert [a.reason for a in result.tried] == ["unavailable", "timeout", "blocked"]
    with pytest.raises(AllFailed):
        await Ranger([Fake("a", Page(URL, ""))]).crawl(URL)
    with pytest.raises(PageMissing):
        await Ranger([Fake("a", PageMissing(404)), Fake("b", Page(URL, "text"))]).read(URL)


async def test_address_guard():
    for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:192.168.1.1", "64:ff9b::7f00:1"):
        assert not is_public_ip(ip), ip
    assert is_public_ip("93.184.215.14")
    for url in ("http://127.0.0.1/", "http://2130706433/", "file:///etc/passwd", "http://93.184.215.14:22/",
                "http://user:pw@93.184.215.14/"):
        with pytest.raises(Refused):
            await check_url(url)


def test_default_engines_import():
    assert [e.name for e in default_engines()] == ["firecrawl", "scrapy", "scrapling"]


async def _site():
    """A tiny local site: / links to /two."""
    hits = []

    async def serve(reader, writer):
        line = (await reader.readline()).decode()
        while (await reader.readline()).strip():
            pass
        path = line.split(" ")[1]
        hits.append(path)
        body = {"/": b"<title>One</title><body><p>first page</p><a href='/two'>next</a></body>",
                "/two": b"<title>Two</title><body><p>second page</p></body>"}.get(path)
        status = b"200 OK" if body else b"404 Not Found"
        body = body or b""
        writer.write(b"HTTP/1.1 " + status + b"\r\nContent-Type: text/html\r\nContent-Length: "
                     + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    return server, f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/", hits


async def test_proxy_refuses_loopback_and_closes_with_an_open_connection():
    server, url, hits = await _site()
    proxy = GuardProxy()
    port = int((await proxy.start()).rsplit(":", 1)[1])
    for request in (f"GET {url} HTTP/1.1\r\n\r\n", "CONNECT localhost:443 HTTP/1.1\r\n\r\n",
                    "CONNECT [::1]:443 HTTP/1.1\r\n\r\n"):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(request.encode())
        assert b"403" in await asyncio.wait_for(reader.readline(), 5), request
        writer.close()
    assert hits == []
    _reader, idle = await asyncio.open_connection("127.0.0.1", port)
    await asyncio.sleep(0.1)
    await asyncio.wait_for(proxy.close(), 5)
    idle.close()
    server.close()


async def test_scrapy_engine_reads_and_crawls_through_the_proxy():
    server, url, hits = await _site()
    engine = ScrapyEngine(GuardProxy(allow_private=True))
    page = await engine.read(url, 30)
    assert page.title == "One" and "first page" in page.markdown
    pages, complete = await engine.crawl(url, 5, 30)
    assert complete and {p.title for p in pages} == {"One", "Two"}
    with pytest.raises(PageMissing):
        await engine.read(url + "gone", 30)
    await engine.close()
    guarded = ScrapyEngine(GuardProxy())
    hits.clear()
    with pytest.raises(EngineError):
        await guarded.read(url, 30)
    assert hits == []
    await guarded.close()
    server.close()


class Slow:
    async def crawl(self, url, limit=20, timeout=300.0):
        await asyncio.sleep(60)


async def _until(jobs, job_id, status):
    for _ in range(100):
        if (await jobs.get(job_id, "me"))["status"] == status:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"never {status}")


async def test_jobs_cancel_running_and_queued_and_stop():
    jobs = JobManager(None)
    await jobs.start(Slow())
    running, second, waiting = [await jobs.create("me", URL) for _ in range(3)]
    await _until(jobs, running, "running")
    await jobs.cancel(waiting, "me")
    await jobs.cancel(running, "me")
    await _until(jobs, running, "cancelled")
    assert (await jobs.get(waiting, "me"))["status"] == "cancelled"
    await _until(jobs, second, "running")
    await asyncio.wait_for(jobs.stop(), 5)  # a running crawl must not hang shutdown


def test_page_and_its_files(tmp_path):
    client = TestClient(service.create_app(SettingsStore(tmp_path)))
    page = client.get("/")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    # A stale build names files that are not there: a blank page.
    files = re.findall(r'(?:src|href)="\./(assets/[^"]+)"', page.text)
    assert len(files) == 2
    types = {client.get(f"/{name}").headers["content-type"].split(";")[0] for name in files}
    assert types == {"text/javascript", "text/css"}


def test_service_setup_tokens_read_and_mcp(tmp_path, monkeypatch):
    class Local(Fake):
        async def read(self, url, timeout):
            return Page(url, "hello", 200, "T")

    monkeypatch.setattr(service, "ScrapyEngine", lambda proxy: Local("scrapy"))
    store = SettingsStore(tmp_path)
    store.save_settings(firecrawl_mode="off", stealth_enabled=False)
    with TestClient(service.create_app(store), base_url="http://ranger.lan:29406") as client:
        health = client.get("/health").json()
        assert health["ready"] is True
        assert health["engines"] == {"firecrawl": False, "scrapy": True, "scrapling": False}
        assert client.get("/").status_code == 200
        password = "correct horse battery"
        assert client.post("/admin/api/setup", json={"code": "no", "password": password}).status_code == 401
        client.post("/admin/api/setup", json={"code": store.setup_code() if not store.has_password() else "",
                                             "password": password}).raise_for_status()
        admin = {"X-Admin-Password": password}
        bad = client.put("/admin/api/settings", headers=admin, json={"firecrawl_url": "ftp://x"})
        assert bad.status_code == 400
        saved = client.put("/admin/api/settings", headers=admin,
                           json={"firecrawl_url": "http://fc.lan", "firecrawl_token": "s3cret"}).json()
        assert saved["firecrawl_token_set"] and "firecrawl_token" not in saved
        token = client.post("/admin/api/tokens", headers=admin, json={"name": "t"}).json()["token"]
        auth = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/read", json={"url": URL}).status_code == 401
        assert client.post("/api/read", headers=auth, json={"url": URL}).json()["markdown"] == "hello"
        assert client.post("/api/read", headers=auth, json={"url": "http://127.0.0.1/"}).status_code == 400
        job = client.post("/api/crawl", headers=auth, json={"url": URL}).json()["id"]
        for _ in range(100):
            reply = client.get(f"/api/crawl/{job}", headers=auth).json()
            if reply["status"] == "done":
                break
            time.sleep(0.02)
        assert reply["pages"][0]["markdown"] == "hello" and reply["error"] == ""
        # MCP reached by a LAN name, not localhost
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                           "clientInfo": {"name": "t", "version": "1"}}}
        reply = client.post("/mcp", headers={**auth, "Accept": "application/json, text/event-stream"}, json=init)
        assert reply.status_code == 200, reply.text


async def test_firecrawl_read_takes_the_page_from_data():
    reply = {"success": True, "data": {"markdown": "body", "metadata": {"statusCode": 200, "title": "T"}}}
    engine = FirecrawlEngine.remote("http://fc.test")
    engine._client = httpx.AsyncClient(base_url="http://fc.test",
                                       transport=httpx.MockTransport(lambda request: httpx.Response(200, json=reply)))
    page = await engine.read(URL, 10)
    assert (page.markdown, page.status, page.title) == ("body", 200, "T")
    await engine.close()


def test_internal_token_is_the_only_extra_way_in(tmp_path, monkeypatch):
    token_file = tmp_path / "shared" / "token"
    monkeypatch.setenv("RANGER_INTERNAL_TOKEN_FILE", str(token_file))
    token = run._load_internal_token()
    assert token == token_file.read_text() and len(token) == 64
    assert run._load_internal_token() == token  # kept across restarts
    store = SettingsStore(tmp_path / "data")
    store.save_settings(firecrawl_mode="off", scrapy_enabled=False, stealth_enabled=False)
    with TestClient(service.create_app(store, internal_token=token)) as client:
        body = {"url": URL, "timeout": 5}
        for headers in ({"Authorization": "Bearer wrong"}, {"X-Internal-Token": b"\xff"}, {"Authorization": "Bearer "}):
            assert client.post("/api/crawl", json=body, headers=headers).status_code == 401, headers
        good = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/crawl", json=body, headers=good).status_code == 202
        assert client.post("/api/crawl", json={"url": URL, "timeout": 301}, headers=good).status_code == 400


async def test_search_reads_top_hits_and_keeps_hits_when_reads_fail():
    class Searcher:
        async def search(self, query, limit, topic, timeout):
            return [SearchHit("ok", URL), SearchHit("private", "http://127.0.0.1/"), SearchHit("unread", URL)]

        async def close(self):
            pass

    class Hangs(Fake):
        async def read(self, url, timeout):
            await asyncio.sleep(60)

    hits = await Ranger([Fake("a", Page(URL, "x" * 30_000))], searcher=Searcher()).search("q", read=2)
    assert [len(h.markdown) for h in hits] == [20_000, 0, 0]
    hits = await Ranger([Hangs("a")], searcher=Searcher()).search("q", read=1, timeout=0.2)
    assert [h.title for h in hits] == ["ok", "private", "unread"]
    with pytest.raises(SearchError) as error:
        await Ranger([]).search("q")
    assert error.value.reason == "unavailable"


async def test_searxng_results_are_filtered_and_errors_are_plain():
    def answer(request):
        if request.url.params["q"] == "broken":
            return httpx.Response(500)
        assert request.url.params["format"] == "json" and request.url.params["categories"] == "news"
        rows = [{"url": "https://a.test", "title": None, "content": "s"}, {"url": "https://a.test"},
                {"url": "javascript:x"}, {"url": "https://b.test"}, {"url": "https://c.test"}]
        return httpx.Response(200, json={"results": rows})

    searcher = SearxngSearch("http://searx.test/")
    searcher._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    hits = await searcher.search("q", 2, "news")
    assert hits == [SearchHit("", "https://a.test", "s"), SearchHit("", "https://b.test")]
    with pytest.raises(SearchError) as error:
        await searcher.search("broken", 2)
    assert error.value.reason == "error" and "searx.test" not in error.value.message
    await searcher.close()


def test_search_route_and_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("SERVICE_SEARXNG_URL", raising=False)
    store = SettingsStore(tmp_path)
    store.set_password("correct horse battery")
    token = store.create_token("t")[1]
    admin, auth = {"X-Admin-Password": "correct horse battery"}, {"Authorization": f"Bearer {token}"}
    with TestClient(service.create_app(store)) as client:
        assert client.post("/api/search", json={"query": "q"}).status_code == 401
        assert client.post("/api/search", json={"query": "q"}, headers=auth).status_code == 503
        for bad in ({}, {"query": "q", "limit": 21}, {"query": "q", "read": 6}, {"query": "q", "topic": "x"}):
            assert client.post("/api/search", json=bad, headers=auth).status_code == 400, bad
        for bad in ({"search_mode": "remote"}, {"search_url": "http://u:p@searx.test"}):
            assert client.put("/admin/api/settings", json=bad, headers=admin).status_code == 400, bad
        saved = client.put("/admin/api/settings", headers=admin,
                           json={"search_mode": "remote", "search_url": "http://searx.test"})
        assert saved.json()["search_mode"] == "remote"

        async def search(self, query, limit, topic, timeout):
            return [SearchHit("T", "https://a.test", "s")]

        monkeypatch.setattr(SearxngSearch, "search", search)
        reply = client.post("/api/search", json={"query": " q "}, headers=auth)
    assert reply.json() == {"query": "q", "results": [{"title": "T", "url": "https://a.test", "snippet": "s",
                                                       "markdown": ""}]}


def test_token_expiry_and_old_database_migration(tmp_path):
    old = sqlite3.connect(tmp_path / "ranger.db")
    old.execute("CREATE TABLE tokens (id TEXT PRIMARY KEY, name TEXT, created INTEGER NOT NULL, token_hash TEXT NOT NULL)")
    old.execute("INSERT INTO tokens VALUES ('a', 'old', 1, ?)", (hashlib.sha256(b"kept").hexdigest(),))
    old.commit()
    old.close()
    store = SettingsStore(tmp_path)
    assert store.check_token("kept") and store.list_tokens()[0]["expires"] is None
    store.set_password("correct horse battery")
    admin = {"X-Admin-Password": "correct horse battery"}
    with TestClient(service.create_app(store)) as client:
        for bad in (0, 3651, "1", True, None):
            reply = client.post("/admin/api/tokens", headers=admin, json={"name": "t", "expires_days": bad})
            assert reply.status_code == 400, bad
        made = client.post("/admin/api/tokens", headers=admin,
                           json={"name": "playground (temporary)", "expires_days": 1}).json()["token"]
        assert store.check_token(made)
        db = sqlite3.connect(tmp_path / "ranger.db")
        db.execute("UPDATE tokens SET expires = ? WHERE name != 'old'", (int(time.time()) - 1,))
        db.commit()
        db.close()
        assert client.post("/api/read", headers={"Authorization": f"Bearer {made}"},
                           json={"url": URL}).status_code == 401
