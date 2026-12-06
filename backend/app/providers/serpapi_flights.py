from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import httpx

from app.models.schemas import Destination, FlightOffer
from app.providers.cache import CacheBackend, TTLCache, cache_key
from app.providers.http import ProviderError, get_json

SERPAPI_URL = "https://serpapi.com/search"
FLIGHTS_CACHE_TTL = 3600
FLIGHTS_CACHE = TTLCache(ttl_seconds=FLIGHTS_CACHE_TTL)
MAX_ADULTS = 9


class SerpApiFlightsProvider:
    """Confirms a round-trip fare for a destination and sample dates with Google Flights."""

    name = "serpapi_google_flights"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient,
        cache: CacheBackend | None = None,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._cache = cache or FLIGHTS_CACHE
        self.calls = 0

    async def confirm(
        self,
        *,
        origins: list[str],
        destination: Destination,
        departure_date: date,
        return_date: date,
        travelers: int,
    ) -> FlightOffer | None:
        party = min(travelers, MAX_ADULTS)
        params = {
            "engine": "google_flights",
            "departure_id": ",".join(origins),
            "arrival_id": destination.airport,
            "outbound_date": departure_date.isoformat(),
            "return_date": return_date.isoformat(),
            "type": 1,
            "travel_class": 1,
            "adults": party,
            "currency": "EUR",
            "hl": "en",
            "gl": "it",
            "sort_by": 2,
        }
        data = await self._fetch(params)
        if data.get("error"):
            raise ProviderError(f"Google Flights: {data['error']}")

        options = [
            option
            for option in (data.get("best_flights") or []) + (data.get("other_flights") or [])
            if option.get("price") is not None and option.get("flights")
        ]
        if not options:
            return None

        best = min(options, key=lambda option: float(option["price"]))
        legs = best["flights"]
        duration = sum(int(leg.get("duration") or 0) for leg in legs)
        stops = max(0, len(legs) - 1)
        price = round(float(best["price"]) / party, 2)

        metadata = data.get("search_metadata") or {}
        link = metadata.get("google_flights_url")
        source_url = link if isinstance(link, str) and link.startswith("https://") else None

        return FlightOffer(
            origin=", ".join(origins),
            destination=destination.airport,
            departure_date=departure_date,
            return_date=return_date,
            duration_minutes=duration,
            stops=stops,
            price=price,
            currency="EUR",
            price_basis="round_trip_per_person",
            party_size=party,
            provider=self.name,
            fetched_at=datetime.now(UTC),
            source_url=source_url,
            limitations=[
                "Google Flights round-trip fare for the selected outbound option; "
                "return options are not expanded.",
                "Party total converted to per person using the quoted party size.",
                "Taxes, fees, bags and fare conditions depend on the selected fare.",
            ],
        )

    async def _fetch(self, params: dict[str, Any]) -> dict[str, Any]:
        key = cache_key("serpapi_flights_v1", params)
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
        self._cache.set(key, data, FLIGHTS_CACHE_TTL, "serpapi")
        return data
