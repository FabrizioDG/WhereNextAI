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


@dataclass
class MonthlyClimateEnrichment:
    warnings: list[str] = field(default_factory=list)
    provider_calls: int = 0
    destinations: int = 0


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


async def enrich_monthly_climate(
    candidates: list[Candidate],
    provider,
    *,
    concurrency: int = 3,
) -> MonthlyClimateEnrichment:
    """Attach a 12-month climatology to shortlisted candidates for the mini chart."""
    shortlisted = [candidate for candidate in candidates if candidate.shortlisted]
    if not shortlisted or not hasattr(provider, "monthly_climatology"):
        return MonthlyClimateEnrichment()

    years = tuple(range(date.today().year - 3, date.today().year))
    semaphore = asyncio.Semaphore(concurrency)
    failed = 0
    before = getattr(provider, "calls", 0)

    async def fetch(candidate: Candidate) -> None:
        nonlocal failed
        async with semaphore:
            try:
                candidate.monthly_climate = await provider.monthly_climatology(
                    lat=candidate.destination.lat,
                    lon=candidate.destination.lon,
                    years=years,
                )
            except ProviderError:
                failed += 1

    await asyncio.gather(*(fetch(candidate) for candidate in shortlisted))

    warnings: list[str] = []
    if failed:
        warnings.append(
            f"Monthly climate unavailable for {failed} of {len(shortlisted)} shortlisted "
            "destinations."
        )
    return MonthlyClimateEnrichment(
        warnings=warnings,
        provider_calls=getattr(provider, "calls", 0) - before,
        destinations=len(shortlisted),
    )
