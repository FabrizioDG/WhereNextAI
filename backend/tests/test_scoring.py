from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.models.schemas import (
    Candidate,
    ClimateSummary,
    Destination,
    DestinationReport,
    FlightOffer,
    InterestFit,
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


def build_report(
    *,
    daily: tuple[float, float] | None = (30, 50),
    lodging: tuple[float, float] | None = (40, 60),
    fits: list[InterestFit] | None = None,
) -> DestinationReport:
    return DestinationReport(
        stable_id="report",
        travel_year=2027,
        month=8,
        version=1,
        fetched_at=datetime.now(UTC),
        daily_spending_min=daily[0] if daily else None,
        daily_spending_max=daily[1] if daily else None,
        lodging_nightly_min=lodging[0] if lodging else None,
        lodging_nightly_max=lodging[1] if lodging else None,
        interest_fit=fits or [],
    )


def test_budget_component_uses_the_researched_total_for_the_scope():
    # Flight 100, 4 nights, 2 travellers, lodging 40-60/room/night, daily 30-50 pp.
    # full: total 300-420; flights_and_lodging: 180-220.
    candidate = build_candidate(
        stable_id="totals", climate=None, interests=["food"], flight=True
    )
    candidate.report = build_report()
    request = build_request(budget_scope="full", budget_per_person_eur=650)
    score_candidates([candidate], request)
    assert candidate.component_scores is not None
    assert candidate.component_scores["budget"] == 100.0  # the whole range fits

    candidate = build_candidate(
        stable_id="straddle", climate=None, interests=["food"], flight=True
    )
    candidate.report = build_report()
    # Flight 100 + 4 nights: total 300-420; 360 sits halfway through the range.
    score_candidates([candidate], build_request(budget_scope="full", budget_per_person_eur=360))
    # (360 - 300) / (420 - 300) = 0.5
    assert candidate.component_scores is not None
    assert candidate.component_scores["budget"] == 50.0

    candidate = build_candidate(
        stable_id="lodging", climate=None, interests=["food"], flight=True
    )
    candidate.report = build_report()
    score_candidates(
        [candidate], build_request(budget_scope="flights_and_lodging", budget_per_person_eur=650)
    )
    assert candidate.component_scores is not None
    assert candidate.component_scores["budget"] == 100.0


def test_budget_stays_unknown_when_a_mandatory_cost_is_missing():
    candidate = build_candidate(
        stable_id="partial-report", climate=None, interests=["food"], flight=True
    )
    candidate.report = build_report(daily=None)
    score_candidates([candidate], build_request(budget_scope="full"))
    assert "budget" not in (candidate.component_scores or {})

    # The flights scope only needs the fare, which is known.
    candidate = build_candidate(
        stable_id="flights-only", climate=None, interests=["food"], flight=True
    )
    score_candidates([candidate], build_request(budget_scope="flights"))
    assert candidate.component_scores == {"interests": 100.0, "budget": 100.0, "logistics": 72.0}


def test_interests_come_from_research_and_fall_back_to_curated_tags():
    researched = build_candidate(
        stable_id="researched", climate=None, interests=["food"], flight=True
    )
    researched.report = build_report(
        fits=[InterestFit(interest="food", score=80, rationale="Markets.")]
    )
    score_candidates([researched], build_request())
    assert researched.interests_source == "research"
    assert researched.component_scores is not None
    assert researched.component_scores["interests"] == 80.0

    curated = build_candidate(
        stable_id="curated", climate=None, interests=["food"], flight=True
    )
    curated.report = build_report(fits=[])
    score_candidates([curated], build_request())
    assert curated.interests_source == "curated"
    assert curated.component_scores is not None
    assert curated.component_scores["interests"] == 100.0

    unknown = build_candidate(
        stable_id="unknown-interests", climate=None, interests=[], flight=True
    )
    score_candidates([unknown], build_request(interests=["food"]))
    assert unknown.interests_source is None
    assert "interests" not in (unknown.component_scores or {})


def test_an_unresearched_requested_interest_counts_as_no_match():
    candidate = build_candidate(
        stable_id="partial-fit", climate=None, interests=[], flight=True
    )
    candidate.report = build_report(fits=[InterestFit(interest="food", score=70)])
    score_candidates([candidate], build_request(interests=["food", "nightlife"]))
    assert candidate.component_scores is not None
    # 70 for food, nothing for nightlife: a partial match, not a perfect one.
    assert candidate.component_scores["interests"] == 35.0


def test_provisional_candidates_lose_ties():
    first = build_candidate(stable_id="alpha", climate=None, interests=[], flight=False)
    second = build_candidate(stable_id="beta", climate=None, interests=[], flight=False)
    first.report = build_report(fits=[InterestFit(interest="food", score=80)])
    second.report = build_report(fits=[InterestFit(interest="food", score=80)])
    second.provisional = True

    candidates = [second, first]
    score_candidates(candidates, build_request())

    assert [candidate.destination.stable_id for candidate in candidates] == ["alpha", "beta"]
