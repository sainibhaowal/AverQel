"""Create agent_skills table for user-installed and built-in-override SKILL.md recipes."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261225_0002"
down_revision = "20261225_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_skills",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=400), nullable=False),
        sa.Column(
            "category",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'general'"),
        ),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "version",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'1.0.0'"),
        ),
        sa.Column(
            "source",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'custom'"),
        ),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("content_md", sa.Text(), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "user_id", "slug", name="uq_agent_skills_owner_slug"),
    )
    op.create_index("ix_agent_skills_tenant_id", "agent_skills", ["tenant_id"])
    op.create_index("ix_agent_skills_user_id", "agent_skills", ["user_id"])
    op.create_index("ix_agent_skills_slug", "agent_skills", ["slug"])


def downgrade() -> None:
    op.drop_index("ix_agent_skills_slug", table_name="agent_skills")
    op.drop_index("ix_agent_skills_user_id", table_name="agent_skills")
    op.drop_index("ix_agent_skills_tenant_id", table_name="agent_skills")
    op.drop_table("agent_skills")
