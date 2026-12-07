from __future__ import annotations

import json
import time
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import Integer, String, Text, create_engine, delete, event
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from app.config import PROJECT_ROOT, get_settings
from app.models.base import Base


class CacheEntry(Base):
    __tablename__ = "cache_entries"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    provider: Mapped[str] = mapped_column(String(60), index=True)
    value: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[int] = mapped_column(Integer)


POSTGRES_SCHEMES = ("postgres://", "postgresql://")


def normalize_database_url(url: str) -> str:
    """Neon and Render hand out libpq URLs; SQLAlchemy needs the psycopg 3 driver named."""
    for scheme in POSTGRES_SCHEMES:
        if url.startswith(scheme):
            return f"postgresql+psycopg://{url[len(scheme) :]}"
    return url


def resolve_database_url(url: str | None) -> str:
    """Resolve relative SQLite paths against the project root, not the process cwd."""
    if url is None:
        directory = get_settings().data_dir
        directory.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(directory / 'wherenext.db').as_posix()}"
    prefix = "sqlite:///./"
    if url.startswith(prefix):
        path = PROJECT_ROOT / url[len(prefix) :]
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.as_posix()}"
    return normalize_database_url(url)


@lru_cache
def get_engine():
    url = resolve_database_url(get_settings().database_url)
    connect_args: dict[str, object] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    if url.startswith("postgresql+psycopg"):
        # Neon's pooler runs PgBouncer in transaction mode: no session-level prepared
        # statements, so psycopg must not prepare after N executions.
        connect_args["prepare_threshold"] = None
    engine = create_engine(
        url,
        connect_args=connect_args,
        # Neon suspends idle computes and drops their connections; check before use.
        pool_pre_ping=True,
    )
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            # SQLite ignores foreign keys unless asked; user deletion must cascade.
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def init_db() -> None:
    # Imported for side effects: registering the auth and history tables on Base.metadata.
    from app.models import orm  # noqa: F401

    Base.metadata.create_all(get_engine())


def get_db() -> Iterator[Session]:
    """FastAPI dependency that closes the session after each request."""
    with get_session_factory()() as session:
        yield session


class SQLiteCache:
    """Persistent TTL cache. Historical climate and provider responses survive restarts."""

    def __init__(self, session_factory: sessionmaker[Session] | None = None) -> None:
        self._sessions = session_factory or get_session_factory()

    def get(self, key: str) -> dict[str, Any] | None:
        now = int(time.time())
        with self._sessions() as session:
            entry = session.get(CacheEntry, key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                session.delete(entry)
                session.commit()
                return None
            try:
                return json.loads(entry.value)
            except json.JSONDecodeError:
                return None

    def set(
        self,
        key: str,
        value: dict[str, Any],
        ttl_seconds: int,
        provider: str = "generic",
    ) -> None:
        now = int(time.time())
        with self._sessions() as session:
            session.execute(delete(CacheEntry).where(CacheEntry.expires_at <= now))
            entry = session.get(CacheEntry, key)
            payload = json.dumps(value, default=str)
            if entry is None:
                session.add(
                    CacheEntry(
                        key=key,
                        provider=provider,
                        value=payload,
                        expires_at=now + ttl_seconds,
                        created_at=now,
                    )
                )
            else:
                entry.provider = provider
                entry.value = payload
                entry.expires_at = now + ttl_seconds
            session.commit()


@lru_cache
def get_cache() -> SQLiteCache:
    init_db()
    return SQLiteCache()
