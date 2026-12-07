from __future__ import annotations

from app.models.schemas import (
    Candidate,
    ClimateSummary,
    FlightOffer,
    InterestFit,
    SearchRequest,
)
from app.services.costs import budget_range


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def climate_score(
    summary: ClimateSummary | None, preferences: list[str] | None = None
) -> float | None:
    """Comfort heuristic blended with optional preference tokens (warm/mild/cool/dry)."""
    if summary is None or summary.daily_high_c is None:
        return None
    temperature = clamp(100 - abs(summary.daily_high_c - 24) * 6)
    base = (
        0.65 * temperature + 0.35 * (100 * (1 - summary.wet_day_fraction))
        if summary.wet_day_fraction is not None
        else temperature
    )
    if not preferences:
        return base

    targets = {"mild": 21.0, "warm": 28.0, "cool": 16.0, "hot": 32.0}
    matches: list[float] = []
    for raw in preferences:
        token = raw.strip().casefold()
        if token in targets:
            matches.append(clamp(100 - abs(summary.daily_high_c - targets[token]) * 6))
        elif token == "dry" and summary.wet_day_fraction is not None:
            matches.append(100 * (1 - summary.wet_day_fraction))
    if not matches:
        return base
    return 0.5 * base + 0.5 * (sum(matches) / len(matches))


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def interests_score(requested: list[str], offered: list[str]) -> float | None:
    """Curated fallback: exact tag overlap, used when no researched evidence exists."""
    if not requested or not offered:
        return None
    wanted = {_normalise(item) for item in requested}
    available = {_normalise(item) for item in offered}
    return round(100 * len(wanted & available) / len(wanted), 1)


def researched_interests_score(
    requested: list[str], fits: list[InterestFit]
) -> float | None:
    """Evidence-based fit: every requested interest counts, missing evidence counts as 0.

    A destination with strong evidence for one of three interests is a partial match, not a
    perfect one. The component stays unknown only when nothing was scored at all.
    """
    if not requested:
        return None
    scored = {
        _normalise(fit.interest): fit.score for fit in fits if fit.score is not None
    }
    if not scored:
        return None
    matched = sum(scored.get(_normalise(raw), 0.0) for raw in requested)
    return round(matched / len(requested), 1)


def budget_score(total_min: float, total_max: float, budget: float) -> float:
    """100 when the whole estimated range fits; otherwise a monotonic, never negative penalty.

    - `total_max <= budget` -> 100 (even the high end fits).
    - `total_min > budget` -> `100 * budget / total_min` (0 as the total doubles).
    - straddling range -> linear between "just fits" and "just starts over".
    """
    if budget <= 0:
        return 0.0
    if total_max <= budget:
        return 100.0
    if total_min > budget:
        return round(clamp(100.0 * budget / total_min), 1)
    return round(clamp(100.0 * (budget - total_min) / (total_max - total_min)), 1)


def logistics_score(flight: FlightOffer | None, max_flight_hours: float) -> float | None:
    if flight is None:
        return None
    max_minutes = max_flight_hours * 60
    duration = clamp(100 * (1 - flight.duration_minutes / max_minutes))
    stops = {0: 100.0, 1: 60.0, 2: 30.0}.get(flight.stops, 0.0)
    return 0.7 * duration + 0.3 * stops


def score_candidates(candidates: list[Candidate], request: SearchRequest) -> None:
    """Deterministic weighted score. Missing components are excluded and weights renormalized.

    Budget comes from the researched total for the selected scope and interests from the
    researched evidence, falling back to the curated tags when nothing was scored. Candidates
    with missing or partial research are marked `provisional` and lose ties.
    """
    weights = request.weight_config.model_dump()
    total_weight = sum(weights.values())

    for candidate in candidates:
        components: dict[str, float] = {}
        climate = climate_score(candidate.climate, request.climate_preferences)
        if climate is not None:
            components["climate"] = climate

        fits = candidate.report.interest_fit if candidate.report is not None else []
        researched = researched_interests_score(request.interests, fits)
        if researched is not None:
            components["interests"] = researched
            candidate.interests_source = "research"
        else:
            curated = interests_score(request.interests, candidate.destination.interests)
            if curated is not None:
                components["interests"] = curated
                candidate.interests_source = "curated"

        total = budget_range(candidate, request)
        if total is not None:
            components["budget"] = budget_score(
                total[0], total[1], request.budget_per_person_eur
            )

        logistics = logistics_score(candidate.flight, request.max_flight_hours)
        if logistics is not None:
            components["logistics"] = logistics
        # context needs research evidence (P3).

        available_weight = sum(weights[name] for name in components)
        candidate.component_scores = (
            {name: round(value, 1) for name, value in components.items()} or None
        )
        candidate.score_coverage = (
            round(available_weight / total_weight, 2) if total_weight else 0.0
        )
        candidate.score = (
            round(
                sum(weights[name] * value for name, value in components.items())
                / available_weight,
                1,
            )
            if available_weight
            else None
        )

    candidates.sort(
        key=lambda candidate: (
            candidate.score is None,
            -(candidate.score or 0.0),
            candidate.provisional,
            candidate.flight.price if candidate.flight and candidate.flight.price else 9e9,
            candidate.destination.name,
        )
    )
