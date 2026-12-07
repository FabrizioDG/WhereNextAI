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

    # Cost-of-living research for the "full" budget scope: one Tavily search plus one
    # DeepSeek extraction per shortlisted destination, kept in SQLite and reused.
    cost_research_enabled: bool = True
    cost_research_ttl_days: int = 90
    max_cost_research_destinations: int = 3
    # Alternative queries tried per destination when the previous attempt yielded no usable
    # daily/lodging range. Each extra attempt costs one Tavily search and one extraction.
    cost_research_max_searches: int = 2

    # Self-imposed usage ceilings shown in the header strip. They are engineering budgets,
    # not provider-published limits (Tavily free tier is 1,000 credits/month).
    tavily_monthly_cap: int = 1000
    open_meteo_daily_request_cap: int = 10_000

    database_url: str = "sqlite:///./data/wherenext.db"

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
    max_travel_provider_requests: int = 10
    # Far-window searches have no Explore discovery; each candidate costs a Flights lookup,
    # so the run budget is higher. 10 lookups + 3 hotel estimates stays inside this cap.
    max_far_window_requests: int = 14
    max_tavily_calls: int = 12
    max_deep_research_destinations: int = 3
    max_llm_calls_per_research: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
