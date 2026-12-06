from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import httpx

from app.models.schemas import Destination
from app.providers.cache import CacheBackend, TTLCache, cache_key
from app.providers.http import ProviderError, get_json

SERPAPI_URL = "https://serpapi.com/search"
HOTELS_CACHE_TTL = 6 * 3600
HOTELS_CACHE = TTLCache(ttl_seconds=HOTELS_CACHE_TTL)


@dataclass
class LodgingQuote:
    property_name: str
    property_type: str | None
    total: float
    nightly: float | None
    currency: str
    fetched_at: datetime
    source_url: str | None
    source_label: str | None
    limitations: list[str]


class SerpApiHotelsProvider:
    """Cheapest accommodation quote for the requested stay and occupancy."""

    name = "serpapi_google_hotels"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient,
        cache: CacheBackend | None = None,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._cache = cache or HOTELS_CACHE
        self.calls = 0

    async def estimate(
        self,
        *,
        destination: Destination,
        check_in: date,
        check_out: date,
        travelers: int,
        nights: int,
    ) -> LodgingQuote | None:
        params = {
            "engine": "google_hotels",
            "q": f"{destination.name}, {destination.country}",
            "check_in_date": check_in.isoformat(),
            "check_out_date": check_out.isoformat(),
            "adults": travelers,
            "currency": "EUR",
            "hl": "en",
            "gl": "it",
            "sort_by": 3,
        }
        data = await self._fetch(params)
        if data.get("error"):
            raise ProviderError(f"Google Hotels: {data['error']}")

        quotes: list[LodgingQuote] = []
        for property_ in data.get("properties") or []:
            total_rate = property_.get("total_rate") or {}
            nightly_rate = property_.get("rate_per_night") or {}
            total = total_rate.get("extracted_lowest")
            nightly = nightly_rate.get("extracted_lowest")
            if total is None and nightly is not None:
                total = float(nightly) * nights
            if total is None or float(total) <= 0:
                continue
            source = ((property_.get("prices") or [{}])[0] or {}).get("source")
            link = property_.get("link")
            source_url = link if isinstance(link, str) and link.startswith("https://") else None
            quotes.append(
                LodgingQuote(
                    property_name=str(property_.get("name") or "Unknown property"),
                    property_type=property_.get("type"),
                    total=round(float(total), 2),
                    nightly=round(float(nightly), 2) if nightly is not None else None,
                    currency="EUR",
                    fetched_at=datetime.now(UTC),
                    source_url=source_url,
                    source_label=source,
                    limitations=[
                        "One unit quoted for the requested occupancy; room capacity and "
                        "number of rooms are not verified.",
                        "Taxes and fees may be excluded; check the provider before booking.",
                        "Vacation rentals are included when they are the cheapest option.",
                    ],
                )
            )

        if not quotes:
            return None

        hotels = [quote for quote in quotes if quote.property_type == "hotel"]
        return min(hotels or quotes, key=lambda quote: quote.total)

    async def _fetch(self, params: dict[str, Any]) -> dict[str, Any]:
        key = cache_key("serpapi_hotels_v1", params)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        self.calls += 1
        data = await get_json(
            self._client,
            SERPAPI_URL,
            {**params, "api_key": self._api_key},
            timeout=60,
        )
        self._cache.set(key, data, HOTELS_CACHE_TTL, "serpapi")
        return data
