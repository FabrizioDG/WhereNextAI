from __future__ import annotations

import json
import time
from functools import lru_cache
from typing import Any

from sqlalchemy import Integer, String, Text, create_engine, delete, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import PROJECT_ROOT, get_settings


class Base(DeclarativeBase):
    pass


class CacheEntry(Base):
    __tablename__ = "cache_entries"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    provider: Mapped[str] = mapped_column(String(60), index=True)
    value: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[int] = mapped_column(Integer)


def resolve_database_url(url: str) -> str:
    """Resolve relative SQLite paths against the project root, not the process cwd."""
    prefix = "sqlite:///./"
    if url.startswith(prefix):
        path = PROJECT_ROOT / url[len(prefix) :]
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.as_posix()}"
    return url


@lru_cache
def get_engine():
    url = resolve_database_url(get_settings().database_url)
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
    )
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(get_engine())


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
