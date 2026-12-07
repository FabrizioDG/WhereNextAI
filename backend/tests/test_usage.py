from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.main import app
from app.models.schemas import UsageBalance
from app.services.deepseek_balance import get_balance_service
from app.services.usage import DailyUsage, MonthlyUsage, UsageService, get_usage_service


@pytest.fixture
def usage_dir():
    path = Path(__file__).parents[1] / "data" / f"usage-test-{os.urandom(4).hex()}"
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_monthly_counter_resets_when_the_period_changes(usage_dir):
    path = usage_dir / "counter.json"
    counter = MonthlyUsage(path)

    assert counter.count() == 0
    assert counter.record(3) == 3
    assert counter.count() == 3

    path.write_text('{"month": "1999-01", "1999-01": 9}', encoding="utf-8")
    assert counter.count() == 0
    assert counter.record(2) == 2


def test_daily_counter_uses_a_daily_key(usage_dir):
    path = usage_dir / "daily.json"
    counter = DailyUsage(path)

    assert counter.record(4) == 4
    assert counter.count() == 4
    assert '"day"' in path.read_text(encoding="utf-8")


def test_usage_service_records_provider_counters(usage_dir):
    service = UsageService(usage_dir)

    service.record_search(tavily_credits=2, open_meteo_requests=4)
    service.record_search()

    assert service.tavily.count() == 2
    assert service.openmeteo.count() == 4


def test_usage_endpoint_requires_authentication(anonymous_client):
    assert anonymous_client.get("/api/usage").status_code == 401


def test_usage_endpoint_reports_counts_and_limits(client, usage_dir):
    service = UsageService(usage_dir)
    service.serpapi.record(3)
    service.record_search(tavily_credits=2, open_meteo_requests=4)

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

    app.dependency_overrides[get_usage_service] = lambda: service
    app.dependency_overrides[get_balance_service] = lambda: FakeBalances()
    try:
        response = client.get("/api/usage")
    finally:
        app.dependency_overrides.pop(get_usage_service, None)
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
