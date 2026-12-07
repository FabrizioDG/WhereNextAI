from __future__ import annotations

import asyncio
import os
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app.config import Settings
from app.models.schemas import (
    Candidate,
    ClimateSummary,
    Destination,
    DestinationReport,
    FlightOffer,
    InterestFit,
    LodgingSample,
    ReportHighlight,
    SearchRequest,
)
from app.providers.base import ProviderResult
from app.providers.serpapi_hotels import LodgingQuote
from app.services.cost_research import CostResearchResult
from app.services.destination_research import ResearchOutcome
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


def build_candidates() -> list[Candidate]:
    """A shortlist's worth of in-window Explore samples across three destinations."""
    rows = [
        ("Lisbon", "LIS", 38.72, -9.14),
        ("Porto", "OPO", 41.24, -8.68),
        ("Athens", "ATH", 37.98, 23.72),
    ]
    candidates = []
    for name, code, lat, lon in rows:
        candidate = build_candidate()
        candidate.destination = Destination(
            stable_id=f"{name.lower()}-{code.lower()}",
            name=name,
            country="Portugal",
            airport=code,
            lat=lat,
            lon=lon,
            interests=["food"],
        )
        candidates.append(candidate)
    return candidates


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
    return Settings(data_mode="live", serpapi_key="test-key", hotel_estimates_enabled=True)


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
    assert response.meta.no_results_reason is not None
    assert "hard filters" in response.meta.no_results_reason
    assert "outside 3–7 nights" in response.meta.no_results_reason


def test_live_search_keeps_provider_no_results_reason():
    class EmptyDiscovery:
        name = "empty_discovery"
        calls = 0

        async def search(self, request: SearchRequest) -> ProviderResult:
            return ProviderResult(
                candidates=[],
                provider_calls=0,
                no_results_reason="Dates are outside the provider horizon.",
            )

    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=EmptyDiscovery(),
            climate=FakeClimate(),
        )
    )

    assert response.candidates == []
    assert response.meta.no_results_reason == "Dates are outside the provider horizon."


class EmptyExplore:
    """Explore returned no destination: the hybrid has to price the curated list."""

    name = "serpapi_google_travel_explore"

    def __init__(self) -> None:
        self.calls = 1

    async def search(self, request: SearchRequest) -> ProviderResult:
        return ProviderResult(candidates=[], provider_calls=1, destinations=[])


class FakeExplore:
    """Explore's answer: sample itineraries plus every destination it named."""

    name = "serpapi_google_travel_explore"

    def __init__(self, candidates, destinations) -> None:
        self.candidates = candidates
        self.destinations = destinations
        self.calls = 1

    async def search(self, request: SearchRequest) -> ProviderResult:
        return ProviderResult(
            candidates=self.candidates,
            provider_calls=1,
            destinations=self.destinations,
        )


def test_live_search_discovers_with_flights_on_the_curated_list():
    class Flights:
        name = "serpapi_google_flights"

        def __init__(self) -> None:
            self.calls = 0

        async def confirm(
            self, *, origins, destination, departure_date, return_date, travelers
        ) -> FlightOffer:
            self.calls += 1
            return FlightOffer(
                origin=", ".join(origins),
                destination=destination.airport,
                departure_date=departure_date,
                return_date=return_date,
                duration_minutes=165,
                stops=0,
                price=120,
                party_size=travelers,
                provider=self.name,
                fetched_at=datetime.now(UTC),
            )

    class Hotels:
        name = "serpapi_google_hotels"

        def __init__(self) -> None:
            self.calls = 0

        async def estimate(self, **kwargs) -> LodgingQuote:
            self.calls += 1
            return LodgingQuote(
                property_name="Hotel Example",
                property_type="hotel",
                total=300,
                nightly=50,
                currency="EUR",
                fetched_at=datetime.now(UTC),
                source_url="https://example.com/hotel",
                source_label="Official site",
                limitations=[],
                quotes_count=4,
                samples=[
                    LodgingSample(
                        name="Hotel Example",
                        property_type="hotel",
                        nightly=50,
                        total=300,
                        rating=4.3,
                        source_url="https://example.com/hotel",
                        is_cheapest=True,
                    )
                ],
            )

    flights = Flights()
    hotels = Hotels()
    response = asyncio.run(
        run_search(
            build_request(include_hotels=True),
            live_settings(),
            discovery=EmptyExplore(),
            climate=FakeClimate(),
            flights=flights,
            hotels=hotels,
        )
    )

    assert len(response.candidates) == 10  # 14-call cap - 1 Explore - 3 hotel estimates
    assert response.meta.discovery_mode == "flights_curated"
    assert len(response.meta.shortlist) == 3
    assert flights.calls == 10  # one lookup per destination, no confirmation call
    assert hotels.calls == 3
    assert response.meta.provider_calls == 16  # 1 explore + 10 flights + 3 hotels + 2 climate
    assert response.meta.provider_calls_by_provider == {
        "serpapi_google_travel_explore": 1,
        "serpapi_google_flights": 10,
        "fake_climate": 2,
        "serpapi_google_hotels": 3,
    }
    assert any("sample itineraries fell inside your dates" in w for w in response.meta.warnings)
    for candidate in response.candidates:
        assert candidate.flight is not None
        assert candidate.flight.provider == "serpapi_google_flights"
    shortlisted = [candidate for candidate in response.candidates if candidate.shortlisted]
    assert shortlisted
    assert all(candidate.cost is not None for candidate in shortlisted)
    assert all(candidate.cost.flight == 120 for candidate in shortlisted if candidate.cost)
    assert all(
        candidate.cost.lodging_samples[0].name == "Hotel Example"
        for candidate in shortlisted
        if candidate.cost
    )


def test_hybrid_prices_the_explore_destinations_when_samples_miss_the_window():
    class Flights:
        name = "serpapi_google_flights"

        def __init__(self) -> None:
            self.calls = 0

        async def confirm(self, **kwargs) -> FlightOffer:
            self.calls += 1
            return FlightOffer(
                origin="MXP",
                destination=kwargs["destination"].airport,
                departure_date=kwargs["departure_date"],
                return_date=kwargs["return_date"],
                duration_minutes=165,
                stops=0,
                price=250,
                party_size=kwargs["travelers"],
                provider=self.name,
                fetched_at=datetime.now(UTC),
            )

    late = build_candidate()
    late.flight = late.flight.model_copy(
        update={
            "departure_date": late.flight.departure_date + timedelta(days=60),
            "return_date": late.flight.return_date + timedelta(days=60),
        }
    )
    destinations = [
        Destination(
            stable_id="athens-ath",
            name="Athens",
            country="Greece",
            airport="ATH",
            lat=37.98,
            lon=23.72,
        ),
        Destination(
            stable_id="zanzibar-znz",
            name="Zanzibar",
            country="Tanzania",
            airport="ZNZ",
            lat=-6.22,
            lon=39.22,
        ),
    ]
    flights = Flights()
    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeExplore([late], destinations),
            climate=FakeClimate(),
            flights=flights,
        )
    )

    airports = {candidate.destination.airport for candidate in response.candidates}
    assert response.meta.discovery_mode == "flights_curated"
    assert "ATH" in airports  # Explore's European find is priced
    assert "ZNZ" not in airports  # outside Europe the curated list decides
    assert "BKK" in airports  # curated long-haul, so the map is not Europe-only
    assert len(response.candidates) == 10  # 14-call cap - 1 Explore - 3 hotel estimates
    assert flights.calls == 10
    assert response.meta.filtered["outside_date_window"] == 0
    assert response.meta.provider_calls_by_provider == {
        "serpapi_google_travel_explore": 1,
        "serpapi_google_flights": 10,
        "fake_climate": 2,
    }
    assert any("fell inside your dates" in warning for warning in response.meta.warnings)


def test_hybrid_keeps_explore_samples_that_fit_the_window():
    class Flights:
        name = "serpapi_google_flights"

        def __init__(self) -> None:
            self.calls = 0

        async def confirm(self, **kwargs) -> FlightOffer:
            self.calls += 1
            return FlightOffer(
                origin="MXP",
                destination=kwargs["destination"].airport,
                departure_date=kwargs["departure_date"],
                return_date=kwargs["return_date"],
                duration_minutes=165,
                stops=0,
                price=120,
                party_size=kwargs["travelers"],
                provider=self.name,
                fetched_at=datetime.now(UTC),
            )

    flights = Flights()
    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeExplore(build_candidates(), []),
            climate=FakeClimate(),
            flights=flights,
        )
    )

    assert response.meta.discovery_mode == "explore"
    assert len(response.candidates) == 3
    assert flights.calls == 3  # shortlist confirmation only, no discovery lookups
    assert not any("fell inside your dates" in warning for warning in response.meta.warnings)
    assert all(candidate.cost is not None for candidate in response.candidates)


def test_disabled_hotels_skip_lodging_and_keep_flight_confirmation():
    class Flights:
        name = "serpapi_google_flights"

        def __init__(self) -> None:
            self.calls = 0

        async def confirm(self, **kwargs) -> FlightOffer:
            self.calls += 1
            return FlightOffer(
                origin="MXP",
                destination=kwargs["destination"].airport,
                departure_date=kwargs["departure_date"],
                return_date=kwargs["return_date"],
                duration_minutes=165,
                stops=0,
                price=120,
                party_size=kwargs["travelers"],
                provider=self.name,
                fetched_at=datetime.now(UTC),
            )

    class Hotels:
        name = "serpapi_google_hotels"

        def __init__(self) -> None:
            self.calls = 0

        async def estimate(self, **kwargs) -> LodgingQuote:
            self.calls += 1
            raise AssertionError("hotel estimates must not run when disabled")

    flights = Flights()
    hotels = Hotels()
    response = asyncio.run(
        run_search(
            build_request(include_hotels=True),
            Settings(data_mode="live", serpapi_key="test-key", hotel_estimates_enabled=False),
            discovery=FakeMultiDiscovery(build_candidates()),
            climate=FakeClimate(),
            flights=flights,
            hotels=hotels,
        )
    )

    assert flights.calls == 3  # one confirmation per shortlisted sample
    assert hotels.calls == 0
    assert "serpapi_google_hotels" not in response.meta.provider_calls_by_provider
    assert response.meta.hotels_enabled is False
    candidate = response.candidates[0]
    assert candidate.cost is not None
    assert candidate.cost.flight == 120
    assert candidate.cost.lodging is None
    assert candidate.cost.total_min is None
    assert candidate.budget_verdict == "unknown"
    assert any("HOTEL_ESTIMATES_ENABLED=false" in warning for warning in response.meta.warnings)


def test_hotels_are_not_searched_unless_requested():
    class Flights:
        name = "serpapi_google_flights"
        calls = 0

        async def confirm(self, **kwargs) -> FlightOffer:
            self.calls += 1
            return FlightOffer(
                origin="MXP",
                destination=kwargs["destination"].airport,
                departure_date=kwargs["departure_date"],
                return_date=kwargs["return_date"],
                duration_minutes=165,
                stops=0,
                price=120,
                party_size=kwargs["travelers"],
                provider=self.name,
                fetched_at=datetime.now(UTC),
            )

    class Hotels:
        name = "serpapi_google_hotels"
        calls = 0

        async def estimate(self, **kwargs) -> LodgingQuote:
            self.calls += 1
            raise AssertionError("hotel estimates must not run when not requested")

    flights = Flights()
    hotels = Hotels()
    response = asyncio.run(
        run_search(
            build_request(),  # include_hotels defaults to false
            live_settings(),  # server allows hotel estimates
            discovery=FakeMultiDiscovery(build_candidates()),
            climate=FakeClimate(),
            flights=flights,
            hotels=hotels,
        )
    )

    assert flights.calls == 3  # one confirmation per shortlisted sample
    assert hotels.calls == 0
    assert response.meta.hotels_enabled is True
    assert "serpapi_google_hotels" not in response.meta.provider_calls_by_provider
    candidate = response.candidates[0]
    assert candidate.cost is not None
    assert candidate.cost.total_min is None
    assert any("not requested" in warning for warning in response.meta.warnings)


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


def test_live_search_without_injected_providers_shares_usage_counter(monkeypatch):
    """Guards the no-injection path: the cap check must use the shared, path-backed counter."""
    from app.services import discovery as discovery_module
    from app.services.usage import UsageService

    class Flights:
        name = "serpapi_google_flights"

        def __init__(self) -> None:
            self.calls = 0

        async def confirm(self, **kwargs) -> FlightOffer:
            self.calls += 1
            return FlightOffer(
                origin="MXP",
                destination=kwargs["destination"].airport,
                departure_date=kwargs["departure_date"],
                return_date=kwargs["return_date"],
                duration_minutes=165,
                stops=0,
                price=120,
                party_size=kwargs["travelers"],
                provider=self.name,
                fetched_at=datetime.now(UTC),
            )

    usage_dir = Path(__file__).parents[1] / "data" / f"usage-test-{os.urandom(4).hex()}"
    usage_dir.mkdir(parents=True)
    service = UsageService(usage_dir)
    monkeypatch.setattr(discovery_module, "get_usage_service", lambda: service)
    monkeypatch.setattr(
        discovery_module, "SerpApiExploreProvider", lambda *a, **k: FakeDiscovery(build_candidate())
    )
    monkeypatch.setattr(discovery_module, "OpenMeteoClimateProvider", lambda *a, **k: FakeClimate())
    monkeypatch.setattr(discovery_module, "SerpApiFlightsProvider", lambda *a, **k: Flights())
    monkeypatch.setattr(discovery_module, "SerpApiHotelsProvider", lambda *a, **k: None)

    try:
        response = asyncio.run(run_search(build_request(), live_settings()))
        # One Explore call plus the shortlist fare confirmation.
        assert response.meta.serpapi_monthly_used == 2
        assert service.serpapi.count() == 2
    finally:
        shutil.rmtree(usage_dir, ignore_errors=True)


class FakeResearcher:
    """Stands in for the Tavily/LLM pipeline so the orchestration can be asserted."""

    def __init__(self, max_destinations: int = 10) -> None:
        self.max_destinations = max_destinations
        self.researched = 0

    async def research(
        self, destination, *, travel_year, month, interests, window_start, window_end
    ) -> ResearchOutcome:
        self.researched += 1
        report = DestinationReport(
            stable_id=destination.stable_id,
            travel_year=travel_year,
            month=month,
            version=1,
            fetched_at=datetime.now(UTC),
            daily_spending_min=30,
            daily_spending_max=50,
            lodging_nightly_min=80,
            lodging_nightly_max=120,
            interest_fit=[
                InterestFit(interest="food", score=80, rationale="Markets mentioned.")
            ],
            highlights=[
                ReportHighlight(
                    kind="activity",
                    title="Alfama walk",
                    source_url="https://example.com/alfama",
                )
            ],
        )
        return ResearchOutcome(report=report, tavily_calls=2, llm_calls=1, llm_tokens=120)

    async def estimate(self, destination, month, travel_year) -> CostResearchResult:
        return CostResearchResult(
            daily_min_eur=30,
            daily_max_eur=50,
            lodging_nightly_min_eur=80,
            lodging_nightly_max_eur=120,
            fetched_at=datetime.now(UTC),
        )


class FakeMultiDiscovery:
    name = "fake_discovery"
    calls = 1

    def __init__(self, candidates: list[Candidate]) -> None:
        self.candidates = candidates

    async def search(self, request: SearchRequest) -> ProviderResult:
        return ProviderResult(candidates=self.candidates, provider_calls=1)


def test_live_search_researches_candidates_before_scoring():
    researcher = FakeResearcher()

    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeDiscovery(build_candidate()),
            climate=FakeClimate(),
            researcher=researcher,
        )
    )

    assert researcher.researched == 1
    assert response.meta.tavily_calls == 2
    assert response.meta.llm_calls == 1
    assert response.meta.llm_tokens == 120
    candidate = response.candidates[0]
    assert candidate.report is not None
    assert candidate.report.interest_fit[0].interest == "food"
    assert candidate.report.highlights[0].title == "Alfama walk"


class FailingResearcher:
    """A research pass that returns nothing usable: the candidate must stay honest."""

    max_destinations = 10

    async def research(self, destination, **kwargs) -> ResearchOutcome:
        return ResearchOutcome(warning="Research provider down.")

    async def estimate(self, destination, month, travel_year) -> CostResearchResult:
        return CostResearchResult(warning="No stored destination research.")


def test_failed_research_marks_the_candidate_provisional_and_drops_budget():
    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeDiscovery(build_candidate()),
            climate=FakeClimate(),
            researcher=FailingResearcher(),
        )
    )

    candidate = response.candidates[0]
    assert candidate.provisional is True
    assert candidate.report is None
    assert "budget" not in (candidate.component_scores or {})
    # The curated tags still score interests: the researched fit is unknown, not zero.
    assert candidate.interests_source == "curated"
    assert any("Research provider down" in warning for warning in candidate.warnings)


def test_research_budget_skips_candidates_and_says_so():
    second = build_candidate()
    second.destination = Destination(
        stable_id="porto-opo",
        name="Porto",
        country="Portugal",
        airport="OPO",
        lat=41.24,
        lon=-8.68,
    )
    researcher = FakeResearcher(max_destinations=1)

    response = asyncio.run(
        run_search(
            build_request(),
            live_settings(),
            discovery=FakeMultiDiscovery([build_candidate(), second]),
            climate=FakeClimate(),
            researcher=researcher,
        )
    )

    assert researcher.researched == 1
    assert response.meta.tavily_calls == 2
    skipped = [candidate for candidate in response.candidates if candidate.report is None]
    assert len(skipped) == 1
    assert any("skipped" in warning for warning in skipped[0].warnings)
    assert any("Destination research covered" in warning for warning in response.meta.warnings)
