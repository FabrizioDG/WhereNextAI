from __future__ import annotations

import json
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db import get_session_factory
from app.models.orm import DestinationReportRow

# Bump when the research prompt or the stored payload shape changes, so old rows are ignored.
REPORT_PROMPT_VERSION = 1


class DestinationReportStore:
    """SQLite persistence for per-destination research, so Tavily is not paid for twice.

    Rows are keyed by destination, travel year and travel month: activities and events are
    date-bound, so a report researched for one period must not satisfy another.
    """

    def __init__(self, sessions: sessionmaker | None = None) -> None:
        self._sessions = sessions or get_session_factory()

    def get(
        self,
        stable_id: str,
        travel_year: int,
        month: int,
        *,
        max_age_days: int,
        version: int = REPORT_PROMPT_VERSION,
    ) -> dict[str, Any] | None:
        cutoff = int(time.time()) - max(0, max_age_days) * 86_400
        with self._sessions() as session:
            row = session.scalar(
                select(DestinationReportRow).where(
                    DestinationReportRow.stable_id == stable_id,
                    DestinationReportRow.travel_year == travel_year,
                    DestinationReportRow.month == month,
                )
            )
            if row is None or row.version != version or row.fetched_at < cutoff:
                return None
            try:
                payload = json.loads(row.payload_json)
            except json.JSONDecodeError:
                return None
            return payload if isinstance(payload, dict) else None

    def put(
        self,
        stable_id: str,
        travel_year: int,
        month: int,
        payload: dict[str, Any],
        *,
        version: int = REPORT_PROMPT_VERSION,
    ) -> None:
        now = int(time.time())
        with self._sessions() as session:
            row = session.scalar(
                select(DestinationReportRow).where(
                    DestinationReportRow.stable_id == stable_id,
                    DestinationReportRow.travel_year == travel_year,
                    DestinationReportRow.month == month,
                )
            )
            encoded = json.dumps(payload, default=str)
            if row is None:
                session.add(
                    DestinationReportRow(
                        stable_id=stable_id,
                        travel_year=travel_year,
                        month=month,
                        version=version,
                        payload_json=encoded,
                        fetched_at=now,
                    )
                )
            else:
                row.version = version
                row.payload_json = encoded
                row.fetched_at = now
            session.commit()
