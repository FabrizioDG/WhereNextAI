from __future__ import annotations

import httpx
from pydantic import BaseModel

from app.providers.http import ProviderError, post_json

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
MAX_RESULTS = 8
SNIPPET_CHARS = 1200


class TavilyResult(BaseModel):
    title: str
    url: str
    content: str
    published_date: str | None = None


class TavilySearch:
    """Minimal Tavily search client. One call per researched destination."""

    name = "tavily_search"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient,
        max_calls: int,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._max_calls = max(0, max_calls)
        self.calls = 0

    async def search(self, query: str, *, max_results: int = 6) -> list[TavilyResult]:
        if self.calls >= self._max_calls:
            raise ProviderError("Tavily per-run call cap reached")
        self.calls += 1
        payload = await post_json(
            self._client,
            TAVILY_SEARCH_URL,
            {
                "query": query,
                "search_depth": "basic",
                "max_results": max(1, min(max_results, MAX_RESULTS)),
                "include_answer": False,
                "topic": "general",
            },
            headers={"Authorization": f"Bearer {self._api_key}"},
            timeout=30,
        )
        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            raise ProviderError("Tavily returned no results list")

        results: list[TavilyResult] = []
        for item in raw_results:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            url = str(item["url"])
            # Only web links are rendered in the UI; never pass through other schemes.
            if not url.startswith(("http://", "https://")):
                continue
            results.append(
                TavilyResult(
                    title=str(item.get("title") or url)[:200],
                    url=url,
                    content=str(item.get("content") or "")[:SNIPPET_CHARS],
                    published_date=(
                        str(item["published_date"]) if item.get("published_date") else None
                    ),
                )
            )
        return results
