from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Protocol


class CacheBackend(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...

    def set(
        self,
        key: str,
        value: dict[str, Any],
        ttl_seconds: int,
        provider: str = "generic",
    ) -> None: ...


class TTLCache:
    """In-process TTL cache used by tests and as a fallback when no SQLite cache is provided."""

    def __init__(self, ttl_seconds: float, max_entries: int = 512) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._data: dict[str, tuple[float, dict[str, Any]]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires_at, value = item
        if expires_at < time.monotonic():
            self._data.pop(key, None)
            return None
        return value

    def set(
        self,
        key: str,
        value: dict[str, Any],
        ttl_seconds: int | None = None,
        provider: str = "memory",
    ) -> None:
        if len(self._data) >= self._max_entries:
            now = time.monotonic()
            self._data = {k: v for k, v in self._data.items() if v[0] >= now}
            if len(self._data) >= self._max_entries:
                self._data.pop(next(iter(self._data)))
        ttl = self._ttl if ttl_seconds is None else ttl_seconds
        self._data[key] = (time.monotonic() + ttl, value)

    def clear(self) -> None:
        self._data.clear()


def cache_key(namespace: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{namespace}:{digest}"
