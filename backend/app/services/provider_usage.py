from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from functools import lru_cache

import httpx
from pydantic import SecretStr

from app.config import Settings
from app.providers.serpapi import fetch_account_usage
from app.providers.tavily import fetch_usage as fetch_tavily_usage

USAGE_CACHE_SECONDS = 60


@dataclass(frozen=True)
class ProviderUsage:
    """Account-level usage reported by the provider itself."""

    used: int
    limit: int | None = None


class ProviderUsageService:
    """SerpApi and Tavily usage from their account endpoints, cached briefly.

    The local counters (and the file counters before them) only know what this app spent since
    its database was created. The providers know the whole billing cycle, including runs from
    another deployment, another key on the same account, or a period that predates the counter.
    A provider failure falls back to the local counter in the API handler.
    """

    def __init__(self, ttl_seconds: int = USAGE_CACHE_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._cache: dict[str, tuple[float, ProviderUsage | None]] = {}

    async def get(self, settings: Settings) -> dict[str, ProviderUsage]:
        now = time.monotonic()
        found: dict[str, ProviderUsage] = {}
        pending: dict[str, str] = {}

        if settings.serpapi_key is not None:
            self._remember("serpapi", now, found, pending, settings.serpapi_key)
        if settings.tavily_api_key is not None:
            self._remember("tavily", now, found, pending, settings.tavily_api_key)

        if pending:
            async with httpx.AsyncClient() as client:
                fetchers = [
                    fetch_account_usage(pending["serpapi"], client=client)
                    if name == "serpapi"
                    else fetch_tavily_usage(pending["tavily"], client=client)
                    for name in pending
                ]
                results = await asyncio.gather(*fetchers, return_exceptions=True)
            for name, result in zip(pending, results, strict=True):
                value: ProviderUsage | None = None
                if isinstance(result, tuple):
                    used, limit = result
                    value = ProviderUsage(used=used, limit=limit)
                self._cache[name] = (now, value)
                if value is not None:
                    found[name] = value

        return found

    def _remember(
        self,
        name: str,
        now: float,
        found: dict[str, ProviderUsage],
        pending: dict[str, str],
        key: SecretStr,
    ) -> None:
        cached = self._cache.get(name)
        if cached is not None and now - cached[0] < self._ttl:
            if cached[1] is not None:
                found[name] = cached[1]
        else:
            pending[name] = key.get_secret_value()


@lru_cache
def get_provider_usage_service() -> ProviderUsageService:
    return ProviderUsageService()
