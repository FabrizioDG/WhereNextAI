from __future__ import annotations

from datetime import date, timedelta

from app.config import Settings, get_settings
from app.main import app


def test_health_reports_fixture_mode(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "mode": "fixture",
        "version": "0.1.0",
        "hotels_enabled": True,
    }


def test_health_exposes_hotel_kill_switch(client):
    app.dependency_overrides[get_settings] = lambda: Settings(
        data_mode="fixture", hotel_estimates_enabled=False
    )
    try:
        response = client.get("/api/health")
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.json()["hotels_enabled"] is False


def test_search_returns_complete_fixture_candidates(client, search_payload):
    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "fixture"
    assert body["meta"]["discovery_mode"] == "fixture"
    assert 10 <= len(body["candidates"]) <= 30
    assert body["meta"]["provider_calls"] == 0
    assert body["meta"]["filtered"]["max_flight_duration"] >= 1

    earliest = date.fromisoformat(search_payload["earliest_departure"])
    for candidate in body["candidates"]:
        flight = candidate["flight"]
        if flight is None:
            assert candidate["warnings"]
            continue
        assert flight["origin"] == "MXP"
        assert flight["currency"] == "EUR"
        assert flight["price_basis"] == "round_trip_per_person"
        assert flight["departure_date"] == earliest.isoformat()
        assert flight["return_date"] == (earliest + timedelta(days=3)).isoformat()
        assert flight["duration_minutes"] <= 5 * 60
        assert flight["fetched_at"].endswith("Z") or "+00:00" in flight["fetched_at"]

    assert any(
        "Fixture mode checks the flight portion" in warning
        for warning in body["meta"]["warnings"]
    )


def test_search_filters_long_flights_and_keeps_unknown_flight_data(client, search_payload):
    search_payload["max_flight_hours"] = 2.0

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["filtered"]["max_flight_duration"] > 0
    for candidate in body["candidates"]:
        if candidate["flight"] is not None:
            assert candidate["flight"]["duration_minutes"] <= 120

    kotor = next(c for c in body["candidates"] if c["destination"]["stable_id"] == "kotor-me")
    assert kotor["flight"] is None
    assert any("unknown" in warning for warning in kotor["warnings"])


def test_search_filters_by_continent(client, search_payload):
    search_payload["continent"] = "Asia"

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["candidates"]
    assert all(
        candidate["destination"]["country"] in {"Turkiye", "Georgia"}
        for candidate in body["candidates"]
    )


def test_search_rejects_country_outside_continent(client, search_payload):
    search_payload["continent"] = "Europe"
    search_payload["country"] = "Japan"

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422


def test_search_rejects_unknown_country(client, search_payload):
    search_payload["country"] = "Atlantis"

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422


def test_search_filters_flights_over_budget(client, search_payload):
    search_payload["budget_per_person_eur"] = 80

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["filtered"]["over_budget_flights"] > 0
    for candidate in body["candidates"]:
        flight = candidate["flight"]
        if flight is not None:
            assert flight["price"] is None or flight["price"] <= 80


def test_search_rejects_unsupported_hotel_rating(client, search_payload):
    search_payload["budget_scope"] = "flights_and_lodging"
    search_payload["hotel_preferences"] = {"min_rating": 4.2}

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422


def test_search_rejects_inverted_dates(client, search_payload):
    today = date.today()
    search_payload["earliest_departure"] = (today + timedelta(days=40)).isoformat()
    search_payload["latest_return"] = (today + timedelta(days=30)).isoformat()

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422


def test_search_rejects_duration_that_does_not_fit_window(client, search_payload):
    today = date.today()
    search_payload["earliest_departure"] = (today + timedelta(days=30)).isoformat()
    search_payload["latest_return"] = (today + timedelta(days=40)).isoformat()
    search_payload["duration_min"] = 20
    search_payload["duration_max"] = 30

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422
    assert "duration_min does not fit" in response.text


def test_search_rejects_past_departure(client, search_payload):
    today = date.today()
    search_payload["earliest_departure"] = (today - timedelta(days=1)).isoformat()
    search_payload["latest_return"] = (today + timedelta(days=30)).isoformat()

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422
    assert "past" in response.text


def test_search_rejects_invalid_weights(client, search_payload):
    search_payload["weight_config"] = {
        "budget": 0,
        "climate": 0,
        "interests": 0,
        "logistics": 0,
        "context": 0,
    }

    response = client.post("/api/search", json=search_payload)

    assert response.status_code == 422


def test_live_mode_without_key_fails_explicitly(client, search_payload):
    app.dependency_overrides[get_settings] = lambda: Settings(
        data_mode="live", serpapi_key=None
    )
    try:
        response = client.post("/api/search", json=search_payload)
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 503
    assert "SERPAPI_KEY is not configured" in response.json()["detail"]
