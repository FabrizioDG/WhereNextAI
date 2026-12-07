from __future__ import annotations

import asyncio
import json
from datetime import date

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, SQLiteCache
from app.models.schemas import Destination, HotelPreferences
from app.providers.cache import TTLCache
from app.providers.openmeteo import OpenMeteoClimateProvider
from app.providers.serpapi_flights import SerpApiFlightsProvider


def memory_cache() -> SQLiteCache:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return SQLiteCache(sessionmaker(bind=engine, expire_on_commit=False))


def test_sqlite_cache_roundtrip_and_expiry():
    cache = memory_cache()

    cache.set("key", {"value": 42}, ttl_seconds=60, provider="test")
    assert cache.get("key") == {"value": 42}

    cache.set("expired", {"value": 1}, ttl_seconds=-1, provider="test")
    assert cache.get("expired") is None


def test_climate_cache_survives_provider_recreation():
    payload = {
        "daily": {
            "temperature_2m_max": [10, 20],
            "temperature_2m_min": [0, 10],
            "precipitation_sum": [0, 2],
            "wind_speed_10m_max": [30, 50],
        }
    }
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=payload)

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            cache = memory_cache()
            first = OpenMeteoClimateProvider(client=client, cache=cache)
            summary = await first.summary(lat=38.72, lon=-9.14, month=1, years=(2023, 2024, 2025))
            second = OpenMeteoClimateProvider(client=client, cache=cache)
            cached_summary = await second.summary(
                lat=38.72, lon=-9.14, month=1, years=(2023, 2024, 2025)
            )
            return first, second, summary, cached_summary

    first, second, summary, cached_summary = asyncio.run(run())

    assert first.calls == 3
    assert second.calls == 0
    assert calls == 3
    assert summary.model_dump() == cached_summary.model_dump()


def test_flights_confirmation_uses_cache_and_converts_party_total():
    payload = {
        "best_flights": [
            {
                "price": 308,
                "flights": [
                    {
                        "departure_airport": {"id": "MXP"},
                        "arrival_airport": {"id": "ATH"},
                        "duration": 145,
                        "airline": "SKY express",
                    }
                ],
            }
        ],
        "other_flights": [],
        "search_metadata": {
            "google_flights_url": "https://www.google.com/travel/flights?demo=1",
        },
    }
    destination = Destination(
        stable_id="athens-ath",
        name="Athens",
        country="Greece",
        airport="ATH",
        lat=37.98,
        lon=23.72,
        interests=["food"],
    )

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            cache = TTLCache(ttl_seconds=60)
            first = SerpApiFlightsProvider("key", client=client, cache=cache)
            offer = await first.confirm(
                origins=["MXP"],
                destination=destination,
                departure_date=date(2027, 1, 18),
                return_date=date(2027, 1, 25),
                travelers=2,
            )
            second = SerpApiFlightsProvider("key", client=client, cache=cache)
            await second.confirm(
                origins=["MXP"],
                destination=destination,
                departure_date=date(2027, 1, 18),
                return_date=date(2027, 1, 25),
                travelers=2,
            )
            return first, second, offer

    first, second, offer = asyncio.run(run())

    assert offer is not None
    assert offer.price == 154.0
    assert offer.party_size == 2
    assert offer.price_basis == "round_trip_per_person"
    assert offer.provider == "serpapi_google_flights"
    assert offer.duration_minutes == 145
    assert offer.stops == 0
    assert offer.source_url == "https://www.google.com/travel/flights?demo=1"
    assert first.calls == 1
    assert second.calls == 0


def test_flights_without_options_returns_none():
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"best_flights": [], "other_flights": []})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            provider = SerpApiFlightsProvider("key", client=client, cache=TTLCache(ttl_seconds=60))
            return await provider.confirm(
                origins=["MXP"],
                destination=Destination(
                    stable_id="x-x",
                    name="X",
                    country="Y",
                    airport="XYZ",
                    lat=1,
                    lon=2,
                ),
                departure_date=date(2027, 1, 18),
                return_date=date(2027, 1, 25),
                travelers=2,
            )

    assert asyncio.run(run()) is None


def test_flights_returns_cheapest_direct_alternative():
    payload = {
        "best_flights": [
            {
                "price": 308,
                "flights": [
                    {
                        "duration": 90,
                        "departure_airport": {"id": "MXP"},
                        "arrival_airport": {"id": "FRA"},
                    },
                    {
                        "duration": 120,
                        "departure_airport": {"id": "FRA"},
                        "arrival_airport": {"id": "ATH"},
                    },
                ],
            },
            {
                "price": 400,
                "flights": [
                    {
                        "duration": 145,
                        "departure_airport": {"id": "MXP"},
                        "arrival_airport": {"id": "ATH"},
                    }
                ],
            },
        ],
        "other_flights": [],
    }

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            provider = SerpApiFlightsProvider("key", client=client, cache=TTLCache(ttl_seconds=60))
            return await provider.confirm_options(
                origins=["MXP"],
                destination=Destination(
                    stable_id="athens-ath",
                    name="Athens",
                    country="Greece",
                    airport="ATH",
                    lat=37.98,
                    lon=23.72,
                ),
                departure_date=date(2027, 1, 18),
                return_date=date(2027, 1, 25),
                travelers=2,
            )

    cheapest, alternative = asyncio.run(run())

    assert cheapest is not None and cheapest.price == 154
    assert cheapest.stops == 1
    assert alternative is not None
    assert alternative.price == 200
    assert alternative.stops == 0
    assert any("cheapest direct" in limitation for limitation in alternative.limitations)


def test_hotels_prefers_hotel_over_cheaper_rental():
    payload = json.loads(
        """
        {
          "properties": [
            {
              "name": "Cheap Rental",
              "type": "vacation rental",
              "total_rate": {"extracted_lowest": 400},
              "rate_per_night": {"extracted_lowest": 57},
              "prices": [{"source": "Booking.com"}],
              "link": "https://example.com/rental"
            },
            {
              "name": "Hotel Example",
              "type": "hotel",
              "total_rate": {"extracted_lowest": 700},
              "rate_per_night": {"extracted_lowest": 100},
              "prices": [{"source": "Official site"}],
              "link": "https://example.com/hotel"
            }
          ]
        }
        """
    )
    destination = Destination(
        stable_id="athens-ath",
        name="Athens",
        country="Greece",
        airport="ATH",
        lat=37.98,
        lon=23.72,
    )

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            from app.providers.serpapi_hotels import SerpApiHotelsProvider

            provider = SerpApiHotelsProvider("key", client=client, cache=TTLCache(ttl_seconds=60))
            return await provider.estimate(
                destination=destination,
                check_in=date(2027, 1, 18),
                check_out=date(2027, 1, 25),
                travelers=2,
                nights=7,
            )

    quote = asyncio.run(run())

    assert quote is not None
    assert quote.property_name == "Hotel Example"
    assert quote.total == 700.0
    assert quote.nightly == 100.0
    assert quote.currency == "EUR"
    assert quote.source_label == "Official site"


def test_hotels_forwards_rating_and_free_cancellation_filters():
    captured: dict[str, str] = {}
    payload = {
        "properties": [
            {
                "name": "Hotel Example",
                "type": "hotel",
                "overall_rating": 4.6,
                "total_rate": {"extracted_lowest": 700},
                "rate_per_night": {"extracted_lowest": 100},
                "prices": [{"source": "Official site"}],
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(dict(request.url.params))
        return httpx.Response(200, json=payload)

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            from app.providers.serpapi_hotels import SerpApiHotelsProvider

            provider = SerpApiHotelsProvider("key", client=client, cache=TTLCache(ttl_seconds=60))
            return await provider.estimate(
                destination=Destination(
                    stable_id="athens-ath",
                    name="Athens",
                    country="Greece",
                    airport="ATH",
                    lat=37.98,
                    lon=23.72,
                ),
                check_in=date(2027, 1, 18),
                check_out=date(2027, 1, 25),
                travelers=2,
                nights=7,
                preferences=HotelPreferences(min_rating=4.5, free_cancellation=True),
            )

    quote = asyncio.run(run())

    assert quote is not None
    assert captured["rating"] == "9"  # 4.5+ maps to Google Hotels rating=9
    assert captured["free_cancellation"] == "true"
    assert "rating 4.5+" in quote.limitations[-1]


def test_hotels_excludes_rentals_by_default():
    payload = {
        "properties": [
            {
                "name": "Only Rental",
                "type": "vacation rental",
                "total_rate": {"extracted_lowest": 400},
                "rate_per_night": {"extracted_lowest": 57},
            }
        ]
    }

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            from app.providers.serpapi_hotels import SerpApiHotelsProvider

            provider = SerpApiHotelsProvider("key", client=client, cache=TTLCache(ttl_seconds=60))
            return await provider.estimate(
                destination=Destination(
                    stable_id="athens-ath",
                    name="Athens",
                    country="Greece",
                    airport="ATH",
                    lat=37.98,
                    lon=23.72,
                ),
                check_in=date(2027, 1, 18),
                check_out=date(2027, 1, 25),
                travelers=2,
                nights=7,
            )

    assert asyncio.run(run()) is None
