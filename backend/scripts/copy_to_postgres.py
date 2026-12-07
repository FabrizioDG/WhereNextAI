"""Copy the local SQLite database into a Postgres database (Neon) once.

Interactive use, hidden input so the password stays out of the shell history and the chat:

    cd backend
    python -m scripts.copy_to_postgres

Non-interactive use (CI, or a value already exported):

    NEON_DATABASE_URL="postgresql://..." python -m scripts.copy_to_postgres

The source is $DATABASE_URL, or the app default (`<repo>/data/wherenext.db`). The target schema is
created when missing. Rows whose primary key or unique value already exists on the target are
kept, so the script is safe to re-run, and the Postgres id sequences are moved past the copied ids
afterwards. The source database is only read.
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, Integer, Table, create_engine, func, select, text
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import normalize_database_url, resolve_database_url
from app.models import orm  # noqa: F401  register every table on Base.metadata
from app.models.base import Base


def copy_all(source_url: str, target_url: str) -> dict[str, tuple[int, int]]:
    """Copy every table in foreign-key order and report (rows read, rows in target)."""
    source = create_engine(resolve_database_url(source_url))
    resolved_target = normalize_database_url(target_url)
    target_kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if resolved_target.startswith("postgresql+psycopg"):
        # Works with Neon's pooled endpoint too: PgBouncer is transaction mode.
        target_kwargs["connect_args"] = {"prepare_threshold": None}
    target = create_engine(resolved_target, **target_kwargs)
    try:
        Base.metadata.create_all(target)
        counts: dict[str, tuple[int, int]] = {}
        for table in Base.metadata.sorted_tables:
            with source.connect() as connection:
                rows: list[dict[str, Any]] = [
                    dict(row) for row in connection.execute(select(table)).mappings()
                ]
            if rows:
                _insert_ignoring_duplicates(target, table, rows)
            with target.connect() as connection:
                stored = connection.scalar(select(func.count()).select_from(table))
            counts[table.name] = (len(rows), int(stored or 0))
        _reset_id_sequences(target)
        return counts
    finally:
        source.dispose()
        target.dispose()


def _insert_ignoring_duplicates(engine: Engine, table: Table, rows: list[dict[str, Any]]) -> None:
    if engine.dialect.name == "postgresql":
        statement = postgres_insert(table).on_conflict_do_nothing()
    elif engine.dialect.name == "sqlite":
        statement = sqlite_insert(table).on_conflict_do_nothing()
    else:  # pragma: no cover - only sqlite and postgres are documented targets
        statement = table.insert()
    with engine.begin() as connection:
        connection.execute(statement, rows)


def _reset_id_sequences(engine: Engine) -> None:
    """Copied explicit ids leave Postgres sequences behind: move them forward."""
    if engine.dialect.name != "postgresql":
        return
    for table in Base.metadata.sorted_tables:
        columns = list(table.primary_key.columns)
        if len(columns) != 1 or columns[0].name != "id":
            continue
        if not isinstance(columns[0].type, Integer):
            continue
        statement = text(
            f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'),"
            f" COALESCE((SELECT MAX(id) FROM {table.name}), 1),"
            f" (SELECT MAX(id) IS NOT NULL FROM {table.name}))"
        )
        with engine.begin() as connection:
            connection.execute(statement)


def _read_target_url() -> str | None:
    value = os.environ.get("NEON_DATABASE_URL")
    if value:
        return value.strip().strip("'\"")
    print("Paste the Neon connection string (input hidden, direct endpoint recommended):")
    try:
        return getpass.getpass("> ").strip().strip("'\"") or None
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def main() -> int:
    target_url = _read_target_url()
    if not target_url:
        print("No connection string given; nothing to do.", file=sys.stderr)
        return 2
    if not target_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        print("That does not look like a Postgres URL.", file=sys.stderr)
        return 2

    source_url = os.environ.get("DATABASE_URL") or get_settings().database_url
    resolved_source = resolve_database_url(source_url)
    resolved_target = normalize_database_url(target_url)
    if resolved_source == resolved_target:
        print("Source and target are the same database; nothing to copy.", file=sys.stderr)
        return 2

    source_path = make_url(resolved_source).database
    if resolved_source.startswith("sqlite") and source_path and not Path(source_path).exists():
        print(f"Source database not found: {source_path}", file=sys.stderr)
        return 2

    endpoint = "pooled" if "-pooler" in (make_url(resolved_target).host or "") else "direct"
    print(f"Copying {Path(source_path).name if source_path else resolved_source} -> {endpoint} "
          f"endpoint {make_url(resolved_target).host}\n")

    try:
        counts = copy_all(source_url, target_url)
    except SQLAlchemyError as error:
        print(f"Database error ({error.__class__.__name__}): {error}", file=sys.stderr)
        return 1

    print(f"{'table':26}{'read':>6}{'target':>8}")
    for name, (read, stored) in counts.items():
        print(f"{name:26}{read:>6}{stored:>8}")
    print("\nDone. Restart the backend so it reads from the target database.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
