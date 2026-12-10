from __future__ import annotations

import asyncio

import httpx

from app.providers.serpapi import fetch_account_usage
from app.providers.tavily import fetch_usage as fetch_tavily_usage


def test_serpapi_account_usage_reads_this_month_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["api_key"] == "secret"
        return httpx.Response(
            200, json={"this_month_usage": 205, "searches_per_month": 250}
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_account_usage("secret", client=client)

    assert asyncio.run(run()) == (205, 250)


def test_tavily_usage_reads_the_account_plan_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer secret"
        return httpx.Response(
            200,
            json={
                "key": {"usage": 12, "limit": None},
                "account": {"plan_usage": 458, "plan_limit": 1000},
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_tavily_usage("secret", client=client)

    assert asyncio.run(run()) == (458, 1000)
