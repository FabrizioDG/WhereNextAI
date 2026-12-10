from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db import get_cache
from app.models.schemas import Candidate, SearchMeta, SearchRequest, SearchResponse
from app.places import matches_destination_scope, scope_label
from app.providers.base import ProviderResult
from app.providers.deepseek import DeepSeekJSON
from app.providers.fixtures import (
    FixtureDiscoveryProvider,
    FixtureMonthlyClimateProvider,
)
from app.providers.fx import FrankfurterRates
from app.providers.openmeteo import OpenMeteoClimateProvider
from app.providers.serpapi import SerpApiExploreProvider
from app.providers.serpapi_flights import SerpApiFlightsProvider
from app.providers.serpapi_hotels import SerpApiHotelsProvider
from app.providers.tavily import TavilySearch
from app.services.climate import (
    ClimateEnrichment,
    MonthlyClimateEnrichment,
    enrich_climate,
    enrich_monthly_climate,
)
from app.services.cost_research import FixtureCostResearcher
from app.services.costs import SHORTLIST_SIZE, enrich_shortlist
from app.services.destination_reports import DestinationReportStore
from app.services.destination_research import (
    SEARCHES_PER_DESTINATION,
    LiveDestinationResearcher,
    ResearchTotals,
    research_candidates,
)
from app.services.flights_discovery import (
    discover_with_flights,
    discovery_pool,
    sample_nights,
)
from app.services.progress import ProgressCallback, tell
from app.services.scoring import score_candidates
from app.services.usage import SerpApiUsage, get_usage_service

logger = logging.getLogger(__name__)
MAX_CANDIDATES = 30
# Fewer in-window Explore samples than a full shortlist means the window is too narrow for
# Google's sample dates: price the same destinations for the requested dates instead.
MIN_IN_WINDOW = 3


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
        "outside_destination_scope": 0,
    }
    kept: list[Candidate] = []

    for candidate in candidates:
        if not matches_destination_scope(
            candidate.destination.country,
            continent=request.continent,
            country=request.country,
        ):
            filtered["outside_destination_scope"] += 1
            continue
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
    if filtered.get("outside_destination_scope"):
        reasons.append(
            f"{filtered['outside_destination_scope']} outside "
            f"{scope_label(request.continent, request.country)}"
        )
    detail = f" ({'; '.join(reasons)})" if reasons else ""
    return (
        f"{len(result.candidates)} priced itineraries were found, but none passed your hard "
        f"filters{detail}. Widen the date window, trip length or flight-time cap and search "
        "again."
    )


async def run_search(
    request: SearchRequest,
    settings: Settings,
    *,
    discovery=None,
    climate=None,
    flights=None,
    hotels=None,
    researcher=None,
    progress: ProgressCallback | None = None,
) -> SearchResponse:
    if settings.data_mode == "live":
        return await _live_search(
            request, settings, discovery, climate, flights, hotels, researcher, progress
        )

    tell(progress, "discovery", "Loading the fixture destinations")
    provider = FixtureDiscoveryProvider()
    result = await provider.search(request)
    candidates, filtered = _prepare(request, result.candidates)
    tell(
        progress,
        "discovery",
        f"{len(candidates)} fixture destinations passed the hard filters",
        count=len(candidates),
    )
    score_candidates(candidates, request)

    warnings = list(result.warnings)
    shortlist_calls = {"tavily": 0, "llm": 0, "tokens": 0}
    if candidates:
        tell(progress, "shortlist", "Building the fixture shortlist")
        outcome = await enrich_shortlist(
            candidates,
            request,
            None,
            None,
            size=SHORTLIST_SIZE,
            confirm_flights=False,
            include_hotels=False,
            cost_researcher=researcher or FixtureCostResearcher(),
        )
        warnings.extend(
            warning for warning in outcome.warnings if not warning.startswith("Shortlist:")
        )
        shortlisted_count = sum(1 for candidate in candidates if candidate.shortlisted)
        warnings.append(
            f"Fixture shortlist: {shortlisted_count} of the top 3 by score; fares and costs "
            "are synthetic."
        )
        shortlist_calls = {
            "tavily": outcome.tavily_calls,
            "llm": outcome.llm_calls,
            "tokens": outcome.llm_tokens,
        }
        monthly = await enrich_monthly_climate(candidates, FixtureMonthlyClimateProvider())
        warnings.extend(monthly.warnings)

    no_results_reason = None
    if not candidates:
        no_results_reason = (
            f"No fixture destination is within {request.max_flight_hours:g} flight hours. "
            "Raise the maximum flight time or use live mode."
        )
        warnings.append("No destinations match the hard constraints in the fixture dataset.")
    warnings.append(
        f"Fixture mode checks the flight portion of your €{request.budget_per_person_eur:g} "
        "budget; fixture cost ranges are synthetic and clearly not researched."
    )
    warnings.append(
        "Fixture scores use interests, logistics and synthetic climate; flight and cost "
        "figures are synthetic."
    )

    return SearchResponse(
        mode="fixture",
        generated_at=datetime.now(UTC),
        candidates=candidates,
        meta=SearchMeta(
            provider_calls=result.provider_calls,
            provider_calls_by_provider={"fixture": 0},
            tavily_calls=shortlist_calls["tavily"],
            llm_calls=shortlist_calls["llm"],
            llm_tokens=shortlist_calls["tokens"],
            candidate_limit=MAX_CANDIDATES,
            discovery_mode="fixture",
            budget_scope=request.budget_scope,
            hotels_enabled=settings.hotel_estimates_enabled,
            shortlist=[
                candidate.destination.stable_id
                for candidate in candidates
                if candidate.shortlisted
            ],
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
    researcher,
    progress: ProgressCallback | None = None,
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
            researcher,
            usage=None,
            monthly_remaining=None,
            progress=progress,
        )

    if settings.serpapi_key is None:
        raise LiveProvidersUnavailable(
            "SERPAPI_KEY is not configured. Add it to .env or use DATA_MODE=fixture."
        )

    usage = get_usage_service().serpapi
    monthly_remaining = usage.remaining(settings.serpapi_monthly_cap)
    if monthly_remaining <= 0:
        raise LiveProvidersUnavailable(
            f"Monthly SerpAPI self-imposed cap of {settings.serpapi_monthly_cap} searches reached."
        )

    api_key = settings.serpapi_key.get_secret_value()
    async with httpx.AsyncClient() as client:
        cache = get_cache()
        discovery_provider = SerpApiExploreProvider(
            api_key,
            client=client,
            max_calls=min(settings.max_explore_requests, monthly_remaining),
            cache=cache,
        )
        climate_provider = OpenMeteoClimateProvider(client=client, cache=cache)
        flights_provider = SerpApiFlightsProvider(api_key, client=client, cache=cache)
        hotels_provider = (
            SerpApiHotelsProvider(api_key, client=client, cache=cache)
            if settings.hotel_estimates_enabled
            else None
        )
        if researcher is None and settings.cost_research_enabled:
            researcher = _build_researcher(settings, client=client, cache=cache)
        return await _execute_live(
            request,
            settings,
            discovery_provider,
            climate_provider,
            flights_provider,
            hotels_provider,
            researcher,
            usage=usage,
            monthly_remaining=monthly_remaining,
            progress=progress,
        )


def _build_researcher(settings: Settings, *, client, cache):
    """Destination research is optional: without both keys the estimates stay honest."""
    if settings.tavily_api_key is None or settings.deepseek_api_key is None:
        return None
    usage = get_usage_service().tavily
    max_searches = max(
        0,
        min(settings.tavily_searches_per_run, usage.remaining(settings.tavily_monthly_cap)),
    )
    max_destinations = max_searches // SEARCHES_PER_DESTINATION
    return LiveDestinationResearcher(
        ttl_days=settings.cost_research_ttl_days,
        max_destinations=max_destinations,
        tavily=TavilySearch(
            settings.tavily_api_key.get_secret_value(),
            client=client,
            max_calls=max_searches,
        ),
        llm=DeepSeekJSON(
            settings.deepseek_api_key.get_secret_value(),
            base_url=settings.deepseek_base_url,
            model=settings.deepseek_model,
            client=client,
            max_calls=min(settings.llm_calls_per_run, max_destinations),
        ),
        fx=FrankfurterRates(client=client, cache=cache),
        store=DestinationReportStore(),
    )


async def _execute_live(
    request: SearchRequest,
    settings: Settings,
    discovery,
    climate,
    flights,
    hotels,
    researcher,
    *,
    usage: SerpApiUsage | None,
    monthly_remaining: int | None,
    progress: ProgressCallback | None = None,
) -> SearchResponse:
    # Hybrid discovery: Explore names the destinations cheaply; when too few of its sample
    # itineraries fall inside the requested dates, the same destinations (Europe, where Explore
    # is strong) plus the curated list (rest of the world) are re-priced on the exact dates.
    if not settings.hotel_estimates_enabled:
        hotels = None

    tell(progress, "discovery", "Asking Google for flexible-date destination ideas")
    result = await discovery.search(request)
    explore_calls = result.provider_calls
    prepared, _ = _prepare(request, result.candidates)
    in_window = len(prepared)
    curated_flights = False
    flights_discovery_calls = 0

    # Nothing usable at all always gets a second chance; a thin result only when Explore named
    # destinations to re-price, so a provider that answered with a few usable itineraries is
    # not overruled by ten lookups on the curated list.
    needs_flights = in_window == 0 or (in_window < MIN_IN_WINDOW and result.destinations)
    if flights is not None and needs_flights:
        budget = settings.max_discovery_requests - explore_calls - SHORTLIST_SIZE
        if monthly_remaining is not None:
            budget = min(budget, monthly_remaining - explore_calls)
        if budget > 0:
            flights_result = await discover_with_flights(
                request,
                flights,
                max_calls=budget,
                pool=discovery_pool(result.destinations),
            )
            curated_flights = True
            flights_discovery_calls = flights_result.provider_calls
            result = ProviderResult(
                candidates=flights_result.candidates,
                provider_calls=explore_calls + flights_discovery_calls,
                warnings=[*result.warnings, *flights_result.warnings],
                no_results_reason=flights_result.no_results_reason,
                destinations=result.destinations,
            )
            result.warnings.append(
                f"Only {in_window} sample itineraries fell inside your dates, so the fares "
                "below were priced with Google Flights on Explore's European finds plus the "
                "curated list for the rest of the world."
            )
            tell(
                progress,
                "discovery",
                "Too few sample dates fit: pricing destinations for your exact dates",
            )

    candidates, filtered = _prepare(request, result.candidates)
    no_results_reason = (
        _no_results_reason(request, result, filtered) if not candidates else None
    )
    tell(
        progress,
        "discovery",
        f"{len(candidates)} destinations passed the hard filters",
        count=len(candidates),
    )

    tell(progress, "climate", "Reading historical climate averages for each destination")
    climate_result = (
        await enrich_climate(candidates, request.earliest_departure, climate)
        if candidates
        else ClimateEnrichment()
    )
    # Research runs before scoring and covers every candidate the run budget allows, so the
    # budget and interest components are comparable instead of existing only for the shortlist.
    research_totals = ResearchTotals()
    if candidates and researcher is not None and hasattr(researcher, "research"):
        research_totals = await research_candidates(
            candidates, request, researcher, progress=progress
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
    if research_totals.skipped:
        warnings.append(
            f"Destination research covered {len(candidates) - research_totals.skipped} of "
            f"{len(candidates)} candidates; the rest are ranked without researched costs or "
            "interests."
        )
    calls_by_provider: dict[str, int] = {}
    if explore_calls:
        calls_by_provider[discovery.name] = explore_calls
    if flights_discovery_calls:
        calls_by_provider[flights.name] = flights_discovery_calls
    if climate_result.provider_calls:
        calls_by_provider[climate.name] = climate_result.provider_calls

    shortlist_flight_calls = 0
    hotels_calls = 0
    tavily_calls = research_totals.tavily_calls
    llm_calls = research_totals.llm_calls
    llm_tokens = research_totals.llm_tokens
    needs_cost_research = request.budget_scope == "full" or (
        request.budget_scope == "flights_and_lodging"
        and not (request.include_hotels and hotels is not None)
    )
    if needs_cost_research and researcher is None:
        warnings.append(
            "Destination research is unavailable (TAVILY_API_KEY/DEEPSEEK_API_KEY or "
            "COST_RESEARCH_ENABLED): full-trip and lodging estimates stay unknown."
        )
    if flights is not None and candidates:
        remaining_run = settings.max_discovery_requests - result.provider_calls
        if monthly_remaining is not None:
            remaining_run = min(remaining_run, monthly_remaining - result.provider_calls)
        # Discovery already priced the requested dates, so only the hotel search is left when
        # the user asked for lodging estimates.
        per_candidate = 0 if curated_flights else 1
        if hotels is not None and request.include_hotels:
            per_candidate += 1
        if per_candidate == 0:
            shortlist_size = min(SHORTLIST_SIZE, len(candidates))
        else:
            shortlist_size = min(
                SHORTLIST_SIZE, max(0, remaining_run) // per_candidate
            )
        if shortlist_size > 0:
            flights_before = getattr(flights, "calls", 0)
            hotels_before = getattr(hotels, "calls", 0)
            tell(
                progress,
                "shortlist",
                f"Confirming fares and hotel quotes for the top {shortlist_size}",
                count=shortlist_size,
            )
            outcome = await enrich_shortlist(
                candidates,
                request,
                flights,
                hotels,
                size=shortlist_size,
                confirm_flights=not curated_flights,
                include_hotels=request.include_hotels,
                cost_researcher=researcher if needs_cost_research else None,
            )
            shortlist_flight_calls = getattr(flights, "calls", 0) - flights_before
            hotels_calls = getattr(hotels, "calls", 0) - hotels_before
            tavily_calls += outcome.tavily_calls
            llm_calls += outcome.llm_calls
            llm_tokens += outcome.llm_tokens
            warnings.extend(outcome.warnings)
            calls_by_provider[flights.name] = (
                calls_by_provider.get(flights.name, 0) + shortlist_flight_calls
            )
            if hotels is not None and hotels_calls:
                calls_by_provider[hotels.name] = hotels_calls
            if shortlist_size < SHORTLIST_SIZE:
                warnings.append(
                    f"Shortlist limited to {shortlist_size} destinations "
                    "by the per-run call budget."
                )
        else:
            warnings.append("No provider-call budget left for shortlist confirmation.")

    tell(progress, "climate", "Adding the 12-month climate outlook")
    monthly = (
        await enrich_monthly_climate(candidates, climate)
        if candidates
        else MonthlyClimateEnrichment()
    )
    warnings.extend(monthly.warnings)
    tell(progress, "rendering", "Scoring destinations and assembling the results")

    if curated_flights:
        warnings.append(
            f"Fares were priced for one {sample_nights(request)}-night stay starting "
            f"{request.earliest_departure.isoformat()}; other dates in your window may price "
            "differently."
        )
    else:
        warnings.append(
            "Discovery fares are indicative sample itineraries, not confirmed quotes; "
            "shortlisted fares were re-checked but remain subject to availability."
        )
    if request.budget_scope == "flights":
        warnings.append(
            f"Budget of €{request.budget_per_person_eur:g} per person applies to the "
            "round-trip flight only; lodging and daily spending are excluded."
        )
    elif request.budget_scope == "full":
        warnings.append(
            f"Budget of €{request.budget_per_person_eur:g} per person applies to the estimated "
            "full trip: confirmed flight + one lodging unit + researched daily spending. "
            "Ranges are estimates, not quotes."
        )
    elif needs_cost_research and researcher is not None:
        warnings.append(
            f"Budget of €{request.budget_per_person_eur:g} per person applies to flight + "
            "research-estimated lodging; daily spending is excluded."
        )
    else:
        warnings.append(
            f"Budget of €{request.budget_per_person_eur:g} per person applies to flight + "
            "one lodging unit; daily spending is excluded."
        )
    warnings.append(
        "Climate scores blend a comfort heuristic with your climate preferences when provided; "
        "monthly values are historical averages, not forecasts."
    )

    serpapi_calls = result.provider_calls + shortlist_flight_calls + hotels_calls
    if tavily_calls:
        calls_by_provider["tavily_search"] = tavily_calls
    if llm_calls:
        calls_by_provider["deepseek_chat"] = llm_calls
    if monthly.provider_calls:
        calls_by_provider[climate.name] = (
            calls_by_provider.get(climate.name, 0) + monthly.provider_calls
        )
    serpapi_used = None
    if usage is not None:
        try:
            serpapi_used = usage.record(serpapi_calls)
        except (OSError, SQLAlchemyError):
            logger.warning("Could not persist SerpApi usage counter")
            serpapi_used = usage.count()
        try:
            get_usage_service().record_search(
                tavily_credits=tavily_calls,
                open_meteo_requests=climate_result.provider_calls + monthly.provider_calls,
            )
        except (OSError, SQLAlchemyError):
            logger.warning("Could not persist provider usage counters")

    shortlist_ids = [
        candidate.destination.stable_id for candidate in candidates if candidate.shortlisted
    ]

    return SearchResponse(
        mode="live",
        generated_at=datetime.now(UTC),
        candidates=candidates,
        meta=SearchMeta(
            provider_calls=(
                serpapi_calls
                + climate_result.provider_calls
                + monthly.provider_calls
                + tavily_calls
                + llm_calls
            ),
            provider_calls_by_provider=calls_by_provider,
            tavily_calls=tavily_calls,
            llm_calls=llm_calls,
            llm_tokens=llm_tokens,
            serpapi_monthly_used=serpapi_used,
            budget_scope=request.budget_scope,
            hotels_enabled=settings.hotel_estimates_enabled,
            shortlist=shortlist_ids,
            candidate_limit=MAX_CANDIDATES,
            discovery_mode="flights_curated" if curated_flights else "explore",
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
