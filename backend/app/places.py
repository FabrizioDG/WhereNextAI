from __future__ import annotations

import json
import unicodedata
from functools import lru_cache

from app.config import FIXTURES_DIR

CONTINENTS = (
    "Africa",
    "Asia",
    "Europe",
    "North America",
    "South America",
    "Oceania",
    "Antarctica",
)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_value = decomposed.encode("ascii", "ignore").decode("ascii")
    return " ".join(ascii_value.casefold().replace("-", " ").split())


@lru_cache
def countries() -> list[dict]:
    raw = json.loads((FIXTURES_DIR / "countries.json").read_text(encoding="utf-8"))
    return [row for row in raw if row.get("continent") in CONTINENTS]


@lru_cache
def _country_index() -> dict[str, dict]:
    index: dict[str, dict] = {}
    for row in countries():
        for label in [row["name"], *row.get("aliases", [])]:
            index[_normalize(label)] = row
    return index


def country_record(value: str | None) -> dict | None:
    if not value:
        return None
    return _country_index().get(_normalize(value))


def canonical_country(value: str | None) -> str | None:
    record = country_record(value)
    return record["name"] if record else None


def continent_for_country(value: str | None) -> str | None:
    record = country_record(value)
    return record["continent"] if record else None


def country_matches(destination_country: str, requested_country: str) -> bool:
    destination = country_record(destination_country)
    requested = country_record(requested_country)
    if destination is None or requested is None:
        return _normalize(destination_country) == _normalize(requested_country)
    return destination["code"] == requested["code"]


def matches_destination_scope(
    destination_country: str,
    *,
    continent: str | None,
    country: str | None,
) -> bool:
    if country and not country_matches(destination_country, country):
        return False
    if continent and continent_for_country(destination_country) != continent:
        return False
    return True


def scope_label(continent: str | None, country: str | None) -> str:
    if country:
        return country
    if continent:
        return continent
    return "anywhere"
