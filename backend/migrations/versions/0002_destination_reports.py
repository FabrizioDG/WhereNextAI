"""Add destination_reports: per-destination Tavily research, keyed by travel period.

Activities and events are date-bound, so the row is scoped to destination + travel year + month
and carries a prompt version. Same rationale as destination_costs: research is paid for once and
reused while fresh.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

DESTINATION_REPORTS = sa.Table(
    "destination_reports",
    sa.MetaData(),
    sa.Column("id", sa.Integer(), primary_key=True),
    sa.Column("stable_id", sa.String(120), nullable=False, index=True),
    sa.Column("travel_year", sa.Integer(), nullable=False),
    sa.Column("month", sa.Integer(), nullable=False),
    sa.Column("version", sa.Integer(), nullable=False),
    sa.Column("payload_json", sa.Text(), nullable=False),
    sa.Column("fetched_at", sa.Integer(), nullable=False, index=True),
    sa.UniqueConstraint(
        "stable_id", "travel_year", "month", name="uq_destination_report_period"
    ),
)


def upgrade() -> None:
    # checkfirst: the app's `create_all` may have created the table already on a local DB.
    DESTINATION_REPORTS.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("destination_reports")
