from __future__ import annotations

import time
from datetime import date
from functools import lru_cache

from sqlalchemy import case
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_session_factory
from app.models.orm import UsageCounter


class UsageStore:
    """Reads and increments the `usage_counters` rows in the app database.

    The counters used to be JSON files, which reset to zero on Render's ephemeral disk. The
    database is the only mutable store that survives a deploy there (Neon on the free plan), and
    `provider` is the natural key: one row holds the current period, an older period reads as 0
    and is replaced on the next write.
    """

    def __init__(self, session_factory: sessionmaker[Session] | None = None) -> None:
        self._sessions = session_factory or get_session_factory()

    def count(self, provider: str, period: str) -> int:
        with self._sessions() as session:
            row = session.get(UsageCounter, provider)
            return row.used if row is not None and row.period == period else 0

    def add(self, provider: str, period: str, amount: int) -> int:
        if amount <= 0:
            return self.count(provider, period)
        self._upsert(provider, period, amount=amount)
        return self.count(provider, period)

    def set(self, provider: str, period: str, used: int) -> int:
        self._upsert(provider, period, used=max(0, used))
        return max(0, used)

    def _upsert(
        self,
        provider: str,
        period: str,
        *,
        amount: int = 0,
        used: int | None = None,
    ) -> None:
        now = int(time.time())
        with self._sessions() as session:
            dialect = session.get_bind().dialect.name
            # Both documented targets support an atomic upsert; anything else falls back to a
            # read-modify-write, which is enough for a single-user SQLite database.
            if dialect == "postgresql":
                from sqlalchemy.dialects.postgresql import insert
            elif dialect == "sqlite":
                from sqlalchemy.dialects.sqlite import insert
            else:  # pragma: no cover - only sqlite and postgres are documented targets
                insert = None

            if insert is None:  # pragma: no cover
                row = session.get(UsageCounter, provider)
                current = row.used if row is not None and row.period == period else 0
                value = current + amount if used is None else used
                session.merge(
                    UsageCounter(provider=provider, period=period, used=value, updated_at=now)
                )
            else:
                statement = insert(UsageCounter).values(
                    provider=provider,
                    period=period,
                    used=used if used is not None else amount,
                    updated_at=now,
                )
                if used is not None:
                    updates = {"period": period, "used": used, "updated_at": now}
                else:
                    updates = {
                        "period": period,
                        # A stale period restarts at zero instead of carrying the old count.
                        "used": case(
                            (UsageCounter.period == period, UsageCounter.used + amount),
                            else_=amount,
                        ),
                        "updated_at": now,
                    }
                session.execute(
                    statement.on_conflict_do_update(
                        index_elements=[UsageCounter.provider], set_=updates
                    )
                )
            session.commit()


class PeriodicUsage:
    """One provider counter that resets on the period boundary (month or day)."""

    period: str

    def __init__(self, provider: str, store: UsageStore | None = None) -> None:
        self.provider = provider
        self._store = store or get_usage_store()

    def _period_key(self) -> str:
        if self.period == "day":
            return date.today().isoformat()
        return date.today().strftime("%Y-%m")

    def count(self) -> int:
        return self._store.count(self.provider, self._period_key())

    def remaining(self, limit: int) -> int:
        return max(0, limit - self.count())

    def record(self, amount: int) -> int:
        return self._store.add(self.provider, self._period_key(), amount)

    def set(self, used: int) -> int:
        """Overwrite the current period with a provider-reported value."""
        return self._store.set(self.provider, self._period_key(), used)


class MonthlyUsage(PeriodicUsage):
    period = "month"


class DailyUsage(PeriodicUsage):
    period = "day"


class SerpApiUsage(MonthlyUsage):
    """Monthly SerpApi search counter that keeps live spending under the self-imposed cap."""


class UsageService:
    """All provider counters used by the header strip and the quota checks."""

    def __init__(self, store: UsageStore | None = None) -> None:
        self.store = store or get_usage_store()
        self.serpapi = SerpApiUsage("serpapi", self.store)
        self.tavily = MonthlyUsage("tavily", self.store)
        self.openmeteo = DailyUsage("open_meteo", self.store)

    def record_search(
        self,
        *,
        tavily_credits: int = 0,
        open_meteo_requests: int = 0,
    ) -> None:
        if tavily_credits > 0:
            self.tavily.record(tavily_credits)
        if open_meteo_requests > 0:
            self.openmeteo.record(open_meteo_requests)


@lru_cache
def get_usage_store() -> UsageStore:
    return UsageStore()


@lru_cache
def get_usage_service() -> UsageService:
    return UsageService()
