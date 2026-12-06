from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from app.models.schemas import Candidate, CostEstimate, SearchRequest
from app.providers.http import ProviderError

SHORTLIST_SIZE = 3


@dataclass
class ShortlistEnrichment:
    warnings: list[str] = field(default_factory=list)
    flights_calls: int = 0
    hotels_calls: int = 0


async def enrich_shortlist(
    candidates: list[Candidate],
    request: SearchRequest,
    flights,
    hotels,
    *,
    size: int = SHORTLIST_SIZE,
    confirm_flights: bool = True,
) -> ShortlistEnrichment:
    eligible = [
        candidate
        for candidate in candidates
        if candidate.flight is not None and candidate.flight.price is not None
    ]
    shortlist = eligible[:size]
    for candidate in shortlist:
        candidate.shortlisted = True

    fetch_lodging = request.budget_scope == "flights_and_lodging"

    async def enrich(candidate: Candidate) -> None:
        flight = candidate.flight
        assert flight is not None  # guaranteed by eligible filter
        nights = (flight.return_date - flight.departure_date).days

        if confirm_flights:
            try:
                confirmed = await flights.confirm(
                    origins=request.origin_airports,
                    destination=candidate.destination,
                    departure_date=flight.departure_date,
                    return_date=flight.return_date,
                    travelers=request.travelers,
                )
                if confirmed is not None:
                    candidate.flight = confirmed
                else:
                    candidate.warnings.append(
                        "Flight confirmation returned no fare; the Explore sample is shown "
                        "instead."
                    )
            except ProviderError as exc:
                candidate.warnings.append(f"Flight confirmation failed: {exc}")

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

        candidate.cost = _build_cost(candidate, request, quote, nights)
        candidate.budget_verdict = _budget_verdict(candidate.cost, request)
        if candidate.budget_verdict == "over":
            candidate.shortlisted = False
            if request.budget_scope == "flights":
                reason = "the confirmed flight fare exceeds the budget"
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
        if request.budget_scope == "flights":
            warnings.append(
                "Budget scope is flights only: lodging was not fetched and daily spending "
                "is excluded."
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
    )


def _build_cost(candidate: Candidate, request: SearchRequest, quote, nights: int) -> CostEstimate:
    flight_pp = candidate.flight.price if candidate.flight else None
    lodging_pp = round(quote.total / request.travelers, 2) if quote else None
    flights_only = request.budget_scope == "flights"
    if flights_only:
        known_total = flight_pp
        assumptions = [
            f"{nights} nights, per person, round trip.",
            "Budget scope is flights only; lodging was not fetched.",
            "Daily spending, taxes and bags are excluded.",
        ]
    else:
        known_total = (
            round(flight_pp + lodging_pp, 2)
            if flight_pp is not None and lodging_pp is not None
            else None
        )
        assumptions = [
            f"{nights} nights, per person, round trip.",
            "Lodging is one unit divided by travellers; room capacity is not verified.",
            "Daily spending is not estimated yet; totals are known costs only.",
        ]
    if candidate.flight and candidate.flight.provider != "serpapi_google_flights":
        assumptions.append("Flight fare is an Explore sample, not a confirmed quote.")

    return CostEstimate(
        currency="EUR",
        per_person=True,
        nights=nights,
        rooms=1 if quote else None,
        occupancy=request.travelers if quote else None,
        flight=flight_pp,
        lodging=lodging_pp,
        lodging_nightly=quote.nightly if quote else None,
        lodging_fetched_at=quote.fetched_at if quote else None,
        total_min=known_total,
        total_max=None,
        completeness="partial" if known_total is not None else "unknown",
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
    return "within" if cost.total_min <= request.budget_per_person_eur else "over"
