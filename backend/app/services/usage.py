from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from threading import Lock

from app.config import get_settings


class PeriodicUsage:
    """File-backed counter that resets on the period boundary (month or day)."""

    period: str

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    def _period_key(self) -> str:
        if self.period == "day":
            return date.today().isoformat()
        return date.today().strftime("%Y-%m")

    def _read(self) -> dict:
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def count(self) -> int:
        data = self._read()
        key = self._period_key()
        return int(data.get(key, 0)) if data.get(self.period) == key else 0

    def remaining(self, limit: int) -> int:
        return max(0, limit - self.count())

    def record(self, amount: int) -> int:
        if amount <= 0:
            return self.count()
        with self._lock:
            data = self._read()
            key = self._period_key()
            current = int(data.get(key, 0)) if data.get(self.period) == key else 0
            current += amount
            data = {self.period: key, key: current}
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(data), encoding="utf-8")
            return current


class MonthlyUsage(PeriodicUsage):
    period = "month"


class DailyUsage(PeriodicUsage):
    period = "day"


class SerpApiUsage(MonthlyUsage):
    """Monthly SerpApi search counter that keeps live spending under the self-imposed cap."""


class UsageService:
    """All local provider counters used by the header strip and quota checks."""

    def __init__(self, directory: Path | None = None) -> None:
        base = directory or get_settings().data_dir / "usage"
        self.directory = base
        self.serpapi = SerpApiUsage(base / "serpapi.json")
        self.tavily = MonthlyUsage(base / "tavily.json")
        self.openmeteo = DailyUsage(base / "openmeteo.json")

    def record_search(
        self,
        *,
        tavily_credits: int = 0,
        open_meteo_requests: int = 0,
    ) -> None:
        if tavily_credits > 0:
            self.tavily.record(tavily_credits)
        if open_meteo_requests > 0:
            self.openmeteo.record(open_meteo_requests)


@lru_cache
def get_usage_service() -> UsageService:
    return UsageService()
