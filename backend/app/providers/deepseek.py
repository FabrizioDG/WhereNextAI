from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import httpx

from app.models.schemas import UsageBalance
from app.providers.http import ProviderError, get_json, post_json


class DeepSeekJSON:
    """DeepSeek chat completion restricted to a single JSON object response."""

    name = "deepseek_chat"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str,
        model: str,
        client: httpx.AsyncClient,
        max_calls: int,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = client
        self._max_calls = max(0, max_calls)
        self.calls = 0
        self.tokens = 0

    async def extract_json(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int = 2000,
    ) -> tuple[dict[str, Any], int]:
        """Return the parsed object and the tokens used by this call.

        `max_tokens` is only a ceiling: unused budget is not billed. It is kept generous so a
        long answer is never truncated into invalid JSON.
        """
        if self.calls >= self._max_calls:
            raise ProviderError("DeepSeek per-run call cap reached")
        self.calls += 1
        payload = await post_json(
            self._client,
            f"{self._base_url}/chat/completions",
            {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0,
                "max_tokens": max_tokens,
                # Extraction is a mechanical task: thinking only burns the token budget.
                "thinking": {"type": "disabled"},
                "response_format": {"type": "json_object"},
            },
            headers={"Authorization": f"Bearer {self._api_key}"},
            timeout=90,
        )
        usage = payload.get("usage")
        tokens = int(usage.get("total_tokens") or 0) if isinstance(usage, dict) else 0
        self.tokens += tokens

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("DeepSeek returned no choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("DeepSeek returned an empty answer")

        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
        try:
            parsed = json.loads(text.strip())
        except json.JSONDecodeError as exc:
            raise ProviderError("DeepSeek did not return valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ProviderError("DeepSeek returned a non-object JSON payload")
        return parsed, tokens


async def fetch_balance(api_key: str, base_url: str) -> UsageBalance | None:
    """Official DeepSeek billing endpoint: balance only, never usage or total spend."""
    async with httpx.AsyncClient() as client:
        payload = await get_json(
            client,
            f"{base_url.rstrip('/')}/user/balance",
            {},
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=5,
        )
    infos = payload.get("balance_infos")
    if not isinstance(infos, list) or not infos:
        return None
    raw = next(
        (
            item
            for item in infos
            if isinstance(item, dict) and item.get("currency") == "USD"
        ),
        next((item for item in infos if isinstance(item, dict)), None),
    )
    if raw is None:
        return None
    try:
        total = float(raw.get("total_balance"))
        granted = (
            float(raw["granted_balance"])
            if raw.get("granted_balance") is not None
            else None
        )
        topped_up = (
            float(raw["topped_up_balance"])
            if raw.get("topped_up_balance") is not None
            else None
        )
    except (TypeError, ValueError):
        return None
    return UsageBalance(
        currency=str(raw.get("currency") or "USD"),
        total=total,
        granted=granted,
        topped_up=topped_up,
        is_available=bool(payload.get("is_available")),
        fetched_at=datetime.now(UTC),
    )
