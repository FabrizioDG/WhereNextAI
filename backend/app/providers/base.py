from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.models.schemas import Candidate, SearchRequest


@dataclass
class ProviderResult:
    candidates: list[Candidate]
    provider_calls: int = 0
    warnings: list[str] = field(default_factory=list)
    no_results_reason: str | None = None
    # Discovery could not cover the requested window at all (e.g. Explore's six-month limit).
    out_of_horizon: bool = False
    # Flight offers were looked up for the requested dates, so no confirmation call is needed.
    preconfirmed_flights: bool = False


class DiscoveryProvider(Protocol):
    """Discovery adapter. Fixture and live implementations share this shape."""

    async def search(self, request: SearchRequest) -> ProviderResult: ...
