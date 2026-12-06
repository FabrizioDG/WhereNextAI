from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.models.schemas import (
    Candidate,
    ClimateSummary,
    Destination,
    FlightOffer,
    SearchRequest,
)
from app.services.scoring import score_candidates


def build_request(**overrides) -> SearchRequest:
    today = date.today()
    payload = {
        "origin_airports": ["MXP"],
        "earliest_departure": (today + timedelta(days=30)).isoformat(),
        "latest_return": (today + timedelta(days=80)).isoformat(),
        "duration_min": 3,
        "duration_max": 7,
        "travelers": 2,
        "budget_per_person_eur": 650,
        "max_flight_hours": 5,
        "interests": ["food"],
    }
    payload.update(overrides)
    return SearchRequest.model_validate(payload)


def build_candidate(
    *, stable_id: str, climate: ClimateSummary | None, interests: list[str], flight: bool
) -> Candidate:
    destination = Destination(
        stable_id=stable_id,
        name=stable_id.title(),
        country="Testland",
        airport="TST",
        lat=10,
        lon=20,
        timezone="UTC",
        interests=interests,
    )
    offer = (
        FlightOffer(
            origin="MXP",
            destination="TST",
            departure_date=date.today() + timedelta(days=30),
            return_date=date.today() + timedelta(days=34),
            duration_minutes=120,
            stops=0,
            price=100,
            fetched_at=datetime.now(UTC),
        )
        if flight
        else None
    )
    return Candidate(destination=destination, flight=offer, climate=climate)


def test_score_uses_available_components_and_renormalizes_weights():
    request = build_request()
    candidate = build_candidate(
        stable_id="complete",
        climate=ClimateSummary(
            kind="historical",
            period="Jan 2023-2025",
            sample_count=90,
            daily_high_c=24,
            daily_low_c=15,
            wet_day_fraction=0.0,
            source="test",
        ),
        interests=["food"],
        flight=True,
    )
    score_candidates([candidate], request)

    # climate 100, interests 100, logistics 72; available weights 0.55
    assert candidate.component_scores == {"climate": 100.0, "interests": 100.0, "logistics": 72.0}
    assert candidate.score == 94.9
    assert candidate.score_coverage == 0.55


def test_missing_climate_reduces_coverage_but_not_score_fairness():
    request = build_request()
    candidate = build_candidate(
        stable_id="no-climate", climate=None, interests=["food"], flight=True
    )
    score_candidates([candidate], request)

    assert "climate" not in (candidate.component_scores or {})
    assert candidate.score_coverage == 0.3
    assert candidate.score == 90.7  # 100 interests, 72 logistics over 0.30 available weight


def test_no_components_yields_unknown_score_not_zero():
    request = build_request(interests=[])
    candidate = build_candidate(stable_id="unknown", climate=None, interests=[], flight=False)
    score_candidates([candidate], request)

    assert candidate.component_scores is None
    assert candidate.score is None
    assert candidate.score_coverage == 0.0


def test_ranking_orders_by_score_and_keeps_unknown_last():
    request = build_request()
    good = build_candidate(
        stable_id="good",
        climate=ClimateSummary(
            kind="historical",
            period="Jan 2023-2025",
            sample_count=90,
            daily_high_c=24,
            daily_low_c=15,
            wet_day_fraction=0.1,
            source="test",
        ),
        interests=["food"],
        flight=True,
    )
    unknown = build_candidate(stable_id="unknown", climate=None, interests=[], flight=False)
    candidates = [unknown, good]
    score_candidates(candidates, request)

    assert [candidate.destination.stable_id for candidate in candidates] == ["good", "unknown"]
    assert good.score is not None and unknown.score is None
