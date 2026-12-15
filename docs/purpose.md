# Purpose

**Kind:** web address → Markdown

**Tags:** `cpu`, `mcp`, `http`

| | |
|---|---|
| Input | One page address to read, a start address and page limit to crawl, or a search query. |
| Output | Each page's Markdown, title and status, and which engine read it. For a search: titles, addresses and snippets, with Markdown if asked. |
| Needs | Docker: nothing else. Run directly: the stealth extra's browser, and `firecrawl-local` for built-in Firecrawl. Optionally a remote Firecrawl. Search needs SearXNG, which Docker Compose starts. |
| Runs on | CPU. |

**Use for:** searching, reading or crawling web pages for agents and your own code.
**Not for:** loopback and private addresses (refused unless allowed in the settings).
