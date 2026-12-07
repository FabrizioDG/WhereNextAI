from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

from app.models.schemas import (
    Candidate,
    ClimateSummary,
    Destination,
    FlightOffer,
    LodgingSample,
    SearchRequest,
)
from app.providers.base import ProviderResult
from app.providers.serpapi_hotels import LodgingQuote
from app.services.costs import enrich_shortlist


def build_request(**overrides) -> SearchRequest:
    today = date.today()
    payload = {
        "origin_airports": ["MXP"],
        "earliest_departure": (today + timedelta(days=20)).isoformat(),
        "latest_return": (today + timedelta(days=80)).isoformat(),
        "duration_min": 3,
        "duration_max": 7,
        "travelers": 2,
        "budget_per_person_eur": 200,
        "max_flight_hours": 5,
        "interests": ["food"],
    }
    payload.update(overrides)
    return SearchRequest.model_validate(payload)


def build_candidate(price: float = 100, score: float = 80) -> Candidate:
    departure = date.today() + timedelta(days=30)
    destination = Destination(
        stable_id="athens-ath",
        name="Athens",
        country="Greece",
        airport="ATH",
        lat=37.98,
        lon=23.72,
        interests=["food"],
    )
    flight = FlightOffer(
        origin="MXP",
        destination="ATH",
        departure_date=departure,
        return_date=departure + timedelta(days=7),
        duration_minutes=145,
        stops=0,
        price=price,
        party_size=2,
        provider="serpapi_google_travel_explore",
        fetched_at=datetime.now(UTC),
    )
    climate = ClimateSummary(
        kind="historical",
        period="January 2023-2025",
        sample_count=90,
        daily_high_c=14,
        daily_low_c=7,
        wet_day_fraction=0.2,
        source="test",
    )
    return Candidate(destination=destination, flight=flight, climate=climate, score=score)


class FakeFlights:
    name = "fake_flights"
    calls = 0

    async def confirm(self, **kwargs) -> FlightOffer:
        self.calls += 1
        departure = kwargs.get("departure_date", date.today() + timedelta(days=30))
        return_date = kwargs.get("return_date", departure + timedelta(days=7))
        destination = kwargs.get("destination")
        return FlightOffer(
            origin="MXP",
            destination=destination.airport if destination else "ATH",
            departure_date=departure,
            return_date=return_date,
            duration_minutes=150,
            stops=0,
            price=120,
            party_size=2,
            provider="serpapi_google_flights",
            fetched_at=datetime.now(UTC),
        )


class FakeHotels:
    name = "fake_hotels"
    calls = 0

    async def estimate(self, **kwargs) -> LodgingQuote:
        self.calls += 1
        return LodgingQuote(
            property_name="Hotel Example",
            property_type="hotel",
            total=300,
            nightly=43,
            currency="EUR",
            fetched_at=datetime.now(UTC),
            source_url="https://example.com/hotel",
            source_label="Official site",
            limitations=[],
            total_max=500,
            nightly_max=71,
            quotes_count=5,
            samples=[
                LodgingSample(
                    name="Hotel Example",
                    property_type="hotel",
                    nightly=43,
                    total=300,
                    rating=4.2,
                    source_url="https://example.com/hotel",
                    property_token="TOKEN_EXAMPLE",
                    google_hotels_url="https://www.google.com/travel/hotels/entity/TOKEN_EXAMPLE",
                    is_cheapest=True,
                ),
                LodgingSample(
                    name="Hotel Median",
                    property_type="hotel",
                    nightly=71,
                    total=500,
                    rating=4.0,
                    is_typical=True,
                ),
            ],
        )


def test_shortlist_builds_per_person_known_costs_and_budget_verdict():
    candidate = build_candidate()
    request = build_request(budget_per_person_eur=500)

    result = asyncio.run(
        enrich_shortlist(
            [candidate], request, FakeFlights(), FakeHotels(), size=3, include_hotels=True
        )
    )

    assert result.flights_calls == 1
    assert result.hotels_calls == 1
    assert candidate.shortlisted is True
    assert candidate.flight is not None and candidate.flight.price == 120
    assert candidate.cost is not None
    assert candidate.cost.flight == 120
    assert candidate.cost.lodging == 150  # 300 total / 2 travellers
    assert candidate.cost.lodging_min == 150
    assert candidate.cost.lodging_max == 250  # median 500 / 2 travellers
    assert candidate.cost.total_min == 270
    assert candidate.cost.nights == 7
    assert candidate.cost.rooms == 1
    assert candidate.cost.completeness == "partial"
    assert candidate.cost.daily_spending_min is None
    assert candidate.budget_verdict == "within"  # 270 known <= 500 budget
    assert [sample.name for sample in candidate.cost.lodging_samples] == [
        "Hotel Example",
        "Hotel Median",
    ]
    assert candidate.cost.lodging_samples[0].is_cheapest is True
    assert candidate.cost.lodging_samples[1].rating == 4.0
    assert candidate.cost.lodging_samples[0].google_hotels_url == (
        "https://www.google.com/travel/hotels/entity/TOKEN_EXAMPLE"
    )
    assert any("Shortlist" in warning for warning in result.warnings)


def test_over_budget_total_is_removed_from_shortlist():
    candidate = build_candidate()
    request = build_request(budget_per_person_eur=200)

    result = asyncio.run(
        enrich_shortlist(
            [candidate], request, FakeFlights(), FakeHotels(), size=3, include_hotels=True
        )
    )

    assert candidate.cost is not None and candidate.cost.total_min == 270
    assert candidate.budget_verdict == "over"
    assert candidate.shortlisted is False
    assert any("Removed from the shortlist" in warning for warning in candidate.warnings)
    assert any("removed from the shortlist" in warning for warning in result.warnings)


def test_flights_only_budget_without_hotel_search_skips_lodging():
    class TrackingHotels(FakeHotels):
        summary_calls = 0

        async def estimate(self, **kwargs):
            self.summary_calls += 1
            return await super().estimate(**kwargs)

    hotels = TrackingHotels()
    candidate = build_candidate()
    request = build_request(budget_per_person_eur=150, budget_scope="flights")

    result = asyncio.run(
        enrich_shortlist([candidate], request, FakeFlights(), hotels, size=3)
    )

    assert hotels.summary_calls == 0
    assert result.hotels_calls == 0
    assert candidate.cost is not None
    assert candidate.cost.lodging is None
    assert candidate.cost.total_min == 120
    assert candidate.budget_verdict == "within"
    assert candidate.shortlisted is True
    assert any("not requested" in warning for warning in result.warnings)


def test_flights_only_budget_still_fetches_lodging_when_requested():
    hotels = FakeHotels()
    candidate = build_candidate()
    request = build_request(budget_per_person_eur=150, budget_scope="flights")

    result = asyncio.run(
        enrich_shortlist(
            [candidate], request, FakeFlights(), hotels, size=3, include_hotels=True
        )
    )

    assert hotels.calls == 1
    assert candidate.cost is not None
    assert candidate.cost.lodging == 150  # shown for information, not in the budget
    assert candidate.cost.total_min == 120
    assert candidate.budget_verdict == "within"  # budget compares the flight only
    assert any("estimated for information" in warning for warning in result.warnings)


def test_lodging_scope_without_hotel_search_keeps_unknown_total():
    candidate = build_candidate()
    request = build_request(budget_per_person_eur=500)

    result = asyncio.run(
        enrich_shortlist([candidate], request, FakeFlights(), FakeHotels(), size=3)
    )

    assert candidate.cost is not None
    assert candidate.cost.lodging is None
    assert candidate.cost.total_min is None
    assert candidate.budget_verdict == "unknown"
    assert any("include_hotels=false" in warning for warning in result.warnings)


def test_confirmed_flight_above_budget_is_removed():
    candidate = build_candidate(price=90)
    request = build_request(budget_per_person_eur=100, budget_scope="flights")

    asyncio.run(enrich_shortlist([candidate], request, FakeFlights(), FakeHotels(), size=3))

    assert candidate.flight is not None and candidate.flight.price == 120
    assert candidate.budget_verdict == "over"
    assert candidate.shortlisted is False
    assert any("confirmed flight fare exceeds" in warning for warning in candidate.warnings)


def test_missing_hotel_keeps_unknown_total():
    class NoHotels:
        name = "no_hotels"
        calls = 1

        async def estimate(self, **kwargs):
            return None

    candidate = build_candidate()
    request = build_request(budget_per_person_eur=500)

    asyncio.run(
        enrich_shortlist(
            [candidate], request, FakeFlights(), NoHotels(), size=3, include_hotels=True
        )
    )

    assert candidate.cost is not None
    assert candidate.cost.lodging is None
    assert candidate.cost.total_min is None
    assert candidate.cost.completeness == "unknown"
    assert candidate.budget_verdict == "unknown"
    assert any("No accommodation estimate" in warning for warning in candidate.warnings)


def test_disabled_hotels_keep_flight_cost_and_unknown_total():
    candidate = build_candidate()
    request = build_request(budget_per_person_eur=500)

    result = asyncio.run(
        enrich_shortlist(
            [candidate], request, FakeFlights(), None, size=3, include_hotels=True
        )
    )

    assert result.hotels_calls == 0
    assert candidate.cost is not None
    assert candidate.cost.flight == 120
    assert candidate.cost.lodging is None
    assert candidate.cost.total_min is None
    assert candidate.cost.completeness == "unknown"
    assert candidate.budget_verdict == "unknown"
    assert candidate.shortlisted is True
    assert any("HOTEL_ESTIMATES_ENABLED=false" in warning for warning in result.warnings)
    assert any(
        "no estimate is available" in assumption
        for assumption in candidate.cost.assumptions
    )


def test_shortlist_does_not_exceed_size_or_use_candidates_without_price():
    no_price = build_candidate(price=None)  # type: ignore[arg-type]
    candidates = [build_candidate(score=90), build_candidate(score=80), no_price]

    asyncio.run(
        enrich_shortlist(
            candidates,
            build_request(budget_per_person_eur=500),
            FakeFlights(),
            FakeHotels(),
            size=1,
        )
    )

    assert [candidate.shortlisted for candidate in candidates] == [True, False, False]
    assert no_price.cost is None


class FakeDiscovery:
    name = "fake_discovery"
    calls = 1

    def __init__(self, candidate: Candidate) -> None:
        self.candidate = candidate

    async def search(self, request: SearchRequest) -> ProviderResult:
        return ProviderResult(candidates=[self.candidate], provider_calls=1)


class FakeClimate:
    name = "fake_climate"
    calls = 0

    async def summary(self, **kwargs) -> ClimateSummary:
        return ClimateSummary(
            kind="historical",
            period="January 2023-2025",
            sample_count=90,
            daily_high_c=14,
            daily_low_c=7,
            wet_day_fraction=0.2,
            source="test",
        )


def test_live_search_attaches_shortlist_cost_and_meta():
    from app.config import Settings
    from app.services.discovery import run_search

    candidate = build_candidate()
    response = asyncio.run(
        run_search(
            build_request(budget_per_person_eur=500, include_hotels=True),
            Settings(data_mode="live", serpapi_key="test", hotel_estimates_enabled=True),
            discovery=FakeDiscovery(candidate),
            climate=FakeClimate(),
            flights=FakeFlights(),
            hotels=FakeHotels(),
        )
    )

    assert response.meta.shortlist == ["athens-ath"]
    assert response.meta.provider_calls == 3  # discovery + flights + hotels
    assert response.meta.provider_calls_by_provider == {
        "fake_discovery": 1,
        "fake_flights": 1,
        "fake_hotels": 1,
    }
    assert response.candidates[0].cost is not None
    assert response.candidates[0].cost.total_min == 270
    assert response.meta.budget_scope == "flights_and_lodging"
    assert response.candidates[0].budget_verdict == "within"


class TrackingFlights(FakeFlights):
    def __init__(self) -> None:
        self.calls = 0


class EmptyExplore:
    """Explore found nothing for the window: the hybrid prices the curated list."""

    name = "serpapi_google_travel_explore"
    calls = 1

    async def search(self, request: SearchRequest) -> ProviderResult:
        return ProviderResult(candidates=[], provider_calls=1, destinations=[])


def test_non_european_country_uses_curated_flights():
    from app.config import Settings
    from app.services.discovery import run_search

    flights = TrackingFlights()
    response = asyncio.run(
        run_search(
            build_request(
                budget_per_person_eur=500,
                country="Japan",
                earliest_departure=(date.today() + timedelta(days=40)).isoformat(),
                latest_return=(date.today() + timedelta(days=70)).isoformat(),
            ),
            Settings(data_mode="live", serpapi_key="test", hotel_estimates_enabled=True),
            discovery=EmptyExplore(),
            climate=FakeClimate(),
            flights=flights,
        )
    )

    assert response.meta.discovery_mode == "flights_curated"
    assert {candidate.destination.country for candidate in response.candidates} == {"Japan"}
    assert response.meta.shortlist
    assert flights.calls == 2  # Tokyo + Osaka
    assert any(
        "date-specific Google Flights lookup" in warning for warning in response.meta.warnings
    )
