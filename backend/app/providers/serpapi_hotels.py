from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from statistics import median
from typing import Any
from urllib.parse import quote

import httpx

from app.models.schemas import Destination, HotelPreferences, LodgingSample
from app.providers.cache import CacheBackend, TTLCache, cache_key
from app.providers.http import ProviderError, get_json

SERPAPI_URL = "https://serpapi.com/search"
HOTELS_CACHE_TTL = 6 * 3600
HOTELS_CACHE = TTLCache(ttl_seconds=HOTELS_CACHE_TTL)
RATING_FILTERS = {3.5: 7, 4.0: 8, 4.5: 9}
# Enough to show the spread around the median; SerpApi returns ~20 properties per page.
MAX_LODGING_SAMPLES = 20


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
    # Median of the matching properties: the upper end of the quoted range. None when the
    # cheapest property is the only one, so callers fall back to a single value.
    total_max: float | None = None
    nightly_max: float | None = None
    quotes_count: int = 0
    rating: float | None = None
    property_token: str | None = None
    samples: list[LodgingSample] = field(default_factory=list)


def _varint(value: int) -> bytes:
    out = b""
    while True:
        chunk = value & 0x7F
        value >>= 7
        if value:
            out += bytes([chunk | 0x80])
        else:
            return out + bytes([chunk])


def _field(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _date_field(year: int, month: int, day: int) -> bytes:
    return _varint(1 << 3) + _varint(year) + _varint(2 << 3) + _varint(month) + (
        _varint(3 << 3) + _varint(day)
    )


def google_hotels_stay_parameter(
    check_in: date, check_out: date, travelers: int, currency: str = "EUR"
) -> str:
    """Encode the stay in Google Hotels' `ts` protobuf (base64url, no padding).

    Google's hotel URLs carry dates, occupancy and currency in this parameter; the field
    layout was decoded from a real URL (SerpApi, "Decoding Protobuf Messages Without Access
    to the Schema"). Without it, Google opens the property with its own default dates.
    """
    dates = (
        _field(1, _date_field(check_in.year, check_in.month, check_in.day))
        + _field(2, _date_field(check_out.year, check_out.month, check_out.day))
        + _varint(3 << 3)
        + _varint(travelers)
    )
    stay = _field(1, _field(3, b"")) + _field(
        2, _field(2, dates) + _field(6, _varint(1 << 3) + _varint(1))
    )
    currency_field = _field(1, _field(7, currency.encode())) + _field(3, b"")
    message = _varint(1 << 3) + _varint(1) + _field(3, stay) + _field(5, currency_field)
    return base64.urlsafe_b64encode(message).decode().rstrip("=")


def google_hotels_search_url(
    *, name: str, city: str, check_in: date, check_out: date, travelers: int
) -> str:
    """Google Hotels results page for the property, pre-set to the same stay."""
    query = quote(f"{name}, {city}", safe="")
    stay = google_hotels_stay_parameter(check_in, check_out, travelers)
    return (
        f"https://www.google.com/travel/search?q={query}"
        f"&qs=CAE4AA&ts={stay}&hl=en&gl=IT&curr=EUR"
    )


class SerpApiHotelsProvider:
    """Cheapest accommodation quote plus the median of the matching set as an upper bound."""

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
        preferences: HotelPreferences | None = None,
    ) -> LodgingQuote | None:
        preferences = preferences or HotelPreferences()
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
        if preferences.min_rating is not None:
            params["rating"] = RATING_FILTERS[preferences.min_rating]
        if preferences.free_cancellation:
            params["free_cancellation"] = True

        data = await self._fetch(params)
        if data.get("error"):
            raise ProviderError(f"Google Hotels: {data['error']}")

        filter_notes: list[str] = []
        if preferences.min_rating is not None:
            filter_notes.append(f"rating {preferences.min_rating:g}+")
        if preferences.free_cancellation:
            filter_notes.append("free cancellation")
        if not preferences.include_vacation_rentals:
            filter_notes.append("hotels only")

        quotes: list[LodgingQuote] = []
        for property_ in data.get("properties") or []:
            property_type = property_.get("type")
            if not preferences.include_vacation_rentals and property_type != "hotel":
                continue
            overall_rating = property_.get("overall_rating")
            rating = (
                round(float(overall_rating), 1)
                if isinstance(overall_rating, (int, float))
                else None
            )
            if (
                preferences.min_rating is not None
                and rating is not None
                and rating < preferences.min_rating
            ):
                continue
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
            raw_token = property_.get("property_token")
            property_token = (
                raw_token if isinstance(raw_token, str) and raw_token else None
            )
            limitations = [
                "One unit quoted for the requested occupancy; room capacity and "
                "number of rooms are not verified.",
                "Taxes and fees may be excluded; check the provider before booking.",
            ]
            if filter_notes:
                limitations.append(f"Applied hotel filters: {', '.join(filter_notes)}.")
            quotes.append(
                LodgingQuote(
                    property_name=str(property_.get("name") or "Unknown property"),
                    property_type=property_type,
                    total=round(float(total), 2),
                    nightly=round(float(nightly), 2) if nightly is not None else None,
                    currency="EUR",
                    fetched_at=datetime.now(UTC),
                    source_url=source_url,
                    source_label=source,
                    limitations=limitations,
                    rating=rating,
                    property_token=property_token,
                )
            )

        if not quotes:
            return None

        cheapest = min(quotes, key=lambda quote: quote.total)
        # Spread towards the middle of the matching set: the cheapest property alone reads as
        # an average and hides that most of the list costs more.
        typical = round(median([quote.total for quote in quotes]), 2)
        if typical > cheapest.total:
            cheapest.total_max = typical
            if nights > 0:
                cheapest.nightly_max = round(typical / nights, 2)
        cheapest.quotes_count = len(quotes)

        ordered = sorted(quotes, key=lambda quote: quote.total)
        typical_index = min(
            range(len(ordered)), key=lambda index: abs(ordered[index].total - typical)
        )
        keep = list(range(min(len(ordered), MAX_LODGING_SAMPLES)))
        if typical_index not in keep:
            # The median can sit beyond the cap; swap it in so the upper end stays explainable.
            keep[-1] = typical_index
            keep.sort()
        cheapest.samples = []
        for index in keep:
            property_ = ordered[index]
            cheapest.samples.append(
                LodgingSample(
                    name=property_.property_name,
                    property_type=property_.property_type,
                    nightly=property_.nightly,
                    total=property_.total,
                    currency=property_.currency,
                    rating=property_.rating,
                    source_url=property_.source_url,
                    property_token=property_.property_token,
                    google_hotels_url=google_hotels_search_url(
                        name=property_.property_name,
                        city=destination.name,
                        check_in=check_in,
                        check_out=check_out,
                        travelers=travelers,
                    ),
                    is_cheapest=property_ is cheapest,
                    is_typical=index == typical_index,
                )
            )
        return cheapest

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
