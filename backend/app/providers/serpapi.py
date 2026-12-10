from __future__ import annotations

import logging
import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Any

import httpx

from app.models.schemas import Candidate, Destination, FlightOffer, SearchRequest
from app.providers.base import ProviderResult
from app.providers.cache import CacheBackend, TTLCache, cache_key
from app.providers.fixtures import airport_interests
from app.providers.http import ProviderError, get_json

logger = logging.getLogger(__name__)

SERPAPI_URL = "https://serpapi.com/search"
SERPAPI_ACCOUNT_URL = "https://serpapi.com/account.json"
EXPLORE_CACHE = TTLCache(ttl_seconds=3600)
EXPLORE_CACHE_TTL = 3600

# Google Explore's buckets, as documented. Values are approximate nights.
TRAVEL_DURATION_BUCKETS: dict[int, tuple[int, int]] = {
    1: (2, 5),  # weekend
    2: (5, 8),  # one week
    3: (12, 16),  # two weeks
}
MAX_ADULTS = 9


def _add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    return date(day.year + index // 12, index % 12 + 1, 1)


def _month_starts(start: date, end: date) -> list[date]:
    cursor = start.replace(day=1)
    last = end.replace(day=1)
    months: list[date] = []
    while cursor <= last:
        months.append(cursor)
        cursor = _add_months(cursor, 1)
    return months


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")


def _price(candidate: Candidate) -> float:
    if candidate.flight and candidate.flight.price is not None:
        return candidate.flight.price
    return float("inf")


async def fetch_account_usage(
    api_key: str, *, client: httpx.AsyncClient
) -> tuple[int, int | None] | None:
    """Account-level searches used this month, free endpoint. Returns (used, monthly limit)."""
    payload = await get_json(
        client, SERPAPI_ACCOUNT_URL, {"api_key": api_key}, timeout=5
    )
    used = payload.get("this_month_usage")
    if not isinstance(used, int) or isinstance(used, bool) or used < 0:
        return None
    limit = payload.get("searches_per_month")
    return used, limit if isinstance(limit, int) and limit > 0 else None


class SerpApiExploreProvider:
    """Live destination discovery through SerpApi Google Travel Explore (month buckets)."""

    name = "serpapi_google_travel_explore"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient,
        max_calls: int = 10,
        cache: CacheBackend | None = None,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._max_calls = max(0, max_calls)
        self._cache = cache or EXPLORE_CACHE
        self.calls = 0

    async def search(self, request: SearchRequest) -> ProviderResult:
        warnings: list[str] = []
        months = self._months(request, warnings)
        if not months:
            return ProviderResult(
                candidates=[],
                provider_calls=0,
                warnings=warnings,
                no_results_reason=self._outside_horizon_reason(request),
            )
        buckets = self._buckets(request)
        if not buckets:
            warnings.append(
                "Google Explore has no duration bucket for this trip length; "
                "use 2-8 or 12-16 nights."
            )
            return ProviderResult(
                candidates=[],
                provider_calls=0,
                warnings=warnings,
                no_results_reason=(
                    f"Google Explore books trips in roughly 2–5, 5–8 or 12–16 night "
                    f"buckets, and {request.duration_min}–{request.duration_max} nights "
                    "falls between them. Try a trip length such as 3–7 or 12–14 nights."
                ),
            )

        party = min(request.travelers, MAX_ADULTS)
        if request.travelers > MAX_ADULTS:
            warnings.append(
                "Google Explore quotes up to 9 adults; fares cover 9 travellers, "
                "not the full party."
            )

        by_id: dict[str, Candidate] = {}
        pool: dict[str, Destination] = {}
        missing_profiles = 0
        partial = False

        for month in months:
            for bucket in buckets:
                if self.calls >= self._max_calls:
                    partial = True
                    warnings.append(
                        f"Provider call limit ({self._max_calls}) reached; results may be partial."
                    )
                    break
                try:
                    data = await self._fetch(
                        {
                            "engine": "google_travel_explore",
                            "departure_id": ",".join(request.origin_airports),
                            "type": 1,
                            "month": month.month,
                            "travel_duration": bucket,
                            "travel_class": 1,
                            "adults": party,
                            "currency": "EUR",
                            "hl": "en",
                            "gl": "it",
                        }
                    )
                except ProviderError as exc:
                    partial = True
                    warnings.append(f"Google Explore request failed: {exc}")
                    continue

                error = data.get("error")
                if error:
                    message = str(error)
                    if message.startswith("Empty results"):
                        warnings.append(
                            "One Explore month/duration combination returned no itineraries."
                        )
                    else:
                        warnings.append(f"Google Explore: {message}")
                    continue
                for row in data.get("destinations", []):
                    destination = self._destination(row)
                    if destination is None:
                        continue
                    pool.setdefault(destination.airport, destination)
                    candidate = self._candidate(row, request, party)
                    if candidate is None:
                        continue
                    if not candidate.destination.interests:
                        missing_profiles += 1
                    existing = by_id.get(candidate.destination.stable_id)
                    if existing is None or _price(candidate) < _price(existing):
                        by_id[candidate.destination.stable_id] = candidate
            if partial:
                break

        if missing_profiles:
            warnings.append(
                f"{missing_profiles} destinations have no curated interest profile; "
                "interests are not scored for them."
            )

        no_results_reason = None
        if not by_id:
            no_results_reason = (
                "Google Explore returned no destinations for this window and trip length. "
                "Try another month, a different trip length or different origin airports."
            )

        return ProviderResult(
            candidates=list(by_id.values()),
            provider_calls=self.calls,
            warnings=warnings,
            no_results_reason=no_results_reason,
            destinations=list(pool.values()),
        )

    def _months(self, request: SearchRequest, warnings: list[str]) -> list[date]:
        months = _month_starts(request.earliest_departure, request.latest_return)
        first = date.today().replace(day=1)
        horizon = _add_months(first, 5)
        usable = [month for month in months if first <= month <= horizon]
        if usable and len(usable) < len(months):
            warnings.append(
                "Google Explore covers only the next six months; later months were omitted."
            )
        elif not usable:
            warnings.append(
                "Google Explore covers only the next six months; none of the requested "
                "months can be searched."
            )
        if len(usable) > 6:
            warnings.append(
                "The Explore search used the first six months of the requested window."
            )
        return usable[:6]

    def _outside_horizon_reason(self, request: SearchRequest) -> str:
        horizon = _add_months(date.today().replace(day=1), 5)
        return (
            "Google Explore only covers about the next six months (through "
            f"{horizon.strftime('%B %Y')}). Your window starts in "
            f"{request.earliest_departure.strftime('%B %Y')}, so it cannot be searched yet. "
            "Move the departure earlier, or switch DATA_MODE=fixture to explore the sample "
            "dataset."
        )

    def _buckets(self, request: SearchRequest) -> list[int]:
        return [
            bucket
            for bucket, (low, high) in TRAVEL_DURATION_BUCKETS.items()
            if low <= request.duration_max and high >= request.duration_min
        ]

    async def _fetch(self, params: dict[str, Any]) -> dict[str, Any]:
        key = cache_key("serpapi_explore_v1", params)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        self.calls += 1
        data = await get_json(
            self._client,
            SERPAPI_URL,
            {**params, "api_key": self._api_key},
            timeout=40,
        )
        self._cache.set(key, data, EXPLORE_CACHE_TTL, "serpapi")
        return data

    def _destination(self, row: dict[str, Any]) -> Destination | None:
        airport = (row.get("destination_airport") or {}).get("code")
        coords = row.get("gps_coordinates") or {}
        name = row.get("name")
        country = row.get("country")
        lat = coords.get("latitude")
        lon = coords.get("longitude")
        if airport is None or name is None or country is None or lat is None or lon is None:
            return None
        return Destination(
            stable_id=f"{_slug(str(name))}-{str(airport).lower()}",
            name=str(name),
            country=str(country),
            airport=str(airport).upper(),
            lat=float(lat),
            lon=float(lon),
            interests=airport_interests().get(str(airport).upper(), []),
        )

    def _candidate(
        self, row: dict[str, Any], request: SearchRequest, party: int
    ) -> Candidate | None:
        destination = self._destination(row)
        departure = _parse_date(row.get("start_date"))
        return_date = _parse_date(row.get("end_date"))
        duration = row.get("flight_duration")
        if destination is None or departure is None or return_date is None or duration is None:
            return None

        raw_price = row.get("flight_price")
        per_person = (
            round(float(raw_price) / party, 2)
            if isinstance(raw_price, (int, float)) and party > 0
            else None
        )
        stops = row.get("number_of_stops")
        limitations = [
            "Google Explore sample itinerary; fare is indicative, not a confirmed quote.",
            "Party total converted to per person using the quoted party size.",
            "Taxes, fees and checked bags are not verified.",
        ]
        if len(request.origin_airports) > 1:
            limitations.append("Specific departure airport is not reported by the provider.")
        if stops is None:
            limitations.append("Number of stops not reported; assumed direct.")

        link = row.get("link")
        source_url = link if isinstance(link, str) and link.startswith("https://") else None
        warnings = []
        if per_person is None:
            warnings.append("No fare returned for this itinerary.")

        flight = FlightOffer(
            origin=", ".join(request.origin_airports),
            destination=destination.airport,
            departure_date=departure,
            return_date=return_date,
            duration_minutes=int(duration),
            stops=int(stops or 0),
            price=per_person,
            currency="EUR",
            price_basis="round_trip_per_person",
            party_size=party,
            fetched_at=datetime.now(UTC),
            source_url=source_url,
            limitations=limitations,
        )
        return Candidate(destination=destination, flight=flight, warnings=warnings)
