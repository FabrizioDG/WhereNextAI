from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from app.config import FIXTURES_DIR
from app.models.schemas import CostSource, Destination


@dataclass
class CostResearchResult:
    """Cost view of a destination report, consumed by `services/costs.py`."""

    daily_min_eur: float | None = None
    daily_max_eur: float | None = None
    lodging_nightly_min_eur: float | None = None
    lodging_nightly_max_eur: float | None = None
    basis: str | None = None
    detail: str | None = None
    confidence: Literal["low", "medium", "high"] | None = None
    sources: list[CostSource] = field(default_factory=list)
    fetched_at: datetime | None = None
    cached: bool = False
    fixture: bool = False
    warning: str | None = None
    tavily_calls: int = 0
    llm_calls: int = 0
    llm_tokens: int = 0

    @property
    def has_daily(self) -> bool:
        return self.daily_min_eur is not None and self.daily_max_eur is not None

    @property
    def has_lodging(self) -> bool:
        return (
            self.lodging_nightly_min_eur is not None
            and self.lodging_nightly_max_eur is not None
        )


FIXTURE_DETAIL = (
    "Synthetic fixture narrative, not researched: the low end assumes street food, local buses "
    "and free sights; the high end assumes mid-range restaurants, paid museums and a taxi or two "
    "per day. Real sources are only used in live mode."
)


class FixtureCostResearcher:
    """Deterministic synthetic costs so the full scope works without keys."""

    def __init__(self) -> None:
        path = FIXTURES_DIR / "cost_research.json"
        self._data = json.loads(path.read_text(encoding="utf-8"))
        self._rows: dict[str, dict] = self._data.get("destinations", {})

    async def estimate(
        self,
        destination: Destination,
        month: int,
        travel_year: int | None = None,
    ) -> CostResearchResult:
        row = self._rows.get(destination.stable_id)
        if not row:
            return CostResearchResult(
                fixture=True,
                warning="No fixture cost data for this destination.",
            )
        return CostResearchResult(
            daily_min_eur=row.get("daily_min"),
            daily_max_eur=row.get("daily_max"),
            lodging_nightly_min_eur=row.get("lodging_min"),
            lodging_nightly_max_eur=row.get("lodging_max"),
            basis=row.get("basis"),
            detail=row.get("detail") or FIXTURE_DETAIL,
            confidence=None,
            fetched_at=datetime.now(UTC),
            fixture=True,
        )
