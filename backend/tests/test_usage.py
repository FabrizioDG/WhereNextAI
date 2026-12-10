from __future__ import annotations

from datetime import UTC, date, datetime

from app.db import get_session_factory
from app.main import app
from app.models.orm import UsageCounter
from app.models.schemas import UsageBalance
from app.services.deepseek_balance import get_balance_service
from app.services.provider_usage import ProviderUsage, get_provider_usage_service
from app.services.usage import DailyUsage, MonthlyUsage, UsageService, get_usage_service


def _row(provider: str) -> UsageCounter:
    with get_session_factory()() as session:
        row = session.get(UsageCounter, provider)
        assert row is not None
        return row


def test_monthly_counter_resets_when_the_period_changes():
    counter = MonthlyUsage("synthetic")

    assert counter.count() == 0
    assert counter.record(3) == 3
    assert counter.count() == 3

    with get_session_factory()() as session:
        row = session.get(UsageCounter, "synthetic")
        assert row is not None
        row.period = "1999-01"
        row.used = 9
        session.commit()

    assert counter.count() == 0
    assert counter.record(2) == 2


def test_daily_counter_uses_a_daily_key():
    counter = DailyUsage("synthetic-daily")

    assert counter.record(4) == 4
    assert counter.count() == 4
    assert _row("synthetic-daily").period == date.today().isoformat()


def test_usage_service_records_provider_counters():
    service = UsageService()

    service.record_search(tavily_credits=2, open_meteo_requests=4)
    service.record_search()

    assert service.tavily.count() == 2
    assert service.openmeteo.count() == 4


def test_usage_endpoint_requires_authentication(anonymous_client):
    assert anonymous_client.get("/api/usage").status_code == 401


class FakeBalances:
    async def get(self, settings):
        return UsageBalance(
            currency="USD",
            total=3.61,
            granted=0.5,
            topped_up=3.11,
            is_available=True,
            fetched_at=datetime.now(UTC),
        )


class NoProviderUsage:
    async def get(self, settings):
        return {}


def test_usage_endpoint_reports_counts_and_limits(client):
    service = UsageService()
    service.serpapi.record(3)
    service.record_search(tavily_credits=2, open_meteo_requests=4)

    app.dependency_overrides[get_usage_service] = lambda: service
    app.dependency_overrides[get_provider_usage_service] = lambda: NoProviderUsage()
    app.dependency_overrides[get_balance_service] = lambda: FakeBalances()
    try:
        response = client.get("/api/usage")
    finally:
        app.dependency_overrides.pop(get_usage_service, None)
        app.dependency_overrides.pop(get_provider_usage_service, None)
        app.dependency_overrides.pop(get_balance_service, None)

    assert response.status_code == 200
    body = response.json()
    items = {item["provider"]: item for item in body["items"]}
    assert items["serpapi"]["used"] == 3
    assert items["tavily"]["used"] == 2
    assert "deepseek" not in items
    assert items["open_meteo"]["used"] == 4
    assert items["open_meteo"]["period"] == "day"
    assert items["open_meteo"]["approximate"] is True
    assert all(item["limit"] > 0 for item in items.values())
    assert len(body["balances"]) == 1
    balance = body["balances"][0]
    assert balance["provider"] == "deepseek"
    assert balance["currency"] == "USD"
    assert balance["total"] == 3.61
    assert balance["granted"] == 0.5
    assert balance["topped_up"] == 3.11
    assert balance["is_available"] is True
    assert "not only this app" in balance["note"]


class ReportedUsage:
    async def get(self, settings):
        return {
            "serpapi": ProviderUsage(used=4, limit=10),
            "tavily": ProviderUsage(used=7, limit=1000),
        }


def test_usage_endpoint_prefers_provider_reported_values_and_syncs_the_counter(client):
    service = UsageService()
    service.serpapi.record(1)  # a redeploy would have reset this to zero

    app.dependency_overrides[get_usage_service] = lambda: service
    app.dependency_overrides[get_provider_usage_service] = lambda: ReportedUsage()
    app.dependency_overrides[get_balance_service] = lambda: FakeBalances()
    try:
        response = client.get("/api/usage")
    finally:
        app.dependency_overrides.pop(get_usage_service, None)
        app.dependency_overrides.pop(get_provider_usage_service, None)
        app.dependency_overrides.pop(get_balance_service, None)

    items = {item["provider"]: item for item in response.json()["items"]}
    assert items["serpapi"]["used"] == 4
    # The smaller of the reported plan and the self-imposed cap is the budget that applies.
    assert items["serpapi"]["limit"] == 10
    assert items["tavily"]["used"] == 7
    assert items["tavily"]["limit"] == 1000
    # The local counter now agrees with the header, so the per-run guard is not optimistic.
    assert service.serpapi.count() == 4
    assert service.tavily.count() == 7
