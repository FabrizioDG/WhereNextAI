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
    tavily_api_key: SecretStr | None = None
    geoapify_api_key: SecretStr | None = None

    database_url: str = "sqlite:///./data/wherenext.db"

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
