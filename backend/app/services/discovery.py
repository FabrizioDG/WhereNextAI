from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from app.config import Settings
from app.db import get_cache
from app.models.schemas import Candidate, SearchMeta, SearchRequest, SearchResponse
from app.providers.base import ProviderResult
from app.providers.fixtures import FixtureDiscoveryProvider
from app.providers.openmeteo import OpenMeteoClimateProvider
from app.providers.serpapi import SerpApiExploreProvider
from app.providers.serpapi_flights import SerpApiFlightsProvider
from app.providers.serpapi_hotels import SerpApiHotelsProvider
from app.services.climate import ClimateEnrichment, enrich_climate
from app.services.costs import SHORTLIST_SIZE, enrich_shortlist
from app.services.far_window import discover_with_flights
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
        "over_budget_flights": 0,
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
            # Total trip cost only grows, so a fare above the budget can be dropped safely.
            if (
                flight.price is not None
                and flight.price > request.budget_per_person_eur
            ):
                filtered["over_budget_flights"] += 1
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


def _run_cap(settings: Settings, far_window: bool) -> int:
    """Far-window runs need one Flights lookup per candidate, so they get a higher cap."""
    if far_window:
        return max(settings.max_travel_provider_requests, settings.max_far_window_requests)
    return settings.max_travel_provider_requests


def _no_results_reason(
    request: SearchRequest, result: ProviderResult, filtered: dict[str, int]
) -> str:
    """Explain a zero-candidate result in the user's terms instead of a generic message."""
    if not result.candidates:
        return result.no_results_reason or (
            "No destination was returned for this search. Try a different date window, "
            "trip length or origin airports."
        )

    reasons: list[str] = []
    if filtered.get("outside_date_window"):
        reasons.append(f"{filtered['outside_date_window']} outside the date window")
    if filtered.get("outside_duration"):
        reasons.append(
            f"{filtered['outside_duration']} outside "
            f"{request.duration_min}–{request.duration_max} nights"
        )
    if filtered.get("max_flight_duration"):
        reasons.append(
            f"{filtered['max_flight_duration']} over {request.max_flight_hours:g} flight hours"
        )
    if filtered.get("over_budget_flights"):
        reasons.append(
            f"{filtered['over_budget_flights']} over the "
            f"€{request.budget_per_person_eur:g} flight budget"
        )
    detail = f" ({'; '.join(reasons)})" if reasons else ""
    return (
        f"{len(result.candidates)} sample itineraries were found, but none passed your hard "
        f"filters{detail}. Google Explore chooses the sample dates inside each month, so widen "
        "the date window or the trip length and search again."
    )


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
    no_results_reason = None
    if not candidates:
        no_results_reason = (
            f"No fixture destination is within {request.max_flight_hours:g} flight hours. "
            "Raise the maximum flight time or use live mode."
        )
        warnings.append("No destinations match the hard constraints in the fixture dataset.")
    warnings.append(
        f"Fixture mode checks the flight portion of your €{request.budget_per_person_eur:g} "
        "budget; lodging and daily spending are not estimated."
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
            discovery_mode="fixture",
            budget_scope=request.budget_scope,
            filtered=filtered,
            no_results_reason=no_results_reason,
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
    far_window = False
    fallback_calls = 0
    if result.out_of_horizon and flights is not None:
        fallback_budget = max(0, _run_cap(settings, far_window=True) - SHORTLIST_SIZE)
        if monthly_remaining is not None:
            fallback_budget = min(
                fallback_budget, max(0, monthly_remaining - result.provider_calls)
            )
        if fallback_budget > 0:
            far_window = True
            fallback = await discover_with_flights(
                request, flights, max_calls=fallback_budget
            )
            fallback_calls = fallback.provider_calls
            result = ProviderResult(
                candidates=fallback.candidates,
                provider_calls=result.provider_calls + fallback.provider_calls,
                warnings=[*result.warnings, *fallback.warnings],
                no_results_reason=fallback.no_results_reason,
                preconfirmed_flights=True,
            )
        else:
            result.warnings.append(
                "No provider-call budget left for the far-window Google Flights lookups."
            )

    candidates, filtered = _prepare(request, result.candidates)
    no_results_reason = (
        _no_results_reason(request, result, filtered) if not candidates else None
    )

    climate_result = (
        await enrich_climate(candidates, request.earliest_departure, climate)
        if candidates
        else ClimateEnrichment()
    )
    score_candidates(candidates, request)
    for candidate in candidates:
        candidate.budget_verdict = "unknown"
    if request.budget_scope == "flights":
        for candidate in candidates:
            if candidate.flight and candidate.flight.price is not None:
                candidate.budget_verdict = (
                    "within"
                    if candidate.flight.price <= request.budget_per_person_eur
                    else "over"
                )

    warnings = [*result.warnings, *climate_result.warnings]
    calls_by_provider: dict[str, int] = {}
    if far_window:
        calls_by_provider[flights.name] = fallback_calls
    else:
        calls_by_provider[discovery.name] = result.provider_calls
    if climate_result.provider_calls:
        calls_by_provider[climate.name] = climate_result.provider_calls

    shortlist_flight_calls = 0
    hotels_calls = 0
    if flights is not None and hotels is not None and candidates:
        remaining_run = _run_cap(settings, far_window) - result.provider_calls
        if monthly_remaining is not None:
            remaining_run = min(remaining_run, monthly_remaining - result.provider_calls)
        if far_window:
            per_candidate = 0 if request.budget_scope == "flights" else 1
        else:
            per_candidate = 1 if request.budget_scope == "flights" else 2
        if per_candidate == 0:
            shortlist_size = min(SHORTLIST_SIZE, len(candidates))
        else:
            shortlist_size = min(
                SHORTLIST_SIZE, max(0, remaining_run) // per_candidate
            )
        if shortlist_size > 0:
            flights_before = getattr(flights, "calls", 0)
            hotels_before = getattr(hotels, "calls", 0)
            outcome = await enrich_shortlist(
                candidates,
                request,
                flights,
                hotels,
                size=shortlist_size,
                confirm_flights=not far_window,
            )
            shortlist_flight_calls = getattr(flights, "calls", 0) - flights_before
            hotels_calls = getattr(hotels, "calls", 0) - hotels_before
            warnings.extend(outcome.warnings)
            calls_by_provider[flights.name] = (
                calls_by_provider.get(flights.name, 0) + shortlist_flight_calls
            )
            calls_by_provider[hotels.name] = hotels_calls
            if shortlist_size < SHORTLIST_SIZE:
                warnings.append(
                    f"Shortlist limited to {shortlist_size} destinations "
                    "by the per-run call budget."
                )
        else:
            warnings.append("No provider-call budget left for shortlist confirmation.")

    if not candidates and not far_window:
        warnings.append(
            "Explore returns sample itineraries inside a month; exact dates are chosen by the "
            "provider, not by the app."
        )
    if far_window:
        warnings.append(
            "Far-window fares are Google Flights results for one sample stay length; other "
            "dates inside your window may price differently."
        )
    else:
        warnings.append(
            "Explore discovery fares are indicative sample itineraries, not confirmed quotes; "
            "shortlisted fares were re-checked but remain subject to availability."
        )
    if request.budget_scope == "flights":
        warnings.append(
            f"Budget of €{request.budget_per_person_eur:g} per person applies to the "
            "round-trip flight only; lodging and daily spending are excluded."
        )
    else:
        warnings.append(
            f"Budget of €{request.budget_per_person_eur:g} per person applies to flight + "
            "one lodging unit; daily spending is excluded."
        )
    warnings.append(
        "Climate scores use a comfort heuristic (ideal daily high 24 °C), "
        "not your explicit climate preferences."
    )
    if request.climate_preferences:
        warnings.append("Climate preferences are not interpreted yet; the heuristic ignores them.")

    serpapi_calls = result.provider_calls + shortlist_flight_calls + hotels_calls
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
            budget_scope=request.budget_scope,
            shortlist=shortlist_ids,
            candidate_limit=MAX_CANDIDATES,
            discovery_mode="flights_curated" if far_window else "explore",
            filtered=filtered,
            no_results_reason=no_results_reason,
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
