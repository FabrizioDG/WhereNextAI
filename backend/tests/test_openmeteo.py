from __future__ import annotations

import asyncio
from datetime import date, timedelta

import httpx
import pytest

from app.models.schemas import SearchRequest
from app.providers.cache import TTLCache
from app.providers.http import ProviderError
from app.providers.openmeteo import OpenMeteoClimateProvider
from app.providers.serpapi import SerpApiExploreProvider, _add_months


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


def test_serpapi_maps_party_total_to_per_person():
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
                "destination_airport": {"code": "NOP"},
                "gps_coordinates": {"latitude": 1.0, "longitude": 2.0},
                "name": "No dates",
                "country": "Nowhere",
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
    assert candidate.destination.stable_id == "lisbon-lis"
    assert candidate.destination.airport == "LIS"
    assert candidate.flight is not None
    assert candidate.flight.price == 76.0
    assert candidate.flight.party_size == 2
    assert candidate.flight.price_basis == "round_trip_per_person"
    assert candidate.flight.origin == "MXP, LIN"
    assert candidate.flight.source_url == "https://www.google.com/travel/explore"
    assert result.provider_calls == 2  # one month x two duration buckets


def test_serpapi_outside_six_month_horizon_returns_no_candidates():
    today = date.today()

    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"destinations": []})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            provider = SerpApiExploreProvider(
                "test-key", client=client, max_calls=10, cache=TTLCache(ttl_seconds=60)
            )
            return await provider.search(
                make_request(
                    earliest_departure=(today + timedelta(days=220)).isoformat(),
                    latest_return=(today + timedelta(days=250)).isoformat(),
                )
            )

    result = asyncio.run(run())

    assert result.candidates == []
    assert any("six months" in warning for warning in result.warnings)
    assert result.no_results_reason is not None
    assert "six months" in result.no_results_reason
    assert result.provider_calls == 0


def test_serpapi_seventh_month_ahead_is_already_outside_horizon():
    """Explore accepts the current month plus five, as the 400 error states."""
    start = _add_months(date.today().replace(day=1), 6)

    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"destinations": []})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            provider = SerpApiExploreProvider(
                "test-key", client=client, max_calls=10, cache=TTLCache(ttl_seconds=60)
            )
            return await provider.search(
                make_request(
                    earliest_departure=start.isoformat(),
                    latest_return=(start + timedelta(days=20)).isoformat(),
                )
            )

    result = asyncio.run(run())

    assert result.provider_calls == 0
    assert result.no_results_reason is not None
    horizon = _add_months(date.today().replace(day=1), 5).strftime("%B %Y")
    assert horizon in result.no_results_reason


def test_serpapi_reports_trip_length_gap_between_buckets():
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"destinations": []})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            provider = SerpApiExploreProvider(
                "test-key", client=client, max_calls=10, cache=TTLCache(ttl_seconds=60)
            )
            return await provider.search(make_request(duration_min=9, duration_max=11))

    result = asyncio.run(run())

    assert result.candidates == []
    assert result.provider_calls == 0
    assert result.no_results_reason is not None
    assert "9–11 nights" in result.no_results_reason


def test_openmeteo_summarizes_three_sample_years():
    payload = {
        "daily": {
            "temperature_2m_max": [10, 20],
            "temperature_2m_min": [0, 10],
            "precipitation_sum": [0, 2],
            "wind_speed_10m_max": [30, 50],
        }
    }

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            provider = OpenMeteoClimateProvider(client=client, cache=TTLCache(ttl_seconds=60))
            summary = await provider.summary(
                lat=38.72, lon=-9.14, month=1, years=(2023, 2024, 2025)
            )
            return provider, summary

    provider, summary = asyncio.run(run())

    assert summary.kind == "historical"
    assert summary.sample_count == 6
    assert summary.daily_high_c == 15.0
    assert summary.daily_low_c == 5.0
    assert summary.wet_day_fraction == 0.5
    assert summary.wind_max_kmh == 50.0
    assert provider.calls == 3


def test_openmeteo_rejects_empty_payload():
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"daily": {"temperature_2m_max": []}})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            provider = OpenMeteoClimateProvider(client=client, cache=TTLCache(ttl_seconds=60))
            await provider.summary(lat=1, lon=2, month=1, years=(2025,))

    with pytest.raises(ProviderError, match="no usable climate data"):
        asyncio.run(run())
