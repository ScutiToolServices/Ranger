# Ranger

Reads and crawls web pages and returns Markdown, and searches the web through SearXNG. An installable Python package (`scuti_ranger`) and a self-hosted service around it.

Engines are tried in this order; the next one is used on an error, an empty page or a block page:

1. Firecrawl (built in, or a remote server)
2. Scrapy (no JavaScript)
3. Scrapling stealth (headless browser)

Web search uses [SearXNG](https://docs.searxng.org). Docker Compose starts one beside Ranger, with no published port. The admin page can point to your own SearXNG instead, or turn search off.

A 404 or 410 ends the call. Loopback and private addresses are refused unless allowed in the settings.

## Run with Docker

```
docker compose up -d --build
docker compose logs ranger
```

Open `http://localhost:29406`, enter the setup code from the log and choose an admin password. Then make an access token. `.env` is optional (see `.env.example`).

More: [deployment.md](deployment.md), [admin page guide](docs/guide-web-ui.md), [changelog](CHANGELOG.md).

## Admin page

See which engines work, set them, make access tokens, try a read and change the password. The page has light and dark mode and a phone layout. Each page is described in [the web UI guide](docs/guide-web-ui.md).

## Run on this machine

```
uv sync --extra service --extra stealth
uv run patchright install chromium
run.bat run
```

Settings and tokens are kept in `.data/`. Built-in Firecrawl needs the `firecrawl-local` command (`cargo install firecrawl-local --version 0.1.1 --locked`). Without it, Firecrawl shows as offline and Scrapy goes first.

Forgotten password: `uv run python -m scuti_ranger.service.reset_password`.

## HTTP and MCP

Send `Authorization: Bearer <token>`.

| Route | Use |
|---|---|
| `POST /api/read` `{url, timeout?}` | one page |
| `POST /api/crawl` `{url, limit?, timeout?}` | start a crawl, returns `{id}`; `timeout` up to 300 s |
| `GET /api/crawl/{id}` | status and pages; jobs are kept in memory for 1 hour |
| `DELETE /api/crawl/{id}` | cancel |
| `POST /api/search` `{query, limit?, topic?, read?, timeout?}` | titles, addresses and snippets; `read` 1 to 5 also returns the Markdown of the top pages |
| `/mcp` | tools `tool_ranger_read`, `tool_ranger_crawl`, `tool_ranger_search` |
| `GET /health` | no token |

A program on the same Docker network can use a shared token file instead: set `RANGER_INTERNAL_TOKEN_FILE` to a path. Ranger writes a random token there on first start and accepts it like any other token. It is not listed on the admin page. Citadel uses this.

## Releases

`run.bat release` publishes the version in `VERSION` to GitHub: the package (a wheel) and the service (a ZIP) on the Release `vX.Y.Z`, and the `release` branch. To always build the latest release with Docker:

```yaml
build: https://github.com/ScutiToolServices/Ranger.git#release
```

The wheel holds the package only. The admin page comes with the service.

## Use as a package

```python
import asyncio
from scuti_ranger import Ranger

async def main():
    ranger = Ranger()
    try:
        result = await ranger.read("https://example.com")
        print(result.engine, result.page.markdown)
    finally:
        await ranger.close()

asyncio.run(main())
```

The stealth engine needs the `stealth` extra and its browser.

Search needs a SearXNG server with the `json` format enabled:

```python
from scuti_ranger import Ranger, SearxngSearch

ranger = Ranger(searcher=SearxngSearch("http://localhost:8080"))
hits = await ranger.search("query", limit=5, read=2)
```

## Limits

- A remote Firecrawl applies its own address rules.
- Firecrawl Local is AGPL-3.0; the built image carries it.

## Tests

```
uv run python -m pytest tests -q
```

The admin page is a Vue app in `frontend/`; its build in `web/` is part of the repo, so running Ranger needs no Node. After a change there: `pnpm install`, `pnpm test`, `pnpm build`.

## Documentation

- [Purpose](docs/purpose.md)
- [Deployment](deployment.md)
- [Changelog](CHANGELOG.md)
- [Docker on this PC](docs/guide-docker-same-device.md)
- [Docker on another machine](docs/guide-docker-deployment-device.md)
- [Run without Docker](docs/guide-no-docker-same-device.md)
- [Web UI](docs/guide-web-ui.md)

## License

MIT, see [LICENSE](LICENSE). Firecrawl Local, built into the Docker image, keeps its own AGPL-3.0 license.
