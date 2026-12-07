from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.models.schemas import Candidate, Destination, SearchRequest


@dataclass
class ProviderResult:
    candidates: list[Candidate]
    provider_calls: int = 0
    warnings: list[str] = field(default_factory=list)
    no_results_reason: str | None = None
    # Every destination the provider named, even without a usable sample itinerary: the
    # hybrid search prices these with Google Flights when too few samples fall in the window.
    destinations: list[Destination] = field(default_factory=list)
    # Flight offers were looked up for the requested dates, so no confirmation call is needed.
    preconfirmed_flights: bool = False


class DiscoveryProvider(Protocol):
    """Discovery adapter. Fixture and live implementations share this shape."""

    async def search(self, request: SearchRequest) -> ProviderResult: ...
