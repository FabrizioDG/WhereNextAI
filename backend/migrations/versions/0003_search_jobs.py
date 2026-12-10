"""Add search_jobs: background search runs streamed to the browser.

The run outlives the HTTP request that starts it, so its status and latest progress event live
in a row instead of in the request. Rows are pruned after a day; the response itself still goes
to search_history when the run finishes.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SEARCH_JOBS = sa.Table(
    "search_jobs",
    sa.MetaData(),
    sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("user_id", sa.Integer(), nullable=False, index=True),
    sa.Column("status", sa.String(10), nullable=False, index=True),
    sa.Column("created_at", sa.Integer(), nullable=False, index=True),
    sa.Column("updated_at", sa.Integer(), nullable=False),
    sa.Column("request_json", sa.Text(), nullable=False),
    sa.Column("progress_json", sa.Text(), nullable=False),
    sa.Column("response_json", sa.Text(), nullable=True),
    sa.Column("error", sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
)


def upgrade() -> None:
    # checkfirst: the app's `create_all` may have created the table already on a local DB.
    SEARCH_JOBS.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("search_jobs")
