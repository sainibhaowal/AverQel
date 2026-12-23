"""Create workspace_briefing_snapshots table for persisted OpenUI Daily Briefings."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261222_0001"
down_revision = "20261221_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspace_briefing_snapshots",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("openui_code", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("lanes_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("snapshot_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "user_id",
            name="uq_workspace_briefing_snapshots_tenant_user",
        ),
    )
    op.create_index(
        "ix_workspace_briefing_snapshots_tenant_user",
        "workspace_briefing_snapshots",
        ["tenant_id", "user_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_briefing_snapshots_tenant_id",
        "workspace_briefing_snapshots",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_briefing_snapshots_user_id",
        "workspace_briefing_snapshots",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_workspace_briefing_snapshots_user_id",
        table_name="workspace_briefing_snapshots",
    )
    op.drop_index(
        "ix_workspace_briefing_snapshots_tenant_id",
        table_name="workspace_briefing_snapshots",
    )
    op.drop_index(
        "ix_workspace_briefing_snapshots_tenant_user",
        table_name="workspace_briefing_snapshots",
    )
    op.drop_table("workspace_briefing_snapshots")
