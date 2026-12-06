from __future__ import annotations

import asyncio
import calendar
import statistics
from datetime import date
from typing import Any

import httpx

from app.models.schemas import ClimateSummary
from app.providers.cache import CacheBackend, TTLCache, cache_key
from app.providers.http import ProviderError, get_json

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_VARIABLES = ",".join(
    [
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_sum",
        "wind_speed_10m_max",
    ]
)
WET_DAY_MM = 1.0
CLIMATE_CACHE_TTL = 180 * 24 * 3600
CLIMATE_CACHE = TTLCache(ttl_seconds=CLIMATE_CACHE_TTL, max_entries=256)


class OpenMeteoClimateProvider:
    """Historical climate summaries from Open-Meteo (one archive query per sample year)."""

    name = "open_meteo_historical"

    def __init__(self, *, client: httpx.AsyncClient, cache: CacheBackend | None = None) -> None:
        self._client = client
        self._cache = cache or CLIMATE_CACHE
        self.calls = 0

    async def summary(
        self, *, lat: float, lon: float, month: int, years: tuple[int, ...]
    ) -> ClimateSummary:
        key = cache_key(
            "open_meteo_climate_v1",
            {"lat": round(lat, 3), "lon": round(lon, 3), "month": month, "years": list(years)},
        )
        cached = self._cache.get(key)
        if cached is not None:
            return ClimateSummary.model_validate(cached)

        results = await asyncio.gather(
            *(self._fetch_year(lat, lon, month, year) for year in years),
            return_exceptions=True,
        )
        highs: list[float] = []
        lows: list[float] = []
        precipitation: list[float] = []
        winds: list[float] = []
        failures: list[Exception] = []
        for result in results:
            if isinstance(result, Exception):
                failures.append(result)
                continue
            highs.extend(result["highs"])
            lows.extend(result["lows"])
            precipitation.extend(result["precipitation"])
            winds.extend(result["winds"])

        if not highs and not lows:
            detail = str(failures[0]) if failures else "no daily data"
            raise ProviderError(f"Open-Meteo returned no usable climate data: {detail}")

        wet_fraction = (
            sum(1 for value in precipitation if value >= WET_DAY_MM) / len(precipitation)
            if precipitation
            else None
        )
        limitations = [
            "Historical monthly average for planning, not a forecast.",
            "Wet day = at least 1 mm of precipitation.",
        ]
        if failures:
            limitations.append("Some sample years were unavailable; sample size is reduced.")
        summary = ClimateSummary(
            kind="historical",
            period=f"{calendar.month_name[month]} {years[0]}-{years[-1]}",
            sample_count=len(highs) if highs else len(lows),
            daily_high_c=round(statistics.fmean(highs), 1) if highs else None,
            daily_low_c=round(statistics.fmean(lows), 1) if lows else None,
            wet_day_fraction=round(wet_fraction, 2) if wet_fraction is not None else None,
            wind_max_kmh=round(max(winds), 1) if winds else None,
            source="Open-Meteo Historical Weather API (ERA5)",
            limitations=limitations,
        )
        self._cache.set(
            key,
            summary.model_dump(mode="json"),
            CLIMATE_CACHE_TTL,
            "open_meteo",
        )
        return summary

    async def _fetch_year(
        self, lat: float, lon: float, month: int, year: int
    ) -> dict[str, list[float]]:
        last_day = calendar.monthrange(year, month)[1]
        self.calls += 1
        data = await get_json(
            self._client,
            ARCHIVE_URL,
            {
                "latitude": lat,
                "longitude": lon,
                "start_date": date(year, month, 1).isoformat(),
                "end_date": date(year, month, last_day).isoformat(),
                "daily": DAILY_VARIABLES,
                "timezone": "auto",
            },
            timeout=30,
        )
        daily: dict[str, Any] = data.get("daily") or {}
        return {
            "highs": _numbers(daily.get("temperature_2m_max")),
            "lows": _numbers(daily.get("temperature_2m_min")),
            "precipitation": _numbers(daily.get("precipitation_sum")),
            "winds": _numbers(daily.get("wind_speed_10m_max")),
        }


def _numbers(values: Any) -> list[float]:
    if not isinstance(values, list):
        return []
    return [float(value) for value in values if isinstance(value, (int, float))]
