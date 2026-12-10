"""Add workspace_todos, workspace_personas, and workspace_pins tables.

Revision ID: 20261208_0001
Revises: 20261206_0001
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261208_0001"
down_revision = "20261206_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspace_todos",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("project", sa.String(length=120), nullable=True),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("subtasks_json", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="manual"),
        sa.Column("source_ref", sa.String(length=255), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspace_todos_tenant_id", "workspace_todos", ["tenant_id"])
    op.create_index("ix_workspace_todos_user_id", "workspace_todos", ["user_id"])
    op.create_index("ix_workspace_todos_status", "workspace_todos", ["status"])
    op.create_index("ix_workspace_todos_project", "workspace_todos", ["project"])
    op.create_index("ix_workspace_todos_due_at", "workspace_todos", ["due_at"])
    op.create_index(
        "ix_workspace_todos_tenant_user_status",
        "workspace_todos",
        ["tenant_id", "user_id", "status"],
    )

    op.create_table(
        "workspace_personas",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False, server_default="persona"),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("system_instructions", sa.Text(), nullable=False),
        sa.Column("steps_json", sa.JSON(), nullable=False),
        sa.Column("default_mode", sa.String(length=24), nullable=False, server_default="both"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspace_personas_tenant_id", "workspace_personas", ["tenant_id"])
    op.create_index("ix_workspace_personas_user_id", "workspace_personas", ["user_id"])
    op.create_index("ix_workspace_personas_kind", "workspace_personas", ["kind"])
    op.create_index(
        "ix_workspace_personas_tenant_user_kind",
        "workspace_personas",
        ["tenant_id", "user_id", "kind"],
    )

    op.create_table(
        "workspace_pins",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column(
            "source_surface", sa.String(length=32), nullable=False, server_default="deepspace"
        ),
        sa.Column("conversation_id", sa.String(length=120), nullable=True),
        sa.Column("message_id", sa.String(length=120), nullable=True),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspace_pins_tenant_id", "workspace_pins", ["tenant_id"])
    op.create_index("ix_workspace_pins_user_id", "workspace_pins", ["user_id"])
    op.create_index("ix_workspace_pins_conversation_id", "workspace_pins", ["conversation_id"])
    op.create_index("ix_workspace_pins_message_id", "workspace_pins", ["message_id"])
    op.create_index(
        "ix_workspace_pins_tenant_user_created",
        "workspace_pins",
        ["tenant_id", "user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("workspace_pins")
    op.drop_table("workspace_personas")
    op.drop_table("workspace_todos")
