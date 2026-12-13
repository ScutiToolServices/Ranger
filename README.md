# Ranger

Reads and crawls web pages and returns Markdown. An installable Python package (`scuti_ranger`) and a self-hosted service around it.

Engines are tried in this order; the next one is used on an error, an empty page or a block page:

1. Firecrawl (built in, or a remote server)
2. Scrapy (no JavaScript)
3. Scrapling stealth (headless browser)

A 404 or 410 ends the call. Loopback and private addresses are refused unless allowed in the settings.

## Run with Docker

```
docker compose up -d --build
docker compose logs ranger
```

Open `http://localhost:29406`, enter the setup code from the log and choose an admin password. Then make an access token. `.env` is optional (see `.env.example`).

More: [deployment.md](deployment.md), [admin page guide](docs/guide-web-ui.md), [changelog](CHANGELOG.md).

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
| `/mcp` | tools `tool_ranger_read`, `tool_ranger_crawl` |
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

## Limits

- A remote Firecrawl applies its own address rules.
- Firecrawl Local is AGPL-3.0; the built image carries it.

## Tests

```
uv run python -m pytest tests -q
```

## License

MIT, see [LICENSE](LICENSE). Firecrawl Local, built into the Docker image, keeps its own AGPL-3.0 license.
