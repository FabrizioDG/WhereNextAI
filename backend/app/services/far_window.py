from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from app.models.schemas import Candidate, Destination, FlightOffer, SearchRequest
from app.providers.base import ProviderResult
from app.providers.fixtures import load_fixture_dataset
from app.providers.http import ProviderError

logger = logging.getLogger(__name__)

MAX_FALLBACK_DESTINATIONS = 10
FALLBACK_CONCURRENCY = 4


def curated_destinations() -> list[Destination]:
    """Curated airport metadata used when Explore cannot cover the requested window."""
    return [
        Destination.model_validate(row.model_dump(exclude={"flight"}))
        for row in load_fixture_dataset().destinations
    ]


def sample_nights(request: SearchRequest) -> int:
    """One representative stay length, kept inside both the duration and date range."""
    window_days = (request.latest_return - request.earliest_departure).days
    target = (request.duration_min + request.duration_max) // 2
    return max(request.duration_min, min(request.duration_max, target, window_days))


def order_by_interests(
    destinations: list[Destination], interests: list[str]
) -> list[Destination]:
    wanted = {interest.casefold() for interest in interests}

    def overlap(destination: Destination) -> int:
        return len(wanted & {interest.casefold() for interest in destination.interests})

    return sorted(destinations, key=lambda destination: (-overlap(destination), destination.name))


async def discover_with_flights(
    request: SearchRequest,
    flights,
    *,
    max_calls: int = MAX_FALLBACK_DESTINATIONS,
) -> ProviderResult:
    """Bounded discovery for windows beyond Explore: one Google Flights lookup per destination.

    The provider picks the sample dates, so this path uses the requested departure and one
    representative stay length instead of filtering provider-chosen itineraries.
    """
    warnings = [
        "These dates are beyond Google Explore's six-month window, so this run used a "
        "bounded Google Flights lookup on a curated destination list. Coverage is narrower "
        "than a full discovery search."
    ]
    departure = request.earliest_departure
    return_date = departure + timedelta(days=sample_nights(request))
    starts = getattr(flights, "calls", 0)
    ordered = order_by_interests(curated_destinations(), request.interests)
    attempts = ordered[:max_calls]
    if len(attempts) < len(ordered):
        warnings.append(
            f"Far-window lookup stopped at {len(attempts)} Google Flights calls; "
            "the curated list was not fully checked."
        )

    semaphore = asyncio.Semaphore(FALLBACK_CONCURRENCY)

    async def lookup(destination: Destination) -> tuple[Destination, FlightOffer | None, bool]:
        async with semaphore:
            try:
                offer = await flights.confirm(
                    origins=request.origin_airports,
                    destination=destination,
                    departure_date=departure,
                    return_date=return_date,
                    travelers=request.travelers,
                )
            except ProviderError as exc:
                logger.info("Far-window lookup failed for %s: %s", destination.airport, exc)
                return destination, None, True
        return destination, offer, False

    candidates: list[Candidate] = []
    errors = 0
    for destination, offer, failed in await asyncio.gather(
        *(lookup(destination) for destination in attempts)
    ):
        if failed:
            errors += 1
            continue
        if offer is None:
            continue
        candidates.append(Candidate(destination=destination, flight=offer))

    calls = getattr(flights, "calls", 0) - starts
    if errors:
        warnings.append(f"Google Flights returned no fares for {errors} of the curated lookups.")

    if candidates:
        reason = None
    else:
        reason = (
            f"Google Flights returned no fares for {departure} – {return_date} on the curated "
            "list. The airline schedule may not be open for these dates yet; try a nearer "
            "window."
        )

    return ProviderResult(
        candidates=candidates,
        provider_calls=calls,
        warnings=warnings,
        no_results_reason=reason,
        preconfirmed_flights=True,
    )
