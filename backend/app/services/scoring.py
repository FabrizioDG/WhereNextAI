from __future__ import annotations

from app.models.schemas import Candidate, ClimateSummary, FlightOffer, SearchRequest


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


def interests_score(requested: list[str], offered: list[str]) -> float | None:
    if not requested or not offered:
        return None
    wanted = {item.casefold() for item in requested}
    available = {item.casefold() for item in offered}
    return 100 * len(wanted & available) / len(wanted)


def logistics_score(flight: FlightOffer | None, max_flight_hours: float) -> float | None:
    if flight is None:
        return None
    max_minutes = max_flight_hours * 60
    duration = clamp(100 * (1 - flight.duration_minutes / max_minutes))
    stops = {0: 100.0, 1: 60.0, 2: 30.0}.get(flight.stops, 0.0)
    return 0.7 * duration + 0.3 * stops


def score_candidates(candidates: list[Candidate], request: SearchRequest) -> None:
    """Deterministic weighted score. Missing components are excluded and weights renormalized."""
    weights = request.weight_config.model_dump()
    total_weight = sum(weights.values())

    for candidate in candidates:
        components: dict[str, float] = {}
        climate = climate_score(candidate.climate, request.climate_preferences)
        if climate is not None:
            components["climate"] = climate
        interests = interests_score(request.interests, candidate.destination.interests)
        if interests is not None:
            components["interests"] = interests
        logistics = logistics_score(candidate.flight, request.max_flight_hours)
        if logistics is not None:
            components["logistics"] = logistics
        # budget needs a total trip cost (P2); context needs research evidence (P3).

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
            candidate.flight.price if candidate.flight and candidate.flight.price else 9e9,
            candidate.destination.name,
        )
    )
