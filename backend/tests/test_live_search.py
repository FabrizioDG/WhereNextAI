from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest

from app.config import Settings
from app.models.schemas import Candidate, ClimateSummary, Destination, FlightOffer, SearchRequest
from app.providers.base import ProviderResult
from app.services.discovery import LiveProvidersUnavailable, run_search
from app.services.usage import SerpApiUsage


def build_request(**overrides) -> SearchRequest:
    today = date.today()
    payload = {
        "origin_airports": ["MXP"],
        "earliest_departure": (today + timedelta(days=20)).isoformat(),
        "latest_return": (today + timedelta(days=80)).isoformat(),
        "duration_min": 3,
        "duration_max": 7,
        "travelers": 2,
        "budget_per_person_eur": 650,
        "max_flight_hours": 5,
        "interests": ["food"],
    }
    payload.update(overrides)
    return SearchRequest.model_validate(payload)


def build_candidate(nights: int = 4) -> Candidate:
    departure = date.today() + timedelta(days=30)
    destination = Destination(
        stable_id="lisbon-lis",
        name="Lisbon",
        country="Portugal",
        airport="LIS",
        lat=38.72,
        lon=-9.14,
        interests=["food", "culture"],
    )
    flight = FlightOffer(
        origin="MXP",
        destination="LIS",
        departure_date=departure,
        return_date=departure + timedelta(days=nights),
        duration_minutes=165,
        stops=0,
        price=76,
        party_size=2,
        fetched_at=datetime.now(UTC),
    )
    return Candidate(destination=destination, flight=flight)


class FakeDiscovery:
    name = "fake_discovery"
    calls = 1

    def __init__(self, candidate: Candidate) -> None:
        self.candidate = candidate

    async def search(self, request: SearchRequest) -> ProviderResult:
        return ProviderResult(
            candidates=[self.candidate], provider_calls=1, warnings=["fake discovery"]
        )


class FakeClimate:
    name = "fake_climate"
    calls = 2

    def __init__(self) -> None:
        self.summary_calls = 0

    async def summary(self, **kwargs) -> ClimateSummary:
        self.summary_calls += 1
        return ClimateSummary(
            kind="historical",
            period="Jan 2023-2025",
            sample_count=90,
            daily_high_c=23,
            daily_low_c=14,
            wet_day_fraction=0.2,
            source="test",
        )


def live_settings() -> Settings:
    return Settings(data_mode="live", serpapi_key="test-key")


def test_live_search_combines_discovery_climate_and_scoring():
    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeDiscovery(build_candidate()),
            climate=FakeClimate(),
        )
    )

    assert response.mode == "live"
    assert len(response.candidates) == 1
    candidate = response.candidates[0]
    assert candidate.climate is not None
    assert candidate.flight is not None
    assert candidate.score is not None
    assert candidate.score_coverage == 0.55
    assert response.meta.provider_calls == 3
    assert response.meta.provider_calls_by_provider == {
        "fake_discovery": 1,
        "fake_climate": 2,
    }
    assert any("indicative" in warning for warning in response.meta.warnings)


def test_live_search_filters_out_wrong_duration():
    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeDiscovery(build_candidate(nights=12)),
            climate=FakeClimate(),
        )
    )

    assert response.candidates == []
    assert response.meta.filtered["outside_duration"] == 1
    assert any("No itineraries passed" in warning for warning in response.meta.warnings)


def test_live_search_without_key_raises_clear_error():
    with pytest.raises(LiveProvidersUnavailable, match="SERPAPI_KEY"):
        asyncio.run(run_search(build_request(), Settings(data_mode="live", serpapi_key=None)))


def test_open_meteo_calls_are_not_requested_without_candidates():
    class EmptyDiscovery:
        name = "empty_discovery"
        calls = 0

        async def search(self, request: SearchRequest) -> ProviderResult:
            return ProviderResult(candidates=[], provider_calls=1)

    climate = FakeClimate()
    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=EmptyDiscovery(),
            climate=climate,
        )
    )

    assert response.candidates == []
    assert climate.summary_calls == 0
    assert response.meta.provider_calls == 1


def test_usage_counter_persists_and_respects_cap(tmp_path):
    usage = SerpApiUsage(tmp_path / "usage.json")

    assert usage.remaining(2) == 2
    assert usage.record(1) == 1
    assert usage.remaining(2) == 1
    assert usage.record(1) == 2
    assert usage.remaining(2) == 0
