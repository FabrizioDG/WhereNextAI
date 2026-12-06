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
) -> ShortlistEnrichment:
    eligible = [
        candidate
        for candidate in candidates
        if candidate.flight is not None and candidate.flight.price is not None
    ]
    shortlist = eligible[:size]
    for candidate in shortlist:
        candidate.shortlisted = True

    async def enrich(candidate: Candidate) -> None:
        flight = candidate.flight
        assert flight is not None  # guaranteed by eligible filter
        nights = (flight.return_date - flight.departure_date).days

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
                    "Flight confirmation returned no fare; the Explore sample is shown instead."
                )
        except ProviderError as exc:
            candidate.warnings.append(f"Flight confirmation failed: {exc}")

        quote = None
        try:
            quote = await hotels.estimate(
                destination=candidate.destination,
                check_in=flight.departure_date,
                check_out=flight.return_date,
                travelers=request.travelers,
                nights=nights,
            )
            if quote is None:
                candidate.warnings.append("No accommodation estimate found for these dates.")
        except ProviderError as exc:
            candidate.warnings.append(f"Hotel estimate failed: {exc}")

        candidate.cost = _build_cost(candidate, request, quote, nights)
        candidate.budget_verdict = _budget_verdict(candidate.cost, request)
        if candidate.budget_verdict == "over":
            candidate.warnings.append(
                "Known costs already exceed the budget; daily spending is not included."
            )

    await asyncio.gather(*(enrich(candidate) for candidate in shortlist))

    warnings: list[str] = []
    if shortlist:
        warnings.append(
            f"Shortlist: top {len(shortlist)} by score. Flight fares were re-checked on the "
            "sample dates; accommodation is one unit for the requested occupancy."
        )
        warnings.append(
            "Totals cover known flight and lodging costs only; daily spending, taxes and "
            "bags are not included."
        )
    return ShortlistEnrichment(
        warnings=warnings,
        flights_calls=getattr(flights, "calls", 0),
        hotels_calls=getattr(hotels, "calls", 0),
    )


def _build_cost(candidate: Candidate, request: SearchRequest, quote, nights: int) -> CostEstimate:
    flight_pp = candidate.flight.price if candidate.flight else None
    lodging_pp = round(quote.total / request.travelers, 2) if quote else None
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
    known = (cost.flight or 0) + (cost.lodging or 0)
    if known and known > request.budget_per_person_eur:
        return "over"
    return "unknown"
