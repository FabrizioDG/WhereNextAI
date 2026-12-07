from __future__ import annotations

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db import normalize_database_url, resolve_database_url
from app.models import orm  # noqa: F401  register every table on Base.metadata
from app.models.base import Base

NEON_URL = "user:pass@ep-xxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require"


@pytest.mark.parametrize("scheme", ["postgres://", "postgresql://"])
def test_libpq_urls_get_the_psycopg3_driver(scheme):
    assert resolve_database_url(f"{scheme}{NEON_URL}") == f"postgresql+psycopg://{NEON_URL}"


def test_an_already_normalized_url_is_untouched():
    url = f"postgresql+psycopg://{NEON_URL}"
    assert normalize_database_url(url) == url
    assert resolve_database_url(url) == url


def test_the_schema_compiles_for_postgres():
    dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=dialect)).strip()
        assert ddl.startswith("CREATE TABLE"), ddl[:80]
