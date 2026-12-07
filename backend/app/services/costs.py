from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from app.models.schemas import Candidate, CostEstimate, SearchRequest
from app.providers.http import ProviderError
from app.services.cost_research import CostResearchResult

SHORTLIST_SIZE = 3


@dataclass
class ShortlistEnrichment:
    warnings: list[str] = field(default_factory=list)
    flights_calls: int = 0
    hotels_calls: int = 0
    tavily_calls: int = 0
    llm_calls: int = 0
    llm_tokens: int = 0


async def enrich_shortlist(
    candidates: list[Candidate],
    request: SearchRequest,
    flights,
    hotels,
    *,
    size: int = SHORTLIST_SIZE,
    confirm_flights: bool = True,
    include_hotels: bool = False,
    cost_researcher=None,
) -> ShortlistEnrichment:
    eligible = [
        candidate
        for candidate in candidates
        if candidate.flight is not None and candidate.flight.price is not None
    ]
    shortlist = eligible[:size]
    for candidate in shortlist:
        candidate.shortlisted = True

    lodging_enabled = hotels is not None
    fetch_lodging = include_hotels and lodging_enabled
    # Research is paid per destination, so only run it when the scope actually needs it.
    needs_research = cost_researcher is not None and (
        request.budget_scope == "full"
        or (request.budget_scope == "flights_and_lodging" and not fetch_lodging)
    )
    research_totals = {"tavily": 0, "llm": 0, "tokens": 0}

    async def enrich(candidate: Candidate) -> None:
        flight = candidate.flight
        assert flight is not None  # guaranteed by eligible filter
        nights = (flight.return_date - flight.departure_date).days
        research: CostResearchResult | None = None

        if confirm_flights:
            try:
                if hasattr(flights, "confirm_options"):
                    confirmed, alternative = await flights.confirm_options(
                        origins=request.origin_airports,
                        destination=candidate.destination,
                        departure_date=flight.departure_date,
                        return_date=flight.return_date,
                        travelers=request.travelers,
                    )
                else:
                    confirmed = await flights.confirm(
                        origins=request.origin_airports,
                        destination=candidate.destination,
                        departure_date=flight.departure_date,
                        return_date=flight.return_date,
                        travelers=request.travelers,
                    )
                    alternative = None
                if confirmed is not None:
                    candidate.flight = confirmed
                    candidate.alternative_flight = alternative
                else:
                    candidate.warnings.append(
                        "Flight confirmation returned no fare; the Explore sample is shown "
                        "instead."
                    )
            except ProviderError as exc:
                candidate.warnings.append(f"Flight confirmation failed: {exc}")

        if needs_research:
            try:
                research = await cost_researcher.estimate(
                    candidate.destination,
                    flight.departure_date.month,
                    flight.departure_date.year,
                )
            except ProviderError as exc:
                candidate.warnings.append(f"Cost research failed: {exc}")
            if research is not None and research.warning:
                candidate.warnings.append(research.warning)
            if research is not None:
                research_totals["tavily"] += research.tavily_calls
                research_totals["llm"] += research.llm_calls
                research_totals["tokens"] += research.llm_tokens
                if research.cached:
                    candidate.warnings.append("Cost research reused from the local database.")

        quote = None
        if fetch_lodging:
            try:
                quote = await hotels.estimate(
                    destination=candidate.destination,
                    check_in=flight.departure_date,
                    check_out=flight.return_date,
                    travelers=request.travelers,
                    nights=nights,
                    preferences=request.hotel_preferences,
                )
                if quote is None:
                    candidate.warnings.append(
                        "No accommodation estimate matches the hotel filters for these dates."
                    )
            except ProviderError as exc:
                candidate.warnings.append(f"Hotel estimate failed: {exc}")

        candidate.cost = _build_cost(
            candidate,
            request,
            quote,
            nights,
            include_hotels=include_hotels,
            research=research,
        )
        candidate.budget_verdict = _budget_verdict(candidate.cost, request)
        if candidate.budget_verdict == "over":
            candidate.shortlisted = False
            if request.budget_scope == "flights":
                reason = "the confirmed flight fare exceeds the budget"
            elif request.budget_scope == "full":
                reason = "the estimated full-trip minimum exceeds the budget"
            else:
                reason = "known flight + lodging costs exceed the budget"
            candidate.warnings.append(f"Removed from the shortlist: {reason}.")

    await asyncio.gather(*(enrich(candidate) for candidate in shortlist))

    kept = [candidate for candidate in shortlist if candidate.shortlisted]
    warnings: list[str] = []
    if shortlist:
        if confirm_flights:
            warnings.append(
                f"Shortlist: {len(kept)} of the top {len(shortlist)} by score fit the "
                "selected budget scope; flight fares were re-checked on the sample dates."
            )
        else:
            warnings.append(
                f"Shortlist: {len(kept)} of the top {len(shortlist)} by score fit the "
                "selected budget scope; flight fares come from the date-specific lookup."
            )
        if request.budget_scope == "full":
            if needs_research and any(
                candidate.cost and candidate.cost.daily_spending_min is not None
                for candidate in shortlist
            ):
                warnings.append(
                    "Full-trip estimates combine the confirmed flight, one lodging unit and "
                    "researched daily spending (meals, local transport, attractions). Only the "
                    "shortlisted destinations are researched; ranges are estimates, not quotes."
                )
            else:
                warnings.append(
                    "Full-trip cost research is unavailable or incomplete: totals stay "
                    "partial/unknown instead of being guessed."
                )
        elif request.budget_scope == "flights":
            if not include_hotels:
                warnings.append(
                    "Budget scope is flights only and hotel search was not requested: "
                    "lodging and daily spending are excluded."
                )
            else:
                warnings.append(
                    "Budget scope is flights only: lodging was estimated for information and "
                    "is excluded from the budget check."
                )
        elif not include_hotels:
            if needs_research:
                warnings.append(
                    "Budget scope is flight + lodging: lodging is a research estimate and daily "
                    "spending is excluded."
                )
            else:
                warnings.append(
                    "Hotel search was not requested (include_hotels=false): shortlisted costs "
                    "are flight-only, so totals stay unknown."
                )
        elif not lodging_enabled:
            warnings.append(
                "Hotel estimates are disabled on this server (HOTEL_ESTIMATES_ENABLED=false): "
                "no lodging search was made, so shortlisted costs are flight-only and totals "
                "stay unknown."
            )
        else:
            warnings.append(
                "Budget scope is flight + one lodging unit: daily spending, taxes and bags "
                "are not included."
            )
        if len(kept) < len(shortlist):
            warnings.append(
                f"{len(shortlist) - len(kept)} destination(s) were removed from the "
                "shortlist because known costs exceed the budget."
            )
    return ShortlistEnrichment(
        warnings=warnings,
        flights_calls=getattr(flights, "calls", 0),
        hotels_calls=getattr(hotels, "calls", 0),
        tavily_calls=research_totals["tavily"],
        llm_calls=research_totals["llm"],
        llm_tokens=research_totals["tokens"],
    )


def _build_cost(
    candidate: Candidate,
    request: SearchRequest,
    quote,
    nights: int,
    *,
    include_hotels: bool = False,
    research: CostResearchResult | None = None,
) -> CostEstimate:
    flight_pp = candidate.flight.price if candidate.flight else None
    flights_only = request.budget_scope == "flights"
    full_trip = request.budget_scope == "full"

    lodging_pp = round(quote.total / request.travelers, 2) if quote else None
    lodging_pp_min = lodging_pp
    lodging_pp_max = (
        round(quote.total_max / request.travelers, 2)
        if quote is not None and quote.total_max is not None
        else lodging_pp
    )
    lodging_nightly = quote.nightly if quote else None
    lodging_nightly_min = quote.nightly if quote else None
    lodging_nightly_max = (
        quote.nightly_max
        if quote is not None and quote.nightly_max is not None
        else lodging_nightly
    )
    lodging_source = "serpapi_google_hotels" if quote else None
    lodging_fetched_at = quote.fetched_at if quote else None
    lodging_property = quote.property_name if quote else None
    lodging_property_type = quote.property_type if quote else None
    lodging_source_url = quote.source_url if quote else None
    lodging_quotes_count = quote.quotes_count if quote else None

    if quote is None and research is not None and research.has_lodging:
        lodging_nightly_min = research.lodging_nightly_min_eur
        lodging_nightly_max = research.lodging_nightly_max_eur
        lodging_pp_min = round(research.lodging_nightly_min_eur / request.travelers, 2)
        lodging_pp_max = round(research.lodging_nightly_max_eur / request.travelers, 2)
        lodging_source = "fixture" if research.fixture else "research"
        lodging_fetched_at = research.fetched_at

    daily_min = research.daily_min_eur if full_trip and research else None
    daily_max = research.daily_max_eur if full_trip and research else None
    daily_basis = research.basis if full_trip and research else None
    daily_detail = research.detail if full_trip and research else None

    if quote is not None:
        lodging_note = (
            "Lodging was estimated for information and is excluded from the flight-only budget."
            if flights_only
            else "Lodging runs from the cheapest matching property to the median of the "
            "matching set, one unit divided by travellers; Google's nightly figure is the "
            "cheapest room/rate plan it found, and taxes, room capacity and rate conditions "
            "are not verified."
        )
    elif research is not None and research.has_lodging:
        lodging_note = (
            "Lodging is a research estimate for one unit, divided by travellers; it is not a "
            "booking quote."
        )
    elif include_hotels:
        lodging_note = (
            "Hotel search was requested but no estimate is available; lodging stays unknown."
        )
    else:
        lodging_note = "Hotel search was not requested; lodging stays unknown."

    total_min: float | None = None
    total_max: float | None = None
    completeness = "unknown"
    if flights_only:
        total_min = flight_pp
        completeness = "partial" if flight_pp is not None else "unknown"
        assumptions = [
            f"{nights} nights, per person, round trip.",
            lodging_note,
            "Daily spending, taxes and bags are excluded.",
        ]
    elif full_trip:
        if flight_pp is not None and lodging_pp_min is not None and daily_min is not None:
            total_min = round(flight_pp + lodging_pp_min + daily_min * nights, 2)
            total_max = round(
                flight_pp
                + (lodging_pp_max if lodging_pp_max is not None else lodging_pp_min)
                + (daily_max if daily_max is not None else daily_min) * nights,
                2,
            )
            completeness = "complete"
        elif flight_pp is not None and (lodging_pp_min is not None or daily_min is not None):
            completeness = "partial"
        assumptions = [
            f"{nights} nights, per person, round trip.",
            lodging_note,
            (
                f"Daily spending {daily_min:.0f}-{daily_max:.0f} EUR pp/day for "
                f"{daily_basis or 'meals, local transport and attractions'}."
                if daily_min is not None and daily_max is not None
                else "Daily spending is not estimated for this destination."
            ),
            "Research estimates, not quotes; taxes, bags and fees may be missing.",
        ]
    else:
        if flight_pp is not None and lodging_pp_min is not None:
            total_min = round(flight_pp + lodging_pp_min, 2)
            total_max = round(flight_pp + (lodging_pp_max or lodging_pp_min), 2)
            completeness = "partial"
        assumptions = [
            f"{nights} nights, per person, round trip.",
            lodging_note,
            "Daily spending is not estimated for this scope; totals are known costs only.",
        ]
    if candidate.flight and candidate.flight.provider != "serpapi_google_flights":
        assumptions.append("Flight fare is an Explore sample, not a confirmed quote.")

    return CostEstimate(
        currency="EUR",
        per_person=True,
        nights=nights,
        rooms=1 if (quote or (research is not None and research.has_lodging)) else None,
        occupancy=request.travelers
        if (quote or (research is not None and research.has_lodging))
        else None,
        flight=flight_pp,
        lodging=lodging_pp,
        lodging_min=lodging_pp_min,
        lodging_max=lodging_pp_max,
        lodging_nightly=lodging_nightly,
        lodging_nightly_min=lodging_nightly_min,
        lodging_nightly_max=lodging_nightly_max,
        lodging_source=lodging_source,
        lodging_fetched_at=lodging_fetched_at,
        lodging_property=lodging_property,
        lodging_property_type=lodging_property_type,
        lodging_source_url=lodging_source_url,
        lodging_quotes_count=lodging_quotes_count,
        lodging_samples=quote.samples if quote else [],
        daily_spending_min=daily_min,
        daily_spending_max=daily_max,
        daily_spending_basis=daily_basis,
        daily_spending_detail=daily_detail,
        daily_spending_fetched_at=research.fetched_at if full_trip and research else None,
        daily_spending_sources=research.sources if full_trip and research else [],
        research_confidence=research.confidence if research else None,
        total_min=total_min,
        total_max=total_max,
        completeness=completeness,
        assumptions=assumptions,
    )


def _budget_verdict(cost: CostEstimate, request: SearchRequest) -> str:
    if request.budget_scope == "flights":
        if cost.flight is None:
            return "unknown"
        return "within" if cost.flight <= request.budget_per_person_eur else "over"

    if cost.flight is not None and cost.flight > request.budget_per_person_eur:
        return "over"
    if cost.total_min is None:
        return "unknown"
    if cost.total_min > request.budget_per_person_eur:
        return "over"
    if cost.total_max is not None and cost.total_max <= request.budget_per_person_eur:
        return "within"
    # The range straddles the cap: honest "unknown", not a guess.
    return "unknown"


def budget_range(
    candidate: Candidate, request: SearchRequest
) -> tuple[float, float] | None:
    """Per-person best/worst total for the selected budget scope, or None if a cost is unknown.

    Ranking-only: same arithmetic as `_build_cost`/`_budget_verdict`, but it runs before the
    shortlist confirmation and reads the researched report. Unknown mandatory costs keep the
    component unknown instead of guessing.
    """
    flight = candidate.flight
    if flight is None or flight.price is None:
        return None
    if request.budget_scope == "flights":
        return flight.price, flight.price

    report = candidate.report
    if report is None:
        return None
    nights = (flight.return_date - flight.departure_date).days
    if nights <= 0:
        return None
    lodging_min = report.lodging_nightly_min
    lodging_max = report.lodging_nightly_max
    if lodging_min is None or lodging_max is None:
        return None

    travellers = max(1, request.travelers)
    # One lodging unit for the party, split per person, like the shortlist estimate.
    total_min = flight.price + lodging_min * nights / travellers
    total_max = flight.price + lodging_max * nights / travellers
    if request.budget_scope == "full":
        daily_min = report.daily_spending_min
        daily_max = report.daily_spending_max
        if daily_min is None or daily_max is None:
            return None
        total_min += daily_min * nights
        total_max += daily_max * nights
    return round(total_min, 2), round(total_max, 2)
