from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


@pytest.fixture
def job_client(account):
    """Authenticated client whose TestClient portal stays open, so background jobs run."""
    _, user_id, email, password = account(login=False)
    with TestClient(app) as client:
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200
        yield client, user_id


def wait_for_job(client: TestClient, job_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get(f"/api/search/jobs/{job_id}")
        assert state.status_code == 200
        body = state.json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError("search job did not finish in time")


def test_fixture_search_runs_as_a_job_and_is_saved_to_history(job_client, search_payload):
    client, _ = job_client

    response = client.post("/api/search/jobs", json=search_payload)

    assert response.status_code == 202
    started = response.json()
    assert started["status"] in ("queued", "running")
    assert started["id"]

    state = wait_for_job(client, started["id"])

    assert state["status"] == "done"
    assert state["error"] is None
    result = state["result"]
    assert result["mode"] == "fixture"
    assert result["candidates"]
    assert result["meta"]["discovery_mode"] == "fixture"

    history = client.get("/api/history")
    assert history.status_code == 200
    assert history.json()["total"] == 1


def test_job_stream_carries_progress_and_the_result(job_client, search_payload):
    client, _ = job_client
    job_id = client.post("/api/search/jobs", json=search_payload).json()["id"]

    with client.stream("GET", f"/api/search/jobs/{job_id}/events") as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        body = "".join(stream.iter_text())

    assert "event: progress" in body
    done_events = [block for block in body.split("\n\n") if block.startswith("event: done")]
    assert len(done_events) == 1
    data = json.loads(done_events[0].split("data: ", 1)[1])
    assert data["result"]["mode"] == "fixture"
    assert data["result"]["candidates"]


def test_job_endpoints_require_authentication(anonymous_client, search_payload):
    assert anonymous_client.post("/api/search/jobs", json=search_payload).status_code == 401
    assert anonymous_client.get("/api/search/jobs/anything").status_code == 401
    assert anonymous_client.get("/api/search/jobs/anything/events").status_code == 401


def test_a_job_belongs_to_its_owner(job_client, account, search_payload):
    client, _ = job_client
    job_id = client.post("/api/search/jobs", json=search_payload).json()["id"]

    other_client, _, _, _ = account()
    assert other_client.get(f"/api/search/jobs/{job_id}").status_code == 404
    assert other_client.get(f"/api/search/jobs/{job_id}/events").status_code == 404
    assert other_client.get("/api/search/jobs/does-not-exist").status_code == 404


def test_past_dates_are_rejected_before_any_job_is_created(job_client, search_payload):
    client, _ = job_client
    search_payload["earliest_departure"] = "2000-01-01"

    response = client.post("/api/search/jobs", json=search_payload)

    assert response.status_code == 422
    assert client.get("/api/history").json()["total"] == 0


def test_live_job_without_a_key_fails_with_its_own_message(job_client, search_payload):
    client, _ = job_client
    app.dependency_overrides[get_settings] = lambda: Settings(data_mode="live", serpapi_key=None)
    try:
        job_id = client.post("/api/search/jobs", json=search_payload).json()["id"]
        state = wait_for_job(client, job_id)
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert state["status"] == "failed"
    assert "SERPAPI_KEY" in state["error"]
    assert state["result"] is None
    assert client.get("/api/history").json()["total"] == 0


def test_streaming_a_finished_job_after_a_restart_replays_it(job_client, search_payload):
    """No in-process channel (e.g. another worker): the stored row still answers."""
    client, _ = job_client
    job_id = client.post("/api/search/jobs", json=search_payload).json()["id"]
    wait_for_job(client, job_id)

    from app.services import search_jobs

    search_jobs._CHANNELS.pop(job_id, None)

    with client.stream("GET", f"/api/search/jobs/{job_id}/events") as stream:
        body = "".join(stream.iter_text())

    done_events = [block for block in body.split("\n\n") if block.startswith("event: done")]
    assert len(done_events) == 1
    assert json.loads(done_events[0].split("data: ", 1)[1])["result"]["mode"] == "fixture"
