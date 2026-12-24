"""Create browser worker approval and session tables with owner-only RLS.

Revision ID: 20261221_0001
Revises: 20261220_0002
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261221_0001"
down_revision = "20261220_0002"
branch_labels = None
depends_on = None


def _enable_owner_rls(table_name: str) -> None:
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY {table_name}_owner_only ON {table_name}
        USING (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        WITH CHECK (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        """)


def _disable_owner_rls(table_name: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS {table_name}_owner_only ON {table_name}")
    op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")


def upgrade() -> None:
    op.create_table(
        "browser_site_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("site", sa.String(length=253), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False, server_default="approved"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "site", name="uq_browser_site_approvals_owner_site"
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'denied')",
            name="ck_browser_site_approvals_decision",
        ),
    )
    op.create_index("ix_browser_site_approvals_tenant_id", "browser_site_approvals", ["tenant_id"])
    op.create_index("ix_browser_site_approvals_user_id", "browser_site_approvals", ["user_id"])
    op.create_index("ix_browser_site_approvals_site", "browser_site_approvals", ["site"])

    op.create_table(
        "browser_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product", sa.String(length=20), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("site", sa.String(length=253), nullable=True),
        sa.Column("worker_session_id", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("tool_input", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('browser_site', 'browser_handoff')", name="ck_browser_approvals_kind"
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'denied', 'expired', 'cancelled')",
            name="ck_browser_approvals_status",
        ),
        sa.CheckConstraint(
            "product IN ('deepspace', 'aevora')", name="ck_browser_approvals_product"
        ),
    )
    op.create_index("ix_browser_approvals_tenant_id", "browser_approvals", ["tenant_id"])
    op.create_index("ix_browser_approvals_user_id", "browser_approvals", ["user_id"])
    op.create_index("ix_browser_approvals_product", "browser_approvals", ["product"])
    op.create_index(
        "ix_browser_approvals_conversation_id", "browser_approvals", ["conversation_id"]
    )
    op.create_index("ix_browser_approvals_site", "browser_approvals", ["site"])
    op.create_index("ix_browser_approvals_status", "browser_approvals", ["status"])
    op.create_index(
        "ix_browser_approvals_owner_status", "browser_approvals", ["tenant_id", "user_id", "status"]
    )

    op.create_table(
        "browser_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product", sa.String(length=20), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("worker_session_id", sa.String(length=80), nullable=False, unique=True),
        sa.Column("site", sa.String(length=253), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "product IN ('deepspace', 'aevora')", name="ck_browser_sessions_product"
        ),
        sa.CheckConstraint(
            "status IN ('active', 'closed', 'expired')", name="ck_browser_sessions_status"
        ),
    )
    op.create_index("ix_browser_sessions_tenant_id", "browser_sessions", ["tenant_id"])
    op.create_index("ix_browser_sessions_user_id", "browser_sessions", ["user_id"])
    op.create_index("ix_browser_sessions_product", "browser_sessions", ["product"])
    op.create_index("ix_browser_sessions_conversation_id", "browser_sessions", ["conversation_id"])
    op.create_index(
        "ix_browser_sessions_worker_session_id", "browser_sessions", ["worker_session_id"]
    )
    op.create_index("ix_browser_sessions_status", "browser_sessions", ["status"])
    op.create_index("ix_browser_sessions_expires_at", "browser_sessions", ["expires_at"])
    op.create_index(
        "ix_browser_sessions_owner_conversation",
        "browser_sessions",
        ["tenant_id", "user_id", "conversation_id"],
    )

    for table in ("browser_site_approvals", "browser_approvals", "browser_sessions"):
        _enable_owner_rls(table)

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE browser_site_approvals TO aks_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE browser_approvals TO aks_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE browser_sessions TO aks_app")


def downgrade() -> None:
    for table in ("browser_sessions", "browser_approvals", "browser_site_approvals"):
        _disable_owner_rls(table)
    op.drop_table("browser_sessions")
    op.drop_table("browser_approvals")
    op.drop_table("browser_site_approvals")
