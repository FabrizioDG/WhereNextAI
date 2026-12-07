from __future__ import annotations

import time
from datetime import date, timedelta

from app.config import Settings, get_settings
from app.db import get_session_factory
from app.main import app
from app.models.orm import SearchRecord
from app.models.schemas import SearchRequest, SearchResponse


def test_history_requires_authentication(anonymous_client):
    assert anonymous_client.get("/api/history").status_code == 401


def test_search_is_saved_and_can_be_reopened(account, search_payload):
    client, _, _, _ = account()
    search = client.post("/api/search", json=search_payload)
    assert search.status_code == 200
    search_body = search.json()

    listing = client.get("/api/history")
    assert listing.status_code == 200
    page = listing.json()
    assert page["total"] == 1
    item = page["items"][0]
    assert "MXP, LIN" in item["title"]
    assert item["mode"] == "fixture"
    assert item["candidate_count"] == len(search_body["candidates"])
    assert item["shortlisted_count"] == sum(
        1 for candidate in search_body["candidates"] if candidate["shortlisted"]
    )

    detail_response = client.get(f"/api/history/{item['id']}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["request"]["origin_airports"] == ["MXP", "LIN"]
    assert detail["request"]["budget_per_person_eur"] == 650
    assert detail["response"]["mode"] == "fixture"
    assert len(detail["response"]["candidates"]) == item["candidate_count"]
    assert detail["response"]["meta"]["discovery_mode"] == "fixture"


def test_history_is_private_per_user(account, search_payload):
    alice, _, _, _ = account()
    bob, _, _, _ = account()
    assert alice.post("/api/search", json=search_payload).status_code == 200
    entry_id = alice.get("/api/history").json()["items"][0]["id"]

    assert bob.get("/api/history").json()["total"] == 0
    assert bob.get(f"/api/history/{entry_id}").status_code == 404
    assert bob.delete(f"/api/history/{entry_id}").status_code == 404


def test_delete_removes_only_that_entry(account, search_payload):
    client, _, _, _ = account()
    assert client.post("/api/search", json=search_payload).status_code == 200
    assert client.post("/api/search", json=search_payload).status_code == 200
    entry_id = client.get("/api/history").json()["items"][0]["id"]

    deleted = client.delete(f"/api/history/{entry_id}")

    assert deleted.status_code == 204
    assert client.get(f"/api/history/{entry_id}").status_code == 404
    page = client.get("/api/history").json()
    assert page["total"] == 1
    assert entry_id not in {item["id"] for item in page["items"]}


def test_history_retention_cap_prunes_old_entries(account, search_payload):
    client, _, _, _ = account()
    app.dependency_overrides[get_settings] = lambda: Settings(
        data_mode="fixture", history_max_per_user=1
    )
    try:
        assert client.post("/api/search", json=search_payload).status_code == 200
        assert client.post("/api/search", json=search_payload).status_code == 200
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert client.get("/api/history").json()["total"] == 1


def test_stored_search_whose_dates_have_passed_still_reopens(account, search_payload):
    client, user_id, _, _ = account()
    current = client.post("/api/search", json=search_payload)
    assert current.status_code == 200

    today = date.today()
    past_payload = dict(search_payload)
    past_payload["earliest_departure"] = (today - timedelta(days=60)).isoformat()
    past_payload["latest_return"] = (today - timedelta(days=30)).isoformat()
    past_request = SearchRequest.model_validate(past_payload)

    with get_session_factory()() as session:
        session.add(
            SearchRecord(
                user_id=user_id,
                created_at=int(time.time()),
                title="Past window",
                request_json=past_request.model_dump_json(),
                response_json=SearchResponse.model_validate(current.json()).model_dump_json(),
                mode="fixture",
                candidate_count=len(current.json()["candidates"]),
                shortlisted_count=0,
            )
        )
        session.commit()

    entry_id = client.get("/api/history").json()["items"][0]["id"]
    detail = client.get(f"/api/history/{entry_id}")

    assert detail.status_code == 200
    assert detail.json()["request"]["earliest_departure"] == past_payload["earliest_departure"]
    client, _, _, _ = account()
    assert client.post("/api/search", json=search_payload).status_code == 200
    assert client.post("/api/search", json=search_payload).status_code == 200

    first = client.get("/api/history", params={"limit": 1, "offset": 0}).json()
    second = client.get("/api/history", params={"limit": 1, "offset": 1}).json()

    assert first["total"] == 2
    assert len(first["items"]) == 1
    assert first["items"][0]["id"] != second["items"][0]["id"]
