from __future__ import annotations

import os
import time

from app.db import get_session_factory
from app.models.orm import DestinationReportRow
from app.services.destination_reports import DestinationReportStore


def _stable_id(prefix: str = "lisbon-lis") -> str:
    # The suite shares one SQLite file, so every test owns its own destination rows.
    return f"{prefix}-{os.urandom(4).hex()}"


def test_report_is_scoped_by_destination_and_travel_period():
    store = DestinationReportStore()
    stable_id = _stable_id()
    payload = {
        "activities": [{"name": "Museu", "source_url": "https://example.com"}],
        "interest_fit": {"food": 80},
    }

    store.put(stable_id, 2027, 8, payload)

    assert store.get(stable_id, 2027, 8, max_age_days=90) == payload
    # A different travel year is a different period: an event calendar does not carry over.
    assert store.get(stable_id, 2028, 8, max_age_days=90) is None
    # Another destination must not read this row.
    assert store.get(_stable_id("porto-opo"), 2027, 8, max_age_days=90) is None


def test_bumped_prompt_version_invalidates_a_stored_report():
    store = DestinationReportStore()
    stable_id = _stable_id()
    payload = {"activities": [], "interest_fit": {}}

    store.put(stable_id, 2027, 8, payload, version=2)

    assert store.get(stable_id, 2027, 8, max_age_days=90) is None
    assert store.get(stable_id, 2027, 8, max_age_days=90, version=2) == payload


def test_stale_report_is_not_served_but_a_longer_ttl_still_reads_it():
    store = DestinationReportStore()
    stable_id = _stable_id()
    store.put(stable_id, 2027, 8, {"activities": [], "interest_fit": {}})

    with get_session_factory()() as session:
        row = (
            session.query(DestinationReportRow)
            .filter_by(stable_id=stable_id)
            .one()
        )
        row.fetched_at = int(time.time()) - 91 * 86_400
        session.commit()

    assert store.get(stable_id, 2027, 8, max_age_days=90) is None
    assert store.get(stable_id, 2027, 8, max_age_days=120) == {
        "activities": [],
        "interest_fit": {},
    }
