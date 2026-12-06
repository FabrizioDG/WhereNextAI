from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from app.config import Settings
from app.db import get_cache
from app.models.schemas import Candidate, SearchMeta, SearchRequest, SearchResponse
from app.providers.fixtures import FixtureDiscoveryProvider
from app.providers.openmeteo import OpenMeteoClimateProvider
from app.providers.serpapi import SerpApiExploreProvider
from app.providers.serpapi_flights import SerpApiFlightsProvider
from app.providers.serpapi_hotels import SerpApiHotelsProvider
from app.services.climate import ClimateEnrichment, enrich_climate
from app.services.costs import SHORTLIST_SIZE, enrich_shortlist
from app.services.scoring import score_candidates
from app.services.usage import SerpApiUsage

logger = logging.getLogger(__name__)
MAX_CANDIDATES = 30


class LiveProvidersUnavailable(RuntimeError):
    """Raised when live mode cannot run (missing key or exhausted self-imposed quota)."""


def apply_hard_filters(
    candidates: list[Candidate], request: SearchRequest
) -> tuple[list[Candidate], dict[str, int]]:
    """Drop candidates that violate hard constraints. Unknown flight data is kept and flagged."""
    max_minutes = request.max_flight_hours * 60
    filtered = {
        "max_flight_duration": 0,
        "outside_date_window": 0,
        "outside_duration": 0,
    }
    kept: list[Candidate] = []

    for candidate in candidates:
        flight = candidate.flight
        if flight is not None:
            if flight.departure_date < request.earliest_departure:
                filtered["outside_date_window"] += 1
                continue
            if flight.return_date > request.latest_return:
                filtered["outside_date_window"] += 1
                continue
            nights = (flight.return_date - flight.departure_date).days
            if nights < request.duration_min or nights > request.duration_max:
                filtered["outside_duration"] += 1
                continue
            if flight.duration_minutes > max_minutes:
                filtered["max_flight_duration"] += 1
                continue
        kept.append(candidate)

    return kept, filtered


def cap_candidates(candidates: list[Candidate]) -> tuple[list[Candidate], int]:
    if len(candidates) <= MAX_CANDIDATES:
        return candidates, 0
    ordered = sorted(
        candidates,
        key=lambda candidate: (
            candidate.flight.price
            if candidate.flight and candidate.flight.price is not None
            else float("inf"),
            candidate.destination.name,
        ),
    )
    return ordered[:MAX_CANDIDATES], len(candidates) - MAX_CANDIDATES


async def run_search(
    request: SearchRequest,
    settings: Settings,
    *,
    discovery=None,
    climate=None,
    flights=None,
    hotels=None,
) -> SearchResponse:
    if settings.data_mode == "live":
        return await _live_search(request, settings, discovery, climate, flights, hotels)

    provider = FixtureDiscoveryProvider()
    result = await provider.search(request)
    candidates, filtered = _prepare(request, result.candidates)
    score_candidates(candidates, request)

    warnings = list(result.warnings)
    if not candidates:
        warnings.append("No destinations match the hard constraints in the fixture dataset.")
    warnings.append(
        "Budget is not enforced until lodging estimates exist (P2); "
        "candidates are shown regardless of the budget cap."
    )
    warnings.append(
        "Fixture scores cover interests and logistics only; climate and costs are absent."
    )

    return SearchResponse(
        mode="fixture",
        generated_at=datetime.now(UTC),
        candidates=candidates,
        meta=SearchMeta(
            provider_calls=result.provider_calls,
            provider_calls_by_provider={"fixture": 0},
            candidate_limit=MAX_CANDIDATES,
            filtered=filtered,
            warnings=warnings,
        ),
    )


async def _live_search(
    request: SearchRequest,
    settings: Settings,
    discovery,
    climate,
    flights,
    hotels,
) -> SearchResponse:
    injected = discovery is not None and climate is not None
    usage: SerpApiUsage | None = None
    monthly_remaining: int | None = None

    if injected:
        return await _execute_live(
            request,
            settings,
            discovery,
            climate,
            flights,
            hotels,
            usage=None,
            monthly_remaining=None,
        )

    if settings.serpapi_key is None:
        raise LiveProvidersUnavailable(
            "SERPAPI_KEY is not configured. Add it to .env or use DATA_MODE=fixture."
        )

    usage = SerpApiUsage()
    monthly_remaining = usage.remaining(settings.serpapi_monthly_cap)
    max_calls = min(settings.max_travel_provider_requests, monthly_remaining)
    if max_calls <= 0:
        raise LiveProvidersUnavailable(
            f"Monthly SerpAPI self-imposed cap of {settings.serpapi_monthly_cap} searches reached."
        )

    api_key = settings.serpapi_key.get_secret_value()
    async with httpx.AsyncClient() as client:
        cache = get_cache()
        discovery_provider = SerpApiExploreProvider(
            api_key,
            client=client,
            max_calls=max_calls,
            cache=cache,
        )
        climate_provider = OpenMeteoClimateProvider(client=client, cache=cache)
        flights_provider = SerpApiFlightsProvider(api_key, client=client, cache=cache)
        hotels_provider = SerpApiHotelsProvider(api_key, client=client, cache=cache)
        return await _execute_live(
            request,
            settings,
            discovery_provider,
            climate_provider,
            flights_provider,
            hotels_provider,
            usage=usage,
            monthly_remaining=monthly_remaining,
        )


async def _execute_live(
    request: SearchRequest,
    settings: Settings,
    discovery,
    climate,
    flights,
    hotels,
    *,
    usage: SerpApiUsage | None,
    monthly_remaining: int | None,
) -> SearchResponse:
    result = await discovery.search(request)
    candidates, filtered = _prepare(request, result.candidates)

    climate_result = (
        await enrich_climate(candidates, request.earliest_departure, climate)
        if candidates
        else ClimateEnrichment()
    )
    score_candidates(candidates, request)

    warnings = [*result.warnings, *climate_result.warnings]
    calls_by_provider = {discovery.name: result.provider_calls}
    if climate_result.provider_calls:
        calls_by_provider[climate.name] = climate_result.provider_calls

    if flights is not None and hotels is not None and candidates:
        remaining_run = settings.max_travel_provider_requests - result.provider_calls
        if monthly_remaining is not None:
            remaining_run = min(remaining_run, monthly_remaining - result.provider_calls)
        shortlist_size = min(SHORTLIST_SIZE, max(0, remaining_run) // 2)
        if shortlist_size > 0:
            outcome = await enrich_shortlist(
                candidates,
                request,
                flights,
                hotels,
                size=shortlist_size,
            )
            warnings.extend(outcome.warnings)
            calls_by_provider[flights.name] = outcome.flights_calls
            calls_by_provider[hotels.name] = outcome.hotels_calls
            if shortlist_size < SHORTLIST_SIZE:
                warnings.append(
                    f"Shortlist limited to {shortlist_size} destinations "
                    "by the per-run call budget."
                )
        else:
            warnings.append("No provider-call budget left for shortlist confirmation.")

    if not candidates:
        warnings.append(
            "No itineraries passed the hard filters. Explore returns sample itineraries inside a "
            "month; try a wider date window or a different trip length."
        )
    warnings.append(
        "Explore discovery fares are indicative sample itineraries, not confirmed quotes; "
        "shortlisted fares were re-checked but remain subject to availability."
    )
    warnings.append(
        "Budget checks compare known flight and lodging costs only; daily spending is excluded."
    )
    warnings.append(
        "Climate scores use a comfort heuristic (ideal daily high 24 °C), "
        "not your explicit climate preferences."
    )
    if request.climate_preferences:
        warnings.append("Climate preferences are not interpreted yet; the heuristic ignores them.")

    serpapi_calls = (
        result.provider_calls + getattr(flights, "calls", 0) + getattr(hotels, "calls", 0)
    )
    serpapi_used = None
    if usage is not None:
        try:
            serpapi_used = usage.record(serpapi_calls)
        except OSError:
            logger.warning("Could not persist SerpApi usage counter")
            serpapi_used = usage.count()

    shortlist_ids = [
        candidate.destination.stable_id for candidate in candidates if candidate.shortlisted
    ]

    return SearchResponse(
        mode="live",
        generated_at=datetime.now(UTC),
        candidates=candidates,
        meta=SearchMeta(
            provider_calls=serpapi_calls + climate_result.provider_calls,
            provider_calls_by_provider=calls_by_provider,
            serpapi_monthly_used=serpapi_used,
            shortlist=shortlist_ids,
            candidate_limit=MAX_CANDIDATES,
            filtered=filtered,
            warnings=warnings,
        ),
    )


def _prepare(
    request: SearchRequest, candidates: list[Candidate]
) -> tuple[list[Candidate], dict[str, int]]:
    filtered_candidates, filtered_counts = apply_hard_filters(candidates, request)
    capped, over_limit = cap_candidates(filtered_candidates)
    if over_limit:
        filtered_counts["over_candidate_limit"] = over_limit
    return capped, filtered_counts
