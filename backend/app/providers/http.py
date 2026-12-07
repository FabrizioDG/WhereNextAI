from __future__ import annotations

import asyncio
from typing import Any

import httpx

MAX_RETRIES = 1


class ProviderError(RuntimeError):
    """An external provider failed or returned an unusable response."""


async def _request_json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 30,
) -> dict[str, Any]:
    """JSON request with one bounded retry for rate limits and transient server errors."""
    last_error: str = "unknown error"
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await client.request(
                method, url, params=params, headers=headers, json=json_body, timeout=timeout
            )
        except httpx.HTTPError as exc:
            last_error = str(exc)
            if attempt < MAX_RETRIES:
                await asyncio.sleep(1)
                continue
            raise ProviderError(f"request failed: {last_error}") from exc

        if response.status_code == 429 or response.status_code >= 500:
            last_error = f"HTTP {response.status_code}"
            if attempt < MAX_RETRIES:
                try:
                    delay = float(response.headers.get("Retry-After", "1"))
                except ValueError:
                    delay = 1
                await asyncio.sleep(min(max(delay, 0.5), 5))
                continue
            raise ProviderError(f"provider unavailable: {last_error}")

        if response.status_code >= 400:
            raise ProviderError(f"HTTP {response.status_code}: {response.text[:200]}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("provider returned non-JSON content") from exc
        if not isinstance(payload, dict):
            raise ProviderError("provider returned an unexpected payload")
        return payload

    raise ProviderError(last_error)


async def get_json(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30,
) -> dict[str, Any]:
    return await _request_json(
        client, "GET", url, params=params, headers=headers, timeout=timeout
    )


async def post_json(
    client: httpx.AsyncClient,
    url: str,
    json_body: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60,
) -> dict[str, Any]:
    return await _request_json(
        client, "POST", url, json_body=json_body, headers=headers, timeout=timeout
    )
