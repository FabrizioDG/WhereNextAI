"""Baseline schema: every table the app created with `Base.metadata.create_all` before Alembic.

The app still calls `create_all` on startup, so an existing local database already contains
these tables. Every statement therefore uses `checkfirst=True`: `alembic upgrade head` is safe
on a fresh database (it creates everything) and on a populated one (it records the revision and
skips the existing tables). This file is a frozen snapshot of the schema as of 2026-12-07; later
changes belong in new revisions, not here.

Revision ID: 0001
Revises:
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _tables() -> dict[str, sa.Table]:
    """Table definitions frozen at the revision date, not imported from the live models."""
    metadata = sa.MetaData()
    cache_entries = sa.Table(
        "cache_entries",
        metadata,
        sa.Column("key", sa.String(200), primary_key=True),
        sa.Column("provider", sa.String(60), nullable=False, index=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False, index=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
    )
    users = sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True, index=True),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_admin", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("last_login_at", sa.Integer(), nullable=True),
    )
    auth_sessions = sa.Table(
        "auth_sessions",
        metadata,
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False, index=True),
    )
    search_history = sa.Table(
        "search_history",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.Integer(), nullable=False, index=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("request_json", sa.Text(), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("candidate_count", sa.Integer(), nullable=False),
        sa.Column("shortlisted_count", sa.Integer(), nullable=False),
    )
    destination_costs = sa.Table(
        "destination_costs",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stable_id", sa.String(120), nullable=False, index=True),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.Integer(), nullable=False, index=True),
        sa.UniqueConstraint("stable_id", "month", name="uq_destination_cost_month"),
    )
    return {
        "cache_entries": cache_entries,
        "users": users,
        "auth_sessions": auth_sessions,
        "search_history": search_history,
        "destination_costs": destination_costs,
    }


def upgrade() -> None:
    bind = op.get_bind()
    # Order matters for fresh databases: referenced tables first.
    for name in ("users", "cache_entries", "auth_sessions", "search_history", "destination_costs"):
        _tables()[name].create(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for name in ("search_history", "auth_sessions", "users", "destination_costs", "cache_entries"):
        _tables()[name].drop(bind, checkfirst=True)
