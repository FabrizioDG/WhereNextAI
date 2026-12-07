from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from app.config import FIXTURES_DIR
from app.models.schemas import (
    Candidate,
    ClimateSummary,
    Destination,
    FlightOffer,
    MonthlyClimate,
    SearchRequest,
)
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
                    climate=_fixture_climate(row.lat, departure.month),
                    warnings=warnings,
                )
            )

        return ProviderResult(candidates=candidates, provider_calls=0, warnings=[FIXTURE_NOTE])


def _fixture_climate(lat: float, month: int) -> ClimateSummary:
    sample = synthetic_monthly_climate(lat)[month - 1]
    return ClimateSummary(
        kind="historical",
        period=f"Synthetic climatology, month {month}",
        sample_count=sample.sample_count,
        daily_high_c=sample.daily_high_c,
        daily_low_c=sample.daily_low_c,
        wet_day_fraction=sample.wet_day_fraction,
        source="Fixture synthetic climatology",
        limitations=["Synthetic fixture data, not observed weather."],
    )


class FixtureMonthlyClimateProvider:
    """Synthetic 12-month climatology so the chart also works without keys."""

    name = "fixture_climate"

    def __init__(self) -> None:
        self.calls = 0

    async def monthly_climatology(
        self, *, lat: float, lon: float, years: tuple[int, ...]
    ) -> list[MonthlyClimate]:
        self.calls += 1
        return synthetic_monthly_climate(lat)


def synthetic_monthly_climate(lat: float) -> list[MonthlyClimate]:
    base = 29 - abs(lat) * 0.28
    amplitude = 6 + abs(lat) * 0.12
    series: list[MonthlyClimate] = []
    for month in range(1, 13):
        high = base + amplitude * math.cos(2 * math.pi * (month - 7) / 12)
        wet = max(0.05, min(0.75, 0.15 + 0.25 * math.cos(2 * math.pi * (month - 1) / 12)))
        series.append(
            MonthlyClimate(
                month=month,
                daily_high_c=round(high, 1),
                daily_low_c=round(high - 8, 1),
                wet_day_fraction=round(wet, 2),
                sample_count=90,
            )
        )
    return series
