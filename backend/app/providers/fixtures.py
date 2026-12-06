from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from app.config import FIXTURES_DIR
from app.models.schemas import Candidate, Destination, FlightOffer, SearchRequest
from app.providers.base import ProviderResult

FIXTURE_NOTE = "Fixture mode: synthetic dataset, no live provider calls."


class FixtureFlight(BaseModel):
    duration_minutes: int
    stops: int
    price_eur: float
    baggage: str | None = None
    limitations: list[str] = []


class FixtureDestination(Destination):
    flight: FixtureFlight | None = None


class FixtureDataset(BaseModel):
    source: str
    generated_at: datetime
    currency: str
    price_basis: str
    destinations: list[FixtureDestination]


@lru_cache
def load_fixture_dataset(path: Path = FIXTURES_DIR / "destinations.json") -> FixtureDataset:
    return FixtureDataset.model_validate(json.loads(path.read_text(encoding="utf-8")))


@lru_cache
def airport_interests() -> dict[str, list[str]]:
    """Curated interest tags by airport, reused for live destinations when available."""
    return {row.airport: row.interests for row in load_fixture_dataset().destinations}


class FixtureDiscoveryProvider:
    """Deterministic discovery from the bundled synthetic dataset."""

    name = "fixture"

    def __init__(self, dataset: FixtureDataset | None = None) -> None:
        self._dataset = dataset or load_fixture_dataset()

    async def search(self, request: SearchRequest) -> ProviderResult:
        departure = request.earliest_departure
        return_date = departure + timedelta(days=request.duration_min)
        fetched_at = datetime.now(UTC)
        origin = request.origin_airports[0]

        candidates: list[Candidate] = []
        for row in self._dataset.destinations:
            flight = None
            warnings: list[str] = []
            if row.flight is not None:
                limitations = ["Fixture estimate, not a live quote."]
                if row.flight.baggage:
                    limitations.append(f"Fare includes {row.flight.baggage}.")
                flight = FlightOffer(
                    origin=origin,
                    destination=row.airport,
                    departure_date=departure,
                    return_date=return_date,
                    duration_minutes=row.flight.duration_minutes,
                    stops=row.flight.stops,
                    price=row.flight.price_eur,
                    currency=self._dataset.currency,
                    price_basis="round_trip_per_person",
                    provider="fixture",
                    fetched_at=fetched_at,
                    limitations=limitations + row.flight.limitations,
                )
            else:
                warnings.append(
                    "No flight offer in the fixture dataset; price and duration unknown."
                )

            candidates.append(
                Candidate(
                    destination=Destination.model_validate(row.model_dump(exclude={"flight"})),
                    flight=flight,
                    warnings=warnings,
                )
            )

        return ProviderResult(candidates=candidates, provider_calls=0, warnings=[FIXTURE_NOTE])
