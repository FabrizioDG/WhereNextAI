from __future__ import annotations

from app.models.schemas import ClimateSummary
from app.providers.openmeteo import monthly_climatology_from_daily
from app.services.scoring import climate_score


def test_monthly_aggregation_groups_by_month_and_skips_missing_days():
    daily = {
        "time": ["2024-01-01", "2024-01-02", "2024-07-01", "2024-07-02"],
        "temperature_2m_max": [10, 12, 30, None],
        "temperature_2m_min": [2, 4, 20, 21],
        "precipitation_sum": [0.0, 2.0, 0.0, 0.0],
    }

    series = monthly_climatology_from_daily(daily)

    assert len(series) == 12
    january = series[0]
    assert january.month == 1
    assert january.daily_high_c == 11
    assert january.daily_low_c == 3
    assert january.wet_day_fraction == 0.5
    assert january.sample_count == 2
    july = series[6]
    assert july.daily_high_c == 30
    assert july.sample_count == 1
    assert series[1].sample_count == 0
    assert series[1].daily_high_c is None


def test_climate_preferences_change_the_climate_score():
    summary = ClimateSummary(
        kind="historical",
        period="July 2023-2025",
        sample_count=90,
        daily_high_c=30,
        daily_low_c=20,
        wet_day_fraction=0.1,
        source="test",
    )

    base = climate_score(summary)
    warm = climate_score(summary, ["warm"])
    cool = climate_score(summary, ["cool"])
    dry = climate_score(summary, ["dry"])

    assert base is not None and warm is not None and cool is not None and dry is not None
    assert warm > base
    assert cool < base
    assert dry > base


def test_unknown_climate_preferences_fall_back_to_the_comfort_score():
    summary = ClimateSummary(
        kind="historical",
        period="July 2023-2025",
        sample_count=90,
        daily_high_c=24,
        daily_low_c=16,
        wet_day_fraction=0.2,
        source="test",
    )

    assert climate_score(summary, ["banana"]) == climate_score(summary)


def test_fixture_search_attaches_twelve_month_climate_to_the_shortlist(client, search_payload):
    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 200
    body = response.json()
    shortlisted = [candidate for candidate in body["candidates"] if candidate["shortlisted"]]
    assert shortlisted
    for candidate in shortlisted:
        months = candidate["monthly_climate"]
        assert months is not None and len(months) == 12
        assert [item["month"] for item in months] == list(range(1, 13))
        assert all(item["sample_count"] > 0 for item in months)
