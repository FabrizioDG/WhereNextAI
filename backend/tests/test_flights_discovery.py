from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

from app.models.schemas import Destination, FlightOffer, SearchRequest
from app.places import continent_for_country
from app.providers.http import ProviderError
from app.services.flights_discovery import (
    curated_destinations,
    discover_with_flights,
    discovery_pool,
    order_by_interests,
    sample_nights,
)


def build_request(**overrides) -> SearchRequest:
    departure = date.today() + timedelta(days=240)
    payload = {
        "origin_airports": ["MXP", "LIN"],
        "earliest_departure": departure.isoformat(),
        "latest_return": (departure + timedelta(days=14)).isoformat(),
        "duration_min": 10,
        "duration_max": 14,
        "travelers": 2,
        "budget_per_person_eur": 900,
        "max_flight_hours": 22,
        "interests": ["food", "culture"],
    }
    payload.update(overrides)
    return SearchRequest.model_validate(payload)


class FakeFlights:
    name = "fake_flights"

    def __init__(self, *, empty_airports=(), failing_airports=()) -> None:
        self.calls = 0
        self._empty = set(empty_airports)
        self._failing = set(failing_airports)

    async def confirm(
        self, *, origins, destination, departure_date, return_date, travelers
    ) -> FlightOffer | None:
        self.calls += 1
        if destination.airport in self._failing:
            raise ProviderError("Google Flights: upstream failed")
        if destination.airport in self._empty:
            return None
        return FlightOffer(
            origin=", ".join(origins),
            destination=destination.airport,
            departure_date=departure_date,
            return_date=return_date,
            duration_minutes=180,
            stops=0,
            price=120,
            currency="EUR",
            price_basis="round_trip_per_person",
            party_size=travelers,
            provider=self.name,
            fetched_at=datetime.now(UTC),
        )


def test_sample_nights_is_midpoint_clamped_to_the_window():
    assert sample_nights(build_request()) == 12

    departure = date.today() + timedelta(days=240)
    tight = build_request(
        earliest_departure=departure.isoformat(),
        latest_return=(departure + timedelta(days=10)).isoformat(),
    )
    assert sample_nights(tight) == 10


def test_discovery_pool_keeps_explore_for_europe_and_the_curated_list_elsewhere():
    explored = [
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

    pool = discovery_pool(explored)
    airports = {destination.airport for destination in pool}

    assert "ATH" in airports  # Europe: Explore's own finds
    assert "ZNZ" not in airports  # outside Europe: the curated list wins
    assert "CAI" in airports  # curated Cairo stays
    assert "BKK" in airports  # curated long-haul stays
    assert "LIS" not in airports  # curated Europe is replaced by Explore's list
    assert discovery_pool([]) == curated_destinations()


def test_destinations_are_ordered_by_interest_overlap_then_continent():
    request = build_request(interests=["food"])

    ordered = order_by_interests(curated_destinations(), request.interests)

    def overlap(destination) -> int:
        return len({"food"} & {interest.casefold() for interest in destination.interests})

    assert overlap(ordered[0]) > 0
    # Within a continent the ranking is by interest overlap, never by name alone.
    seen: dict[str, int] = {}
    for destination in ordered:
        key = continent_for_country(destination.country) or "Other"
        assert overlap(destination) <= seen.get(key, overlap(destination))
        seen[key] = overlap(destination)
    # The 11-lookup budget must not be filled by a single continent.
    first_run = ordered[:11]
    assert len({continent_for_country(d.country) for d in first_run}) >= 3


def test_discovery_builds_candidates_with_the_requested_dates():
    request = build_request()

    result = asyncio.run(discover_with_flights(request, FakeFlights(), max_calls=5))

    assert len(result.candidates) == 5
    assert result.provider_calls == 5
    assert result.preconfirmed_flights is True
    assert result.no_results_reason is None
    assert any("date-specific Google Flights lookup" in warning for warning in result.warnings)

    first = result.candidates[0]
    assert first.flight is not None
    assert first.flight.departure_date == request.earliest_departure
    assert first.flight.return_date == request.earliest_departure + timedelta(days=12)


def test_discovery_explains_when_no_fare_is_available():
    airports = {destination.airport for destination in curated_destinations()}
    flights = FakeFlights(empty_airports=airports)

    result = asyncio.run(discover_with_flights(build_request(), flights, max_calls=3))

    assert result.candidates == []
    assert result.provider_calls == 3
    assert result.no_results_reason is not None
    assert "no fares" in result.no_results_reason


def test_discovery_counts_provider_errors_as_empty_lookups():
    airports = {destination.airport for destination in curated_destinations()}
    flights = FakeFlights(failing_airports=airports)

    result = asyncio.run(discover_with_flights(build_request(), flights, max_calls=3))

    assert result.candidates == []
    assert result.provider_calls == 3
    assert any("3 of the curated lookups" in warning for warning in result.warnings)
