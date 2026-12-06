from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from threading import Lock

from app.config import PROJECT_ROOT


class SerpApiUsage:
    """File-backed monthly counter that keeps live SerpApi spending under the self-imposed cap."""

    def __init__(self, path: Path = PROJECT_ROOT / "data" / "usage" / "serpapi.json") -> None:
        self._path = path
        self._lock = Lock()

    def _month(self) -> str:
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
        return int(data.get(self._month(), 0)) if data.get("month") == self._month() else 0

    def remaining(self, monthly_cap: int) -> int:
        return max(0, monthly_cap - self.count())

    def record(self, calls: int) -> int:
        if calls <= 0:
            return self.count()
        with self._lock:
            data = self._read()
            month = self._month()
            current = int(data.get(month, 0)) if data.get("month") == month else 0
            current += calls
            data = {"month": month, month: current}
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(data), encoding="utf-8")
            return current
