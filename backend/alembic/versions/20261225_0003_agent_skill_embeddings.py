"""Add persisted embedding columns to agent_skills (pgvector-ready).

Revision ID: 20261225_0003
Revises: 20261225_0002
Create Date: 2026-12-25
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261225_0003"
down_revision = "20261225_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_skills",
        sa.Column("embedding_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "agent_skills",
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "agent_skills",
        sa.Column("embedding_updated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_skills", "embedding_updated_at")
    op.drop_column("agent_skills", "embedding_model")
    op.drop_column("agent_skills", "embedding_json")
