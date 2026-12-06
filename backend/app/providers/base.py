from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.models.schemas import Candidate, SearchRequest


@dataclass
class ProviderResult:
    candidates: list[Candidate]
    provider_calls: int = 0
    warnings: list[str] = field(default_factory=list)


class DiscoveryProvider(Protocol):
    """Discovery adapter. Fixture and live implementations share this shape."""

    async def search(self, request: SearchRequest) -> ProviderResult: ...
