from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

from app.models.schemas import FlightOffer, SearchRequest
from app.providers.http import ProviderError
from app.services.far_window import (
    curated_destinations,
    discover_with_flights,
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


def test_destinations_are_ordered_by_interest_overlap():
    request = build_request(interests=["food"])

    ordered = order_by_interests(curated_destinations(), request.interests)

    assert "food" in ordered[0].interests
    overlap = [
        destination
        for destination in ordered
        if {"food"} & {interest.casefold() for interest in destination.interests}
    ]
    zero_overlap = [
        destination
        for destination in ordered
        if not {"food"} & {interest.casefold() for interest in destination.interests}
    ]
    assert overlap and zero_overlap
    assert ordered[: len(overlap)] == overlap
    assert ordered[-len(zero_overlap) :] == zero_overlap


def test_fallback_builds_candidates_with_the_requested_dates():
    request = build_request()

    result = asyncio.run(discover_with_flights(request, FakeFlights(), max_calls=5))

    assert len(result.candidates) == 5
    assert result.provider_calls == 5
    assert result.preconfirmed_flights is True
    assert result.no_results_reason is None
    assert any("curated" in warning for warning in result.warnings)

    first = result.candidates[0]
    assert first.flight is not None
    assert first.flight.departure_date == request.earliest_departure
    assert first.flight.return_date == request.earliest_departure + timedelta(days=12)


def test_fallback_explains_when_no_fare_is_available():
    airports = {destination.airport for destination in curated_destinations()}
    flights = FakeFlights(empty_airports=airports)

    result = asyncio.run(discover_with_flights(build_request(), flights, max_calls=3))

    assert result.candidates == []
    assert result.provider_calls == 3
    assert result.no_results_reason is not None
    assert "no fares" in result.no_results_reason


def test_fallback_counts_provider_errors_as_empty_lookups():
    airports = {destination.airport for destination in curated_destinations()}
    flights = FakeFlights(failing_airports=airports)

    result = asyncio.run(discover_with_flights(build_request(), flights, max_calls=3))

    assert result.candidates == []
    assert result.provider_calls == 3
    assert any("3 of the curated lookups" in warning for warning in result.warnings)
