from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date

from app.models.schemas import Candidate
from app.providers.http import ProviderError


@dataclass
class ClimateEnrichment:
    warnings: list[str] = field(default_factory=list)
    provider_calls: int = 0


async def enrich_climate(
    candidates: list[Candidate],
    departure: date,
    provider,
    *,
    concurrency: int = 8,
) -> ClimateEnrichment:
    """Attach historical climate summaries; a provider failure degrades one card, not the search."""
    years = tuple(range(date.today().year - 3, date.today().year))
    semaphore = asyncio.Semaphore(concurrency)
    failed = 0

    async def fetch(candidate: Candidate) -> None:
        nonlocal failed
        async with semaphore:
            try:
                candidate.climate = await provider.summary(
                    lat=candidate.destination.lat,
                    lon=candidate.destination.lon,
                    month=departure.month,
                    years=years,
                )
            except ProviderError:
                failed += 1

    await asyncio.gather(*(fetch(candidate) for candidate in candidates))

    warnings: list[str] = []
    if failed:
        warnings.append(
            f"Climate data unavailable for {failed} of {len(candidates)} destinations."
        )
    return ClimateEnrichment(
        warnings=warnings,
        provider_calls=getattr(provider, "calls", 0),
    )
