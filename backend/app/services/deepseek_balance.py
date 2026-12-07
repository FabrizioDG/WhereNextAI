from __future__ import annotations

import time
from functools import lru_cache

from app.config import Settings
from app.models.schemas import UsageBalance
from app.providers.deepseek import fetch_balance
from app.providers.http import ProviderError

BALANCE_CACHE_SECONDS = 300


class DeepSeekBalanceService:
    """Cached account balance. Failures fall back to the last known value, then to nothing."""

    def __init__(self, ttl_seconds: int = BALANCE_CACHE_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._cached: UsageBalance | None = None
        self._fetched_at = 0.0

    async def get(self, settings: Settings) -> UsageBalance | None:
        if settings.deepseek_api_key is None:
            return None
        now = time.time()
        if self._cached is not None and now - self._fetched_at < self._ttl:
            return self._cached
        try:
            balance = await fetch_balance(
                settings.deepseek_api_key.get_secret_value(),
                settings.deepseek_base_url,
            )
        except (ProviderError, OSError):
            return self._cached
        if balance is None:
            return self._cached
        self._cached = balance
        self._fetched_at = now
        return balance


@lru_cache
def get_balance_service() -> DeepSeekBalanceService:
    return DeepSeekBalanceService()
