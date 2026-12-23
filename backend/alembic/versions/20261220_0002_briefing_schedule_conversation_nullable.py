"""Make conversation_id nullable on deepspace_schedules for briefing schedules.

Revision ID: 20261220_0002
Revises: 20261220_0001
"""

from __future__ import annotations

from alembic import op

revision = "20261220_0002"
down_revision = "20261220_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "deepspace_schedules",
        "conversation_id",
        existing_type=None,
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "deepspace_schedules",
        "conversation_id",
        existing_type=None,
        nullable=False,
    )
