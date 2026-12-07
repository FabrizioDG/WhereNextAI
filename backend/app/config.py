from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = PROJECT_ROOT / "fixtures"


class Settings(BaseSettings):
    """Runtime configuration, read from process env and the project-root `.env`."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "WhereNext AI API"
    version: str = "0.1.0"
    data_mode: Literal["fixture", "live"] = "fixture"

    deepseek_api_key: SecretStr | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"

    serpapi_key: SecretStr | None = None
    serpapi_monthly_cap: int = 250
    # Operator kill-switch for hotel estimates. Hotels are only searched when this is true
    # AND the request asks for them (`SearchRequest.include_hotels`), which defaults to false
    # so a search never spends SerpApi quota on lodging unless the user chose it.
    hotel_estimates_enabled: bool = True
    tavily_api_key: SecretStr | None = None
    geoapify_api_key: SecretStr | None = None

    # Destination research (activities, events, interest fit and trip costs) for every
    # candidate that passes the hard filters: two Tavily searches plus one DeepSeek
    # extraction per destination, kept in SQLite and reused.
    cost_research_enabled: bool = True
    cost_research_ttl_days: int = 90  # also the TTL of a stored destination report

    # Self-imposed usage ceilings shown in the header strip. They are engineering budgets,
    # not provider-published limits (Tavily free tier is 1,000 credits/month).
    tavily_monthly_cap: int = 1000
    open_meteo_daily_request_cap: int = 10_000

    # Mutable runtime files: the SQLite database (when DATABASE_URL is unset) and the usage
    # counters. Point it at the mounted disk when deployed (for example /var/data on Render).
    data_dir: Path = PROJECT_ROOT / "data"
    # None means "sqlite:///<data_dir>/wherenext.db"; any SQLAlchemy URL wins when set.
    database_url: str | None = None

    # Authentication. Sessions are opaque random tokens stored hashed in SQLite and
    # carried in an HttpOnly, SameSite=Lax cookie.
    session_cookie_name: str = "wherenext_session"
    session_ttl_days: int = 7
    # Keep false for local HTTP. Set true when the app is served over HTTPS.
    session_cookie_secure: bool = False
    # First-run bootstrap. If no admin exists yet, this account is created on startup.
    # Change the password before sharing access to the app (or rotate it in the UI).
    admin_email: str = "admin@wherenext.local"
    admin_password: SecretStr = SecretStr("wherenext-admin")
    # History retention per user: old entries beyond this count are pruned.
    history_max_per_user: int = 100

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # Engineering limits per run, not provider quotas.
    # Cheapest first step: Explore discovery is billed per month/duration combination.
    max_explore_requests: int = 4
    # Then, only when too few sample itineraries fall inside the dates, one Google Flights
    # lookup per destination: 11 lookups + 3 hotel estimates stays inside this cap.
    max_discovery_requests: int = 14
    # Research breaker, not a product limit: 30 candidates × 2 searches = 60 per cold search.
    # The monthly Tavily cap (above) is the real budget.
    tavily_searches_per_run: int = 80
    # One extraction per researched destination; a cold run needs ~30.
    llm_calls_per_run: int = 40


@lru_cache
def get_settings() -> Settings:
    return Settings()
