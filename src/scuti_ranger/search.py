"""Web search through a SearXNG server's JSON API. Results are untrusted web data."""

import httpx

from .types import SearchHit, SearchError

class SearxngSearch:
    def __init__(self, base_url: str):
        self._base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(trust_env=False)
    async def available(self) -> bool:
        try:
            r = await self._client.get(f"{self._base_url}/healthz", timeout=4.0)
            return r.status_code == 200
        except Exception:
            return False
    async def search(self, query: str, limit: int, topic: str = "general", timeout: float = 30.0) -> list[SearchHit]:
        try:
            r = await self._client.get(
                f"{self._base_url}/search",
                params={"q": query, "format": "json", "categories": topic},
                timeout=timeout
            )
            r.raise_for_status()
            data = r.json()
            results = []
            seen = set()
            for hit in data.get("results", []):
                url = hit.get("url")
                if not url or url in seen: continue
                seen.add(url)
                if not url.startswith(("http://", "https://")): continue
                results.append(SearchHit(
                    title=hit.get("title") or "",
                    url=url,
                    snippet=hit.get("content") or ""
                ))
                if len(results) >= limit: break
            return results
        except httpx.TimeoutException as exc:
            raise SearchError("timeout", f"Search timed out") from exc
        except Exception:
            raise SearchError("error", "Search failed") from None
    async def close(self) -> None:
        await self._client.aclose()
