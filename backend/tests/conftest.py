from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def search_payload() -> dict:
    today = date.today()
    return {
        "origin_airports": ["mxp", "lin"],
        "earliest_departure": (today + timedelta(days=30)).isoformat(),
        "latest_return": (today + timedelta(days=75)).isoformat(),
        "duration_min": 3,
        "duration_max": 7,
        "travelers": 2,
        "budget_per_person_eur": 650,
        "max_flight_hours": 5,
        "interests": ["food", "culture"],
    }
