"""Add kind column to deepspace_schedules to distinguish briefing schedules.

Revision ID: 20261220_0001
Revises: 20261219_0002_automation_tables
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261220_0001"
down_revision = "20261219_0002_automation_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "deepspace_schedules",
        sa.Column(
            "kind",
            sa.String(length=32),
            nullable=False,
            server_default="deepspace",
        ),
    )
    op.create_index(
        "ix_deepspace_schedules_kind",
        "deepspace_schedules",
        ["kind"],
    )


def downgrade() -> None:
    op.drop_index("ix_deepspace_schedules_kind", table_name="deepspace_schedules")
    op.drop_column("deepspace_schedules", "kind")
