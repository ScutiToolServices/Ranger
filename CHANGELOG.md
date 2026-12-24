# Changelog

## Unreleased

- The admin page is rebuilt in the look of the other consoles, with light and dark mode and a phone layout. Its pages are Overview, Playground, Engines, Tokens and Settings.
- An engine that is turned off shows as **Off**, not as offline.
- New tokens can get an expiry on the page.
- The playground shows the same request as a curl command and can stop a read.
- The admin page's source is in `frontend/`. The built page is in `web/`, so running Ranger needs no Node.

## 0.2.1

- **Try it** works without pasting a token: the admin page makes a temporary one that expires after 1 day.
- Tokens can have an expiry (`expires_days` on the admin API). Existing tokens never expire.
- Inputs have default values or placeholders.

## 0.2.0

- Web search through SearXNG: `POST /api/search`, the MCP tool `tool_ranger_search` and `Ranger.search` in the package.
- Docker Compose starts a SearXNG container. The admin page can use your own instead, or turn search off.

## 0.1.2

- The Docker image no longer holds uv's download cache, so it is smaller.

## 0.1.1

- `/health` also reports `ready`: true when at least one engine works.
- The Compose health check waits 30 seconds before counting failures.
- Added this changelog, the deployment page, the admin page guide and a test workflow.

## 0.1.0

First release.

- Read and crawl pages with Firecrawl, Scrapy and Scrapling, falling back in that order.
- HTTP API, MCP tools and an admin page. Private addresses are refused unless allowed.
- Built-in Firecrawl Local, or a remote Firecrawl server.
- `RANGER_INTERNAL_TOKEN_FILE` for a container that shares a token file.
- The `scuti_ranger` package and the service are released together.
