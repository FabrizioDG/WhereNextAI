from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

DataMode = Literal["fixture", "live"]
BudgetScope = Literal["flights", "flights_and_lodging"]


class HotelPreferences(BaseModel):
    """Only the hotel filters exposed by Google Hotels through SerpApi."""

    min_rating: Literal[3.5, 4.0, 4.5] | None = None
    free_cancellation: bool = False
    include_vacation_rentals: bool = False


class WeightConfig(BaseModel):
    """Soft-ranking weights. They are normalized when scoring, so they need not sum to 1."""

    budget: float = Field(default=0.35, ge=0)
    climate: float = Field(default=0.25, ge=0)
    interests: float = Field(default=0.20, ge=0)
    logistics: float = Field(default=0.10, ge=0)
    context: float = Field(default=0.10, ge=0)

    @model_validator(mode="after")
    def at_least_one_positive(self) -> Self:
        if self.budget + self.climate + self.interests + self.logistics + self.context <= 0:
            raise ValueError("at least one ranking weight must be positive")
        return self


class SearchRequest(BaseModel):
    origin_airports: list[str] = Field(min_length=1, max_length=10)
    earliest_departure: date
    latest_return: date
    duration_min: int = Field(ge=1, le=60, description="Minimum nights")
    duration_max: int = Field(ge=1, le=60, description="Maximum nights")
    travelers: int = Field(default=1, ge=1, le=20)
    budget_per_person_eur: float = Field(gt=0)
    budget_scope: BudgetScope = "flights_and_lodging"
    hotel_preferences: HotelPreferences = Field(default_factory=HotelPreferences)
    max_flight_hours: float = Field(gt=0, le=24)
    interests: list[str] = Field(default_factory=list)
    climate_preferences: list[str] = Field(default_factory=list)
    nationality: str | None = Field(default=None, min_length=2, max_length=2)
    weight_config: WeightConfig = Field(default_factory=WeightConfig)
    free_text: str | None = Field(default=None, max_length=2000)

    @field_validator("origin_airports")
    @classmethod
    def normalize_airports(cls, value: list[str]) -> list[str]:
        airports = list(dict.fromkeys(code.strip().upper() for code in value if code.strip()))
        if not airports:
            raise ValueError("at least one origin airport is required")
        return airports

    @field_validator("interests", "climate_preferences")
    @classmethod
    def normalize_preferences(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(item.strip() for item in value if item.strip()))

    @field_validator("nationality")
    @classmethod
    def normalize_nationality(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip().upper()

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if self.earliest_departure > self.latest_return:
            raise ValueError("earliest_departure must be on or before latest_return")
        if self.duration_min > self.duration_max:
            raise ValueError("duration_min must be less than or equal to duration_max")
        window_days = (self.latest_return - self.earliest_departure).days
        if self.duration_min > window_days:
            raise ValueError(
                "duration_min does not fit between earliest_departure and latest_return"
            )
        if self.earliest_departure < date.today():
            raise ValueError("earliest_departure must not be in the past")
        return self


class Destination(BaseModel):
    stable_id: str
    name: str
    country: str
    airport: str = Field(min_length=3, max_length=3)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    timezone: str | None = None
    interests: list[str] = Field(default_factory=list)


class FlightOffer(BaseModel):
    origin: str | None = None
    destination: str
    departure_date: date
    return_date: date
    duration_minutes: int = Field(ge=0)
    stops: int = Field(ge=0)
    price: float | None = Field(default=None, ge=0)
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    price_basis: Literal["round_trip_per_person", "one_way_per_person", "unknown"] = (
        "round_trip_per_person"
    )
    party_size: int | None = Field(default=None, ge=1)
    provider: str | None = None
    fetched_at: datetime
    source_url: str | None = None
    limitations: list[str] = Field(default_factory=list)


class ClimateSummary(BaseModel):
    kind: Literal["historical", "forecast"]
    period: str
    sample_count: int = Field(ge=0)
    daily_high_c: float | None = None
    daily_low_c: float | None = None
    wet_day_fraction: float | None = Field(default=None, ge=0, le=1)
    wind_max_kmh: float | None = None
    source: str
    limitations: list[str] = Field(default_factory=list)


class CostEstimate(BaseModel):
    """Per-person, round-trip estimate. Unknown mandatory costs stay `None`, never zero."""

    currency: str = Field(default="EUR", min_length=3, max_length=3)
    per_person: bool = True
    nights: int | None = None
    rooms: int | None = None
    occupancy: int | None = None
    flight: float | None = None
    lodging: float | None = None
    lodging_nightly: float | None = None
    lodging_fetched_at: datetime | None = None
    daily_spending_min: float | None = None
    daily_spending_max: float | None = None
    total_min: float | None = None
    total_max: float | None = None
    completeness: Literal["complete", "partial", "unknown"] = "unknown"
    assumptions: list[str] = Field(default_factory=list)


class Candidate(BaseModel):
    destination: Destination
    flight: FlightOffer | None = None
    climate: ClimateSummary | None = None
    cost: CostEstimate | None = None
    shortlisted: bool = False
    budget_verdict: Literal["within", "over", "unknown"] | None = None
    score: float | None = None
    component_scores: dict[str, float] | None = None
    score_coverage: float | None = None
    warnings: list[str] = Field(default_factory=list)


class SearchMeta(BaseModel):
    provider_calls: int = Field(default=0, ge=0)
    provider_calls_by_provider: dict[str, int] = Field(default_factory=dict)
    serpapi_monthly_used: int | None = None
    budget_scope: BudgetScope = "flights_and_lodging"
    shortlist: list[str] = Field(default_factory=list)
    candidate_limit: int = 30
    discovery_mode: Literal["explore", "flights_curated", "fixture"] | None = None
    filtered: dict[str, int] = Field(default_factory=dict)
    no_results_reason: str | None = Field(
        default=None,
        description="Specific, user-facing explanation when no candidate could be returned.",
    )
    warnings: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    mode: DataMode
    generated_at: datetime
    candidates: list[Candidate]
    meta: SearchMeta


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    mode: DataMode
    version: str
