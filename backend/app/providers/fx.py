from __future__ import annotations

from datetime import date

import httpx

from app.providers.cache import CacheBackend, TTLCache, cache_key
from app.providers.http import ProviderError, get_json

FRANKFURTER_URL = "https://api.frankfurter.dev/v1/latest"
FX_CACHE_TTL = 24 * 3600
FX_CACHE = TTLCache(ttl_seconds=FX_CACHE_TTL, max_entries=64)


class FrankfurterRates:
    """ECB reference rates via Frankfurter. Free, no key; 1 EUR = rate units."""

    name = "frankfurter_ecb"

    def __init__(
        self, *, client: httpx.AsyncClient, cache: CacheBackend | None = None
    ) -> None:
        self._client = client
        self._cache = cache or FX_CACHE
        self.calls = 0

    async def eur_rate(self, currency: str) -> tuple[float, date] | None:
        code = currency.strip().upper()
        if len(code) != 3:
            return None
        if code == "EUR":
            return 1.0, date.today()

        key = cache_key("fx_eur_v1", {"currency": code})
        cached = self._cache.get(key)
        if cached is not None:
            try:
                return float(cached["rate"]), date.fromisoformat(str(cached["date"]))
            except (KeyError, TypeError, ValueError):
                pass

        self.calls += 1
        try:
            payload = await get_json(
                self._client,
                FRANKFURTER_URL,
                {"base": "EUR", "symbols": code},
                timeout=20,
            )
        except ProviderError:
            return None
        rates = payload.get("rates")
        if not isinstance(rates, dict) or code not in rates:
            return None
        try:
            rate = float(rates[code])
            rate_date = date.fromisoformat(str(payload.get("date")))
        except (TypeError, ValueError):
            return None
        if rate <= 0:
            return None
        self._cache.set(
            key,
            {"rate": rate, "date": rate_date.isoformat()},
            FX_CACHE_TTL,
            "frankfurter",
        )
        return rate, rate_date
