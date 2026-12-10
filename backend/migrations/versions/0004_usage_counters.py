"""Add usage_counters: provider usage survives a redeploy instead of living on ephemeral disk.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

USAGE_COUNTERS = sa.Table(
    "usage_counters",
    sa.MetaData(),
    sa.Column("provider", sa.String(40), primary_key=True),
    sa.Column("period", sa.String(10), nullable=False),
    sa.Column("used", sa.Integer(), nullable=False),
    sa.Column("updated_at", sa.Integer(), nullable=False),
)


def upgrade() -> None:
    # checkfirst: the app's `create_all` may have created the table already on a local DB.
    USAGE_COUNTERS.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("usage_counters")
