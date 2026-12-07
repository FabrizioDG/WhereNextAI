from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from functools import lru_cache

from app.config import FIXTURES_DIR
from app.models.schemas import Candidate, Destination, FlightOffer, SearchRequest
from app.places import matches_destination_scope, scope_label
from app.providers.base import ProviderResult
from app.providers.fixtures import load_fixture_dataset
from app.providers.http import ProviderError

logger = logging.getLogger(__name__)

MAX_FALLBACK_DESTINATIONS = 10
FALLBACK_CONCURRENCY = 4


@lru_cache
def curated_destinations() -> list[Destination]:
    """Curated airport metadata used when Explore cannot cover the requested window/region."""
    destinations = [
        Destination.model_validate(row.model_dump(exclude={"flight"}))
        for row in load_fixture_dataset().destinations
    ]
    global_rows = json.loads(
        (FIXTURES_DIR / "global_destinations.json").read_text(encoding="utf-8")
    )
    destinations.extend(Destination.model_validate(row) for row in global_rows)

    deduped: dict[str, Destination] = {}
    for destination in destinations:
        deduped.setdefault(destination.airport, destination)
    return list(deduped.values())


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
    context: str = "far_window",
) -> ProviderResult:
    """Bounded discovery for windows/regions Explore cannot cover: one Flights lookup each."""
    if context == "targeted":
        warnings = [
            "The selected continent/country uses date-specific Google Flights lookups on a "
            "curated destination list; coverage is narrower than a full Explore search."
        ]
    else:
        warnings = [
            "These dates are beyond Google Explore's six-month window, so this run used a "
            "bounded Google Flights lookup on a curated destination list. Coverage is narrower "
            "than a full discovery search."
        ]

    pool = [
        destination
        for destination in curated_destinations()
        if matches_destination_scope(
            destination.country,
            continent=request.continent,
            country=request.country,
        )
    ]
    if not pool:
        label = scope_label(request.continent, request.country)
        return ProviderResult(
            candidates=[],
            provider_calls=0,
            warnings=warnings,
            no_results_reason=(
                f"No curated destination is available for {label}. Choose a nearby country, "
                "another continent, or 'Anywhere'."
            ),
        )

    departure = request.earliest_departure
    return_date = departure + timedelta(days=sample_nights(request))
    starts = getattr(flights, "calls", 0)
    ordered = order_by_interests(pool, request.interests)
    attempts = ordered[:max_calls]
    if len(attempts) < len(ordered):
        warnings.append(
            f"Lookup stopped at {len(attempts)} Google Flights calls; "
            "the curated list was not fully checked."
        )

    semaphore = asyncio.Semaphore(FALLBACK_CONCURRENCY)

    async def lookup(
        destination: Destination,
    ) -> tuple[Destination, FlightOffer | None, FlightOffer | None, bool]:
        async with semaphore:
            try:
                if hasattr(flights, "confirm_options"):
                    offer, alternative = await flights.confirm_options(
                        origins=request.origin_airports,
                        destination=destination,
                        departure_date=departure,
                        return_date=return_date,
                        travelers=request.travelers,
                    )
                else:
                    offer = await flights.confirm(
                        origins=request.origin_airports,
                        destination=destination,
                        departure_date=departure,
                        return_date=return_date,
                        travelers=request.travelers,
                    )
                    alternative = None
            except ProviderError as exc:
                logger.info("Curated lookup failed for %s: %s", destination.airport, exc)
                return destination, None, None, True
        return destination, offer, alternative, False

    candidates: list[Candidate] = []
    errors = 0
    for destination, offer, alternative, failed in await asyncio.gather(
        *(lookup(destination) for destination in attempts)
    ):
        if failed:
            errors += 1
            continue
        if offer is None:
            continue
        candidates.append(
            Candidate(destination=destination, flight=offer, alternative_flight=alternative)
        )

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
