from __future__ import annotations

import asyncio

import httpx
import pytest

from app.providers.cache import TTLCache
from app.providers.http import ProviderError
from app.providers.openmeteo import OpenMeteoClimateProvider


def test_openmeteo_summarizes_three_sample_years():
    payload = {
        "daily": {
            "temperature_2m_max": [10, 20],
            "temperature_2m_min": [0, 10],
            "precipitation_sum": [0, 2],
            "wind_speed_10m_max": [30, 50],
        }
    }

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            provider = OpenMeteoClimateProvider(client=client, cache=TTLCache(ttl_seconds=60))
            summary = await provider.summary(
                lat=38.72, lon=-9.14, month=1, years=(2023, 2024, 2025)
            )
            return provider, summary

    provider, summary = asyncio.run(run())

    assert summary.kind == "historical"
    assert summary.sample_count == 6
    assert summary.daily_high_c == 15.0
    assert summary.daily_low_c == 5.0
    assert summary.wet_day_fraction == 0.5
    assert summary.wind_max_kmh == 50.0
    assert provider.calls == 3


def test_openmeteo_rejects_empty_payload():
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"daily": {"temperature_2m_max": []}})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            provider = OpenMeteoClimateProvider(client=client, cache=TTLCache(ttl_seconds=60))
            await provider.summary(lat=1, lon=2, month=1, years=(2025,))

    with pytest.raises(ProviderError, match="no usable climate data"):
        asyncio.run(run())
