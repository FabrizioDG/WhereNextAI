from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from app.places import canonical_country, continent_for_country

DataMode = Literal["fixture", "live"]
BudgetScope = Literal["flights", "flights_and_lodging", "full"]
Continent = Literal[
    "Africa",
    "Asia",
    "Europe",
    "North America",
    "South America",
    "Oceania",
    "Antarctica",
]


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
    include_hotels: bool = Field(
        default=False,
        description="Search accommodation estimates for the shortlist (costs 1 SerpApi "
        "search per destination). Independent of budget_scope.",
    )
    hotel_preferences: HotelPreferences = Field(default_factory=HotelPreferences)
    max_flight_hours: float = Field(gt=0, le=24)
    continent: Continent | None = None
    country: str | None = Field(default=None, max_length=80)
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

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        canonical = canonical_country(value)
        if canonical is None:
            raise ValueError("unknown destination country")
        return canonical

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
        if (
            self.continent
            and self.country
            and continent_for_country(self.country) != self.continent
        ):
            raise ValueError("country does not belong to the selected continent")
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


class MonthlyClimate(BaseModel):
    """One month of the historical climatology, used for the mini chart."""

    month: int = Field(ge=1, le=12)
    daily_high_c: float | None = None
    daily_low_c: float | None = None
    wet_day_fraction: float | None = Field(default=None, ge=0, le=1)
    sample_count: int = Field(default=0, ge=0)


class CostSource(BaseModel):
    """A web page the cost ranges were extracted from."""

    url: str
    title: str | None = None
    retrieved_at: datetime | None = None


class LodgingSample(BaseModel):
    """One property from the hotel search, kept so the nightly range stays traceable."""

    name: str
    property_type: str | None = None
    nightly: float | None = None
    total: float | None = None
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    rating: float | None = None
    source_url: str | None = None
    property_token: str | None = None
    google_hotels_url: str | None = None
    is_cheapest: bool = False
    is_typical: bool = False


class CostEstimate(BaseModel):
    """Per-person, round-trip estimate. Unknown mandatory costs stay `None`, never zero."""

    currency: str = Field(default="EUR", min_length=3, max_length=3)
    per_person: bool = True
    nights: int | None = None
    rooms: int | None = None
    occupancy: int | None = None
    flight: float | None = None
    lodging: float | None = None
    lodging_min: float | None = None
    lodging_max: float | None = None
    lodging_nightly: float | None = None
    lodging_nightly_min: float | None = None
    lodging_nightly_max: float | None = None
    lodging_source: Literal["serpapi_google_hotels", "research", "fixture"] | None = None
    lodging_fetched_at: datetime | None = None
    lodging_property: str | None = None
    lodging_property_type: str | None = None
    lodging_source_url: str | None = None
    lodging_quotes_count: int | None = None
    lodging_samples: list[LodgingSample] = Field(default_factory=list)
    daily_spending_min: float | None = None
    daily_spending_max: float | None = None
    daily_spending_basis: str | None = None
    daily_spending_detail: str | None = None
    daily_spending_fetched_at: datetime | None = None
    daily_spending_sources: list[CostSource] = Field(default_factory=list)
    research_confidence: Literal["low", "medium", "high"] | None = None
    total_min: float | None = None
    total_max: float | None = None
    completeness: Literal["complete", "partial", "unknown"] = "unknown"
    assumptions: list[str] = Field(default_factory=list)


class InterestFit(BaseModel):
    """How well the researched evidence supports one requested free-text interest."""

    interest: str
    score: float | None = Field(default=None, ge=0, le=100)
    rationale: str | None = None


class ReportHighlight(BaseModel):
    """One sourced activity, event or food lead from the destination research."""

    kind: Literal["activity", "event", "food"]
    title: str
    summary: str | None = None
    event_date: date | None = None
    source_url: str | None = None


class DestinationReport(BaseModel):
    """Per-destination web research, persisted so Tavily is never paid for twice."""

    stable_id: str
    travel_year: int
    month: int = Field(ge=1, le=12)
    version: int
    fetched_at: datetime
    # True when a mandatory range is missing: ranked provisionally and refreshed sooner.
    partial: bool = False
    daily_spending_min: float | None = None
    daily_spending_max: float | None = None
    daily_spending_basis: str | None = None
    daily_spending_detail: str | None = None
    lodging_nightly_min: float | None = None
    lodging_nightly_max: float | None = None
    confidence: Literal["low", "medium", "high"] | None = None
    interest_fit: list[InterestFit] = Field(default_factory=list)
    highlights: list[ReportHighlight] = Field(default_factory=list)
    sources: list[CostSource] = Field(default_factory=list)


class Candidate(BaseModel):
    destination: Destination
    flight: FlightOffer | None = None
    alternative_flight: FlightOffer | None = None
    climate: ClimateSummary | None = None
    monthly_climate: list[MonthlyClimate] | None = None
    cost: CostEstimate | None = None
    report: DestinationReport | None = None
    # True when research is missing or partial: ranked below complete candidates on a tie.
    provisional: bool = False
    interests_source: Literal["research", "curated"] | None = None
    shortlisted: bool = False
    budget_verdict: Literal["within", "over", "unknown"] | None = None
    score: float | None = None
    component_scores: dict[str, float] | None = None
    score_coverage: float | None = None
    warnings: list[str] = Field(default_factory=list)


class SearchMeta(BaseModel):
    provider_calls: int = Field(default=0, ge=0)
    provider_calls_by_provider: dict[str, int] = Field(default_factory=dict)
    tavily_calls: int = Field(default=0, ge=0)
    llm_calls: int = Field(default=0, ge=0)
    llm_tokens: int = Field(default=0, ge=0)
    serpapi_monthly_used: int | None = None
    budget_scope: BudgetScope = "flights_and_lodging"
    hotels_enabled: bool = True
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
    hotels_enabled: bool = True


class UsageBalance(BaseModel):
    """Account-wide provider balance. It includes all API use, not only this app."""

    provider: Literal["deepseek"] = "deepseek"
    currency: str
    total: float
    granted: float | None = None
    topped_up: float | None = None
    is_available: bool
    fetched_at: datetime
    note: str = (
        "Account-wide balance from DeepSeek; it includes the coding harness and any other use, "
        "not only this app."
    )


class UsageItem(BaseModel):
    provider: Literal["serpapi", "tavily", "open_meteo"]
    label: str
    used: int = Field(ge=0)
    limit: int = Field(ge=0)
    unit: str
    period: Literal["month", "day"]
    approximate: bool = False


class UsageResponse(BaseModel):
    generated_at: datetime
    items: list[UsageItem]
    balances: list[UsageBalance] = Field(default_factory=list)


# --- Accounts, sessions and admin management ---------------------------------


def normalize_email(value: str) -> str:
    """Lowercase and lightly validate an address without an extra email dependency."""
    email = value.strip().lower()
    local, _, domain = email.partition("@")
    if (
        not email
        or len(email) > 254
        or any(char.isspace() for char in email)
        or not local
        or not domain
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
    ):
        raise ValueError("invalid email address")
    return email


EmailAddress = Annotated[str, AfterValidator(normalize_email)]


class LoginRequest(BaseModel):
    email: EmailAddress
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str
    is_admin: bool
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class AdminUserOut(UserOut):
    search_count: int = 0


class UserCreate(BaseModel):
    email: EmailAddress
    display_name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=200)
    is_admin: bool = False

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("display_name must not be empty")
        return name


class UserUpdate(BaseModel):
    """Admin edit. Omitted fields are left untouched."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    password: str | None = Field(default=None, min_length=8, max_length=200)
    is_admin: bool | None = None
    is_active: bool | None = None

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        name = value.strip()
        if not name:
            raise ValueError("display_name must not be empty")
        return name

    @model_validator(mode="after")
    def something_to_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("no fields to update")
        return self


class ProfileUpdate(BaseModel):
    """Self-service profile edit: display name and/or password (needs the current one)."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    current_password: str | None = Field(default=None, max_length=200)
    new_password: str | None = Field(default=None, min_length=8, max_length=200)

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        name = value.strip()
        if not name:
            raise ValueError("display_name must not be empty")
        return name

    @model_validator(mode="after")
    def consistent_password_change(self) -> Self:
        if self.new_password is not None and self.current_password is None:
            raise ValueError("current_password is required to set a new password")
        if self.display_name is None and self.new_password is None:
            raise ValueError("no changes requested")
        return self


# --- Search history ----------------------------------------------------------


class HistorySummary(BaseModel):
    id: int
    created_at: datetime
    title: str
    origin_airports: list[str]
    earliest_departure: date
    latest_return: date
    duration_min: int
    duration_max: int
    travelers: int
    budget_per_person_eur: float
    budget_scope: BudgetScope
    mode: DataMode
    candidate_count: int
    shortlisted_count: int


class HistoryDetail(HistorySummary):
    request: SearchRequest
    response: SearchResponse


class HistoryPage(BaseModel):
    items: list[HistorySummary]
    total: int
    limit: int
    offset: int


SearchJobStatus = Literal["queued", "running", "done", "failed"]


class SearchJobStart(BaseModel):
    """Handed back immediately so the browser can stream the run instead of waiting on it."""

    id: str
    status: SearchJobStatus


class SearchJobState(BaseModel):
    id: str
    status: SearchJobStatus
    progress: dict[str, Any] | None = None
    error: str | None = None
    result: SearchResponse | None = None
