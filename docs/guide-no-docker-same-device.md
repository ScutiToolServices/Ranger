# Ranger: without Docker, on Windows

One process on `127.0.0.1:29406`.

## Requirements

- uv (`winget install astral-sh.uv`) and Python 3.12 or newer.
- For built-in Firecrawl, the `firecrawl-local` command: `cargo install firecrawl-local --version 0.1.1 --locked`. Without it, Firecrawl shows as offline and Scrapy goes first.

- For web search, your own SearXNG with the `json` format enabled. Set it on the admin page in **Engines**, **Web search**, **Own server**. Without it, search is off.

## Start

Install once, including the stealth browser:

```bash
uv sync --extra service --extra stealth
uv run patchright install chromium
```

Then double-click `run.bat` and choose **Run here** (or `run.bat run`).

The service reads environment variables, not `.env`: set `SERVICE_PORT` or `SERVICE_DATA_DIR` in the terminal to change the port or the data folder (default `.data`).

## Check

```bash
curl http://127.0.0.1:29406/health
```

Then open `http://127.0.0.1:29406` and enter the setup code printed in the terminal.

## Stop

Ctrl+C. Do not run this and the Docker stack together: both use port 29406. Forgotten password: `uv run python -m scuti_ranger.service.reset_password`.

## Tests

```bash
uv run python -m pytest tests -q
```
