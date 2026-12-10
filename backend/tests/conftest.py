from __future__ import annotations

import os
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Tests must be deterministic and offline regardless of the developer's `.env`.
# The live path is covered by tests that inject fake providers or override settings.
os.environ["DATA_MODE"] = "fixture"
# Never touch the developer's real SQLite file from the test suite. The directory lives
# inside the workspace because the OS temp area is not writable under the file sandbox.
# `Path.mkdir` is used instead of `tempfile.mkdtemp`: the latter creates an owner-only
# directory ACL that SQLite cannot open in this sandbox.
_TEST_DIR = Path(__file__).parents[1] / "data" / f"wherenext-tests-{os.urandom(4).hex()}"
_TEST_DIR.mkdir(parents=True)
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'wherenext.db').as_posix()}"
os.environ["ADMIN_EMAIL"] = "bootstrap@example.com"
os.environ["ADMIN_PASSWORD"] = "bootstrap-password"
os.environ["SESSION_COOKIE_SECURE"] = "false"

from app.db import Base, get_engine, get_session_factory, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.orm import UsageCounter, User  # noqa: E402
from app.services import auth as auth_service  # noqa: E402

TEST_PASSWORD = "tester-password"


@pytest.fixture(scope="session", autouse=True)
def _database():
    init_db()
    yield
    Base.metadata.drop_all(get_engine())
    get_engine().dispose()
    shutil.rmtree(_TEST_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    # The in-process throttle is module state; every test must start clean.
    auth_service._login_failures.clear()
    yield


@pytest.fixture(autouse=True)
def _reset_usage_counters():
    # Usage counters live in the shared test database now, so a test must not inherit the
    # previous one's counts (or leak its own).
    with get_session_factory()() as session:
        session.query(UsageCounter).delete()
        session.commit()
    yield


@pytest.fixture
def anonymous_client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def client() -> TestClient:
    """Authenticated client used by the existing search tests."""
    with get_session_factory()() as session:
        if session.query(User).filter_by(email="tester@example.com").first() is None:
            session.add(
                auth_service.create_user(
                    email="tester@example.com",
                    display_name="Tester",
                    password=TEST_PASSWORD,
                )
            )
            session.commit()
    test_client = TestClient(app)
    response = test_client.post(
        "/api/auth/login", json={"email": "tester@example.com", "password": TEST_PASSWORD}
    )
    assert response.status_code == 200
    return test_client


@pytest.fixture
def account():
    """Factory: creates an account and returns (logged-in client, id, email, password)."""

    def _account(
        *,
        is_admin: bool = False,
        is_active: bool = True,
        password: str = "user-password",
        display_name: str = "Test User",
        login: bool = True,
    ) -> tuple[TestClient, int, str, str]:
        email = f"user-{os.urandom(6).hex()}@example.com"
        with get_session_factory()() as session:
            user = auth_service.create_user(
                email=email,
                display_name=display_name,
                password=password,
                is_admin=is_admin,
                is_active=is_active,
            )
            session.add(user)
            session.commit()
            user_id = user.id
        test_client = TestClient(app)
        if login:
            response = test_client.post(
                "/api/auth/login", json={"email": email, "password": password}
            )
            assert response.status_code == 200
        return test_client, user_id, email, password

    return _account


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
