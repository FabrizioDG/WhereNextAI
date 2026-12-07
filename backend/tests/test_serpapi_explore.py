from __future__ import annotations

import asyncio
from datetime import date, timedelta

import httpx

from app.models.schemas import SearchRequest
from app.providers.cache import TTLCache
from app.providers.serpapi import SerpApiExploreProvider


def make_request(**overrides) -> SearchRequest:
    today = date.today()
    payload = {
        "origin_airports": ["MXP", "LIN"],
        "earliest_departure": (today + timedelta(days=20)).isoformat(),
        "latest_return": (today + timedelta(days=50)).isoformat(),
        "duration_min": 3,
        "duration_max": 7,
        "travelers": 2,
        "budget_per_person_eur": 650,
        "max_flight_hours": 5,
        "interests": ["food"],
    }
    payload.update(overrides)
    return SearchRequest.model_validate(payload)


def test_explore_returns_candidates_and_the_full_destination_pool():
    first_next_month = (date.today().replace(day=1) + timedelta(days=32)).replace(day=1)
    departure = first_next_month + timedelta(days=5)
    payload = {
        "destinations": [
            {
                "destination_airport": {"code": "LIS"},
                "gps_coordinates": {"latitude": 38.72, "longitude": -9.14},
                "name": "Lisbon",
                "country": "Portugal",
                "start_date": departure.isoformat(),
                "end_date": (departure + timedelta(days=6)).isoformat(),
                "flight_duration": 165,
                "flight_price": 152,
                "number_of_stops": 0,
                "link": "https://www.google.com/travel/explore",
            },
            {
                # No sample itinerary, but the city is usable for the Flights fallback.
                "destination_airport": {"code": "ATH"},
                "gps_coordinates": {"latitude": 37.98, "longitude": 23.72},
                "name": "Athens",
                "country": "Greece",
            },
        ]
    }

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            provider = SerpApiExploreProvider(
                "test-key", client=client, max_calls=10, cache=TTLCache(ttl_seconds=60)
            )
            return await provider.search(
                make_request(
                    earliest_departure=departure.isoformat(),
                    latest_return=(departure + timedelta(days=15)).isoformat(),
                )
            )

    result = asyncio.run(run())

    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.destination.airport == "LIS"
    assert candidate.flight is not None
    assert candidate.flight.price == 76.0  # party total 152 for two adults
    assert {destination.airport for destination in result.destinations} == {"ATH", "LIS"}
