from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.config import Settings
from app.db import get_session_factory
from app.models.orm import DestinationCost
from app.models.schemas import Candidate, Destination, FlightOffer, SearchRequest
from app.providers.tavily import TavilyResult
from app.services.cost_research import (
    COST_PROMPT_VERSION,
    CostResearchResult,
    DestinationCostStore,
    LiveCostResearcher,
)
from app.services.costs import enrich_shortlist


def build_destination(stable_id: str) -> Destination:
    return Destination(
        stable_id=stable_id,
        name="Lisbon",
        country="Portugal",
        airport="LIS",
        lat=38.72,
        lon=-9.14,
    )


def build_request(**overrides) -> SearchRequest:
    today = date.today()
    payload = {
        "origin_airports": ["MXP"],
        "earliest_departure": (today + timedelta(days=20)).isoformat(),
        "latest_return": (today + timedelta(days=80)).isoformat(),
        "duration_min": 3,
        "duration_max": 7,
        "travelers": 2,
        "budget_per_person_eur": 500,
        "max_flight_hours": 5,
        "interests": ["food"],
    }
    payload.update(overrides)
    return SearchRequest.model_validate(payload)


def build_candidate(price: float = 100) -> Candidate:
    departure = date.today() + timedelta(days=30)
    flight = FlightOffer(
        origin="MXP",
        destination="LIS",
        departure_date=departure,
        return_date=departure + timedelta(days=7),
        duration_minutes=150,
        stops=0,
        price=price,
        party_size=2,
        provider="serpapi_google_travel_explore",
        fetched_at=datetime.now(UTC),
    )
    return Candidate(destination=build_destination("lisbon-pt"), flight=flight, score=80)


class FakeFlights:
    name = "fake_flights"
    calls = 0

    async def confirm(self, **kwargs) -> FlightOffer:
        self.calls += 1
        departure = kwargs["departure_date"]
        return FlightOffer(
            origin="MXP",
            destination="LIS",
            departure_date=departure,
            return_date=kwargs["return_date"],
            duration_minutes=150,
            stops=0,
            price=120,
            party_size=2,
            provider="serpapi_google_flights",
            fetched_at=datetime.now(UTC),
        )


class FakeHotels:
    name = "fake_hotels"
    calls = 0

    async def estimate(self, **kwargs):
        self.calls += 1
        from app.providers.serpapi_hotels import LodgingQuote

        return LodgingQuote(
            property_name="Hotel Example",
            property_type="hotel",
            total=300,
            nightly=43,
            currency="EUR",
            fetched_at=datetime.now(UTC),
            source_url="https://example.com/hotel",
            source_label="Official site",
            limitations=[],
            total_max=420,
            nightly_max=60,
            quotes_count=4,
        )


class FakeResearch:
    def __init__(self, result: CostResearchResult) -> None:
        self.result = result
        self.calls = 0

    async def estimate(self, destination, month) -> CostResearchResult:
        self.calls += 1
        return self.result


class FakeTavily:
    def __init__(self, results: list[TavilyResult]) -> None:
        self.results = results
        self.calls = 0
        self.queries: list[str] = []

    async def search(self, query: str, *, max_results: int = 6):
        self.calls += 1
        self.queries.append(query)
        return self.results


class FakeLLM:
    def __init__(self, payload) -> None:
        self.payloads = payload if isinstance(payload, list) else [payload]
        self.index = 0
        self.calls = 0
        self.tokens = 0

    async def extract_json(self, *, system: str, user: str, max_tokens: int = 900):
        self.calls += 1
        self.tokens += 120
        payload = self.payloads[min(self.index, len(self.payloads) - 1)]
        self.index += 1
        if isinstance(payload, Exception):
            raise payload
        return payload, 120


class FakeFX:
    def __init__(self, rate: float | None) -> None:
        self.rate = rate
        self.calls = 0

    async def eur_rate(self, currency: str):
        self.calls += 1
        if self.rate is None:
            return None
        return self.rate, date(2026, 12, 4)


def snippets() -> list[TavilyResult]:
    return [
        TavilyResult(
            title="Travel costs in Lisbon",
            url="https://example.com/lisbon-costs",
            content="A meal costs 15 EUR, daily budget around 50-100 EUR, hotels 80-120 EUR.",
            published_date="2026-11-02",
        )
    ]


def extracted(currency: str = "EUR", daily=(54, 108), lodging=(108, 216)) -> dict:
    return {
        "daily": {"min": daily[0], "max": daily[1], "currency": currency},
        "lodging_nightly": {"min": lodging[0], "max": lodging[1], "currency": currency},
        "daily_basis": "meals, local transport, attractions",
        "daily_detail": "Low end: street food. High end: mid-range restaurants and museums.",
        "confidence": "medium",
        "source_indexes": [1],
        "notes": "snippet 1",
    }


def test_research_is_persisted_and_reused_without_tavily():
    stable_id = f"test-cache-{os.urandom(4).hex()}"
    store = DestinationCostStore(get_session_factory())
    tavily = FakeTavily(snippets())
    llm = FakeLLM(extracted())
    fx = FakeFX(1.08)
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture", cost_research_ttl_days=90),
        tavily=tavily,
        llm=llm,
        fx=fx,
        store=store,
    )

    first = asyncio.run(researcher.estimate(build_destination(stable_id), 12))
    second = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert first.daily_min_eur == 50
    assert first.daily_max_eur == 100
    assert first.lodging_nightly_min_eur == 100
    assert first.lodging_nightly_max_eur == 200
    assert first.tavily_calls == 1 and first.llm_calls == 1
    assert second.cached is True
    assert second.daily_min_eur == 50
    assert tavily.calls == 1 and llm.calls == 1

    with get_session_factory()() as session:
        row = session.scalar(
            select(DestinationCost).where(DestinationCost.stable_id == stable_id)
        )
        assert row is not None
        assert row.version == COST_PROMPT_VERSION
        assert "daily_min_eur" in row.payload_json


def test_stale_research_is_refreshed():
    stable_id = f"test-stale-{os.urandom(4).hex()}"
    store = DestinationCostStore(get_session_factory())
    tavily = FakeTavily(snippets())
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture", cost_research_ttl_days=30),
        tavily=tavily,
        llm=FakeLLM(extracted(currency="EUR")),
        fx=FakeFX(1.0),
        store=store,
    )
    asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    with get_session_factory()() as session:
        row = session.scalar(
            select(DestinationCost).where(DestinationCost.stable_id == stable_id)
        )
        assert row is not None
        row.fetched_at = int(time.time()) - 60 * 86_400
        session.commit()

    refreshed = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert refreshed.cached is False
    assert tavily.calls == 2


def test_invalid_extraction_and_missing_sources_stay_unknown():
    stable_id = f"test-invalid-{os.urandom(4).hex()}"
    store = DestinationCostStore(get_session_factory())

    broken = LiveCostResearcher(
        Settings(data_mode="fixture"),
        tavily=FakeTavily(snippets()),
        llm=FakeLLM(
            {
                "daily": {"min": 100, "max": 50, "currency": "EUR"},
                "source_indexes": [1],
            }
        ),
        fx=FakeFX(1.0),
        store=store,
    )
    result = asyncio.run(broken.estimate(build_destination(stable_id), 12))
    assert result.daily_min_eur is None
    assert result.warning is not None

    unsourced = LiveCostResearcher(
        Settings(data_mode="fixture"),
        tavily=FakeTavily(snippets()),
        llm=FakeLLM(extracted() | {"source_indexes": [9]}),
        fx=FakeFX(1.0),
        store=store,
    )
    result = asyncio.run(unsourced.estimate(build_destination(stable_id + "-b"), 12))
    assert result.daily_min_eur is None
    assert "without usable sources" in (result.warning or "")


def test_research_without_usable_values_is_not_cached():
    stable_id = f"test-unusable-{os.urandom(4).hex()}"
    tavily = FakeTavily(snippets())
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture", cost_research_max_searches=1),
        tavily=tavily,
        llm=FakeLLM(
            {
                "daily": {"min": 1, "max": 2, "currency": "EUR"},
                "lodging_nightly": None,
                "confidence": "low",
                "source_indexes": [1],
            }
        ),
        fx=FakeFX(1.0),
        store=DestinationCostStore(get_session_factory()),
    )

    first = asyncio.run(researcher.estimate(build_destination(stable_id), 12))
    second = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert first.daily_min_eur is None
    assert first.warning is not None
    assert tavily.calls == 2
    assert second.cached is False


def test_a_second_query_runs_when_the_first_has_no_numbers():
    stable_id = f"test-retry-{os.urandom(4).hex()}"
    tavily = FakeTavily(snippets())
    llm = FakeLLM(
        [
            {"daily": None, "lodging_nightly": None, "confidence": "low", "source_indexes": []},
            extracted(),
        ]
    )
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture", cost_research_max_searches=2),
        tavily=tavily,
        llm=llm,
        fx=FakeFX(1.0),
        store=DestinationCostStore(get_session_factory()),
    )

    result = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert result.daily_min_eur == 54
    assert result.lodging_nightly_min_eur == 108
    assert result.tavily_calls == 2 and result.llm_calls == 2
    assert tavily.calls == 2 and llm.calls == 2
    assert "trip budget" in tavily.queries[1]


def test_retry_targets_the_field_that_is_still_missing():
    stable_id = f"test-targeted-{os.urandom(4).hex()}"
    tavily = FakeTavily(snippets())
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture", cost_research_max_searches=2),
        tavily=tavily,
        llm=FakeLLM([extracted() | {"lodging_nightly": None}, extracted()]),
        fx=FakeFX(1.0),
        store=DestinationCostStore(get_session_factory()),
    )

    result = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert result.daily_min_eur == 54
    assert result.lodging_nightly_min_eur == 108
    assert "average hotel room price per night" in tavily.queries[1]


def test_search_attempts_are_capped_by_the_setting():
    stable_id = f"test-capped-{os.urandom(4).hex()}"
    tavily = FakeTavily(snippets())
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture", cost_research_max_searches=2),
        tavily=tavily,
        llm=FakeLLM({"daily": None, "lodging_nightly": None, "source_indexes": []}),
        fx=FakeFX(1.0),
        store=DestinationCostStore(get_session_factory()),
    )

    result = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert result.daily_min_eur is None
    assert result.tavily_calls == 2
    assert tavily.calls == 2


def test_non_eur_prices_are_converted_by_ecb_rate():
    stable_id = f"test-fx-{os.urandom(4).hex()}"
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture"),
        tavily=FakeTavily(snippets()),
        llm=FakeLLM(extracted(currency="USD", daily=(54, 108), lodging=(108, 216))),
        fx=FakeFX(1.08),
        store=DestinationCostStore(get_session_factory()),
    )

    result = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    assert (result.daily_min_eur, result.daily_max_eur) == (50, 100)
    assert (result.lodging_nightly_min_eur, result.lodging_nightly_max_eur) == (100, 200)


def test_overlong_narrative_is_truncated_instead_of_discarding_prices():
    stable_id = f"test-long-{os.urandom(4).hex()}"
    researcher = LiveCostResearcher(
        Settings(data_mode="fixture"),
        tavily=FakeTavily(snippets()),
        llm=FakeLLM(
            extracted()
            | {"daily_basis": "x" * 250, "daily_detail": "y" * 2000, "notes": "z" * 900}
        ),
        fx=FakeFX(1.0),
        store=DestinationCostStore(get_session_factory()),
    )

    result = asyncio.run(researcher.estimate(build_destination(stable_id), 12))

    # A cosmetic overflow must never cost the researched prices (the old behaviour warned and
    # dropped the whole extraction).
    assert (result.daily_min_eur, result.daily_max_eur) == (54, 108)
    assert len(result.basis or "") == 200
    assert len(result.detail or "") == 1200
    assert result.warning is None


def full_research() -> CostResearchResult:
    return CostResearchResult(
        daily_min_eur=30,
        daily_max_eur=50,
        lodging_nightly_min_eur=80,
        lodging_nightly_max_eur=120,
        basis="meals, local transport, attractions",
        detail="Low end: street food. High end: mid-range restaurants and museums.",
        confidence="medium",
        fetched_at=datetime.now(UTC),
    )


def test_full_scope_totals_and_straddling_verdict():
    candidate = build_candidate()
    research = FakeResearch(full_research())
    request = build_request(budget_scope="full", budget_per_person_eur=500)

    asyncio.run(
        enrich_shortlist(
            [candidate],
            request,
            FakeFlights(),
            None,
            size=3,
            cost_researcher=research,
        )
    )

    assert research.calls == 1
    assert candidate.cost is not None
    assert candidate.cost.flight == 120
    assert candidate.cost.lodging_min == 40  # 80 / 2 travellers
    assert candidate.cost.lodging_max == 60
    assert (candidate.cost.daily_spending_min, candidate.cost.daily_spending_max) == (30, 50)
    assert candidate.cost.daily_spending_detail == (
        "Low end: street food. High end: mid-range restaurants and museums."
    )
    assert candidate.cost.total_min == 370  # 120 + 40 + 30*7
    assert candidate.cost.total_max == 530  # 120 + 60 + 50*7
    assert candidate.cost.completeness == "complete"
    assert candidate.cost.lodging_source == "research"
    # 370 <= 500 < 530: the range straddles the cap, so the verdict must stay honest.
    assert candidate.budget_verdict == "unknown"
    assert candidate.shortlisted is True


def test_full_scope_over_budget_is_removed():
    candidate = build_candidate()
    request = build_request(budget_scope="full", budget_per_person_eur=300)

    asyncio.run(
        enrich_shortlist(
            [candidate],
            request,
            FakeFlights(),
            None,
            size=3,
            cost_researcher=FakeResearch(full_research()),
        )
    )

    assert candidate.budget_verdict == "over"
    assert candidate.shortlisted is False
    assert any("full-trip minimum" in warning for warning in candidate.warnings)


def test_full_scope_without_daily_keeps_partial_total():
    candidate = build_candidate()
    research = FakeResearch(
        CostResearchResult(
            lodging_nightly_min_eur=80,
            lodging_nightly_max_eur=120,
            fetched_at=datetime.now(UTC),
        )
    )

    asyncio.run(
        enrich_shortlist(
            [candidate],
            build_request(budget_scope="full"),
            FakeFlights(),
            None,
            size=3,
            cost_researcher=research,
        )
    )

    assert candidate.cost is not None
    assert candidate.cost.daily_spending_min is None
    assert candidate.cost.total_min is None
    assert candidate.cost.completeness == "partial"
    assert candidate.budget_verdict == "unknown"


def test_full_scope_uses_serpapi_lodging_when_hotels_are_requested():
    candidate = build_candidate()
    research = FakeResearch(full_research())
    request = build_request(budget_scope="full", include_hotels=True)

    asyncio.run(
        enrich_shortlist(
            [candidate],
            request,
            FakeFlights(),
            FakeHotels(),
            size=3,
            include_hotels=True,
            cost_researcher=research,
        )
    )

    assert candidate.cost is not None
    assert candidate.cost.lodging_source == "serpapi_google_hotels"
    assert candidate.cost.lodging_min == 150  # 300 / 2 travellers
    assert candidate.cost.lodging_max == 210  # median 420 / 2 travellers
    assert candidate.cost.lodging_quotes_count == 4
    assert candidate.cost.lodging_property == "Hotel Example"
    assert candidate.cost.lodging_source_url == "https://example.com/hotel"
    assert candidate.cost.daily_spending_min == 30
    assert candidate.cost.total_min == 480  # 120 + 150 + 30*7
    assert candidate.cost.total_max == 680  # 120 + 210 + 50*7


def test_fixture_full_scope_returns_synthetic_complete_estimates(client, search_payload):
    search_payload["budget_scope"] = "full"
    search_payload["budget_per_person_eur"] = 900

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["budget_scope"] == "full"
    assert body["meta"]["tavily_calls"] == 0
    shortlisted = [candidate for candidate in body["candidates"] if candidate["shortlisted"]]
    assert shortlisted
    for candidate in shortlisted:
        cost = candidate["cost"]
        assert cost["completeness"] == "complete"
        assert cost["lodging_source"] == "fixture"
        assert cost["total_min"] <= cost["total_max"]
        assert cost["daily_spending_min"] <= cost["daily_spending_max"]
        # The card's popup needs a narrative even without provider keys.
        assert cost["daily_spending_detail"]
    assert any("synthetic" in warning for warning in body["meta"]["warnings"])
