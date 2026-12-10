from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class User(Base):
    """A local account. Passwords are stored as scrypt hashes, never in plain text."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Disabling a user keeps their search history but blocks new logins immediately.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(Integer)
    last_login_at: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AuthSession(Base):
    """Server-side session. Only the SHA-256 hash of the cookie token is stored."""

    __tablename__ = "auth_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer, index=True)


class SearchRecord(Base):
    """An immutable snapshot of one search: the request and the rendered response."""

    __tablename__ = "search_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(200))
    request_json: Mapped[str] = mapped_column(Text)
    response_json: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10))
    candidate_count: Mapped[int] = mapped_column(Integer)
    shortlisted_count: Mapped[int] = mapped_column(Integer)


class DestinationCost(Base):
    """Researched cost-of-living ranges, reused instead of paying for Tavily again."""

    __tablename__ = "destination_costs"
    __table_args__ = (
        UniqueConstraint("stable_id", "month", name="uq_destination_cost_month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stable_id: Mapped[str] = mapped_column(String(120), index=True)
    month: Mapped[int] = mapped_column(Integer)
    # Bumped when the extraction prompt or schema changes, so old rows are ignored.
    version: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[int] = mapped_column(Integer, index=True)


class DestinationReportRow(Base):
    """Per-destination research (activities, events, interest fit), reused across searches.

    Keyed by travel year as well as month because events and seasonality are date-bound: an
    August 2027 report must not be served for August 2028.
    """

    __tablename__ = "destination_reports"
    __table_args__ = (
        UniqueConstraint(
            "stable_id", "travel_year", "month", name="uq_destination_report_period"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stable_id: Mapped[str] = mapped_column(String(120), index=True)
    travel_year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    # Bumped when the research prompt or the stored payload shape changes.
    version: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[int] = mapped_column(Integer, index=True)


class UsageCounter(Base):
    """Provider usage for the current period, persisted so it survives restarts.

    One row per provider. `period` is `YYYY-MM` for monthly caps and `YYYY-MM-DD` for daily
    ones: a new period simply replaces the row, which is why no history is kept.
    """

    __tablename__ = "usage_counters"

    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    period: Mapped[str] = mapped_column(String(10))
    used: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[int] = mapped_column(Integer)


class SearchJob(Base):
    """A search running in the background so a long run never looks like a failed request.

    Rows are keyed by an unguessable id, scoped to the owner, and kept for a day: the SSE
    stream and the polling fallback both read from here when the in-process channel is gone
    (server restart, or a second worker).
    """

    __tablename__ = "search_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # queued | running | done | failed
    status: Mapped[str] = mapped_column(String(10), index=True)
    created_at: Mapped[int] = mapped_column(Integer, index=True)
    updated_at: Mapped[int] = mapped_column(Integer)
    request_json: Mapped[str] = mapped_column(Text)
    # Latest progress event, so a reconnect can render the current stage immediately.
    progress_json: Mapped[str] = mapped_column(Text, default="{}")
    response_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
