"""Add global automation tables: automations, automation_runs, composio_webhook_subscriptions, automation_webhook_events.

Revision ID: 20261219_0002_automation_tables
Revises: 20261219_0001_merge_heads
Create Date: 2026-12-19 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261219_0002_automation_tables"
down_revision = "20261219_0001_merge_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "automations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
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
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "trigger_kind",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'time'"),
        ),
        sa.Column(
            "cadence",
            sa.String(length=20),
            nullable=True,
        ),
        sa.Column(
            "interval_seconds",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "timezone",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column(
            "run_time",
            sa.String(length=8),
            nullable=True,
        ),
        sa.Column(
            "weekday",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "target_product",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'query'"),
        ),
        sa.Column("target_prompt", sa.Text(), nullable=True),
        sa.Column(
            "target_conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column(
            "confirmation_state",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'none'"),
        ),
        sa.Column(
            "confirmed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["target_conversation_id"],
            ["conversations.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "trigger_kind IN ('time', 'event')",
            name="ck_automations_trigger_kind",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'pending_confirmation', 'deleted')",
            name="ck_automations_status",
        ),
        sa.CheckConstraint(
            "confirmation_state IN ('none', 'pending_confirmation', 'confirmed')",
            name="ck_automations_confirmation_state",
        ),
        sa.CheckConstraint(
            "target_product IN ('query', 'deepspace', 'aevora')",
            name="ck_automations_target_product",
        ),
    )
    op.create_index("ix_automations_tenant_id", "automations", ["tenant_id"])
    op.create_index("ix_automations_user_id", "automations", ["user_id"])
    op.create_index("ix_automations_status", "automations", ["status"])
    op.create_index("ix_automations_next_run_at", "automations", ["next_run_at"])
    op.create_index(
        "ix_automations_tenant_user_status",
        "automations",
        ["tenant_id", "user_id", "status"],
    )
    op.execute("ALTER TABLE automations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE automations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY automations_owner_only ON automations
        USING (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        WITH CHECK (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        """)

    op.create_table(
        "automation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "automation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("automations.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        sa.Column(
            "trigger_source",
            sa.String(length=32),
            nullable=False,
        ),
        sa.Column(
            "request_id",
            sa.String(length=255),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'queued'"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id", name="uq_automation_runs_request_id"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_automation_runs_status",
        ),
    )
    op.create_index("ix_automation_runs_automation_id", "automation_runs", ["automation_id"])
    op.create_index("ix_automation_runs_tenant_id", "automation_runs", ["tenant_id"])
    op.create_index("ix_automation_runs_user_id", "automation_runs", ["user_id"])
    op.create_index("ix_automation_runs_status", "automation_runs", ["status"])
    op.create_index(
        "ix_automation_runs_tenant_user_status",
        "automation_runs",
        ["tenant_id", "user_id", "status"],
    )
    op.execute("ALTER TABLE automation_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE automation_runs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY automation_runs_owner_only ON automation_runs
        USING (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        WITH CHECK (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        """)

    op.create_table(
        "composio_webhook_subscriptions",
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("external_subscription_id", sa.String(length=255), nullable=False),
        sa.Column("webhook_url", sa.Text(), nullable=False),
        sa.Column("secret_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("secret_nonce", sa.LargeBinary(), nullable=False),
        sa.Column("secret_kid", sa.String(length=128), nullable=False),
        sa.Column(
            "enabled_events",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id", "user_id"),
        sa.UniqueConstraint(
            "external_subscription_id", name="uq_composio_webhook_subscriptions_external_id"
        ),
    )
    op.create_index(
        "ix_composio_webhook_subscriptions_tenant_id",
        "composio_webhook_subscriptions",
        ["tenant_id"],
    )
    op.create_index(
        "ix_composio_webhook_subscriptions_user_id", "composio_webhook_subscriptions", ["user_id"]
    )
    op.execute("ALTER TABLE composio_webhook_subscriptions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE composio_webhook_subscriptions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY composio_webhook_subscriptions_owner_only ON composio_webhook_subscriptions
        USING (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        WITH CHECK (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        """)

    op.create_table(
        "automation_webhook_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "automation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("automations.id", ondelete="CASCADE"),
            nullable=True,
        ),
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
        sa.Column("external_event_id", sa.String(length=255), nullable=False),
        sa.Column("trigger_slug", sa.String(length=256), nullable=False),
        sa.Column(
            "payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            "matched",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["automation_id"], ["automations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["automation_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "external_event_id",
            "automation_id",
            name="uq_automation_webhook_events_external_automation",
        ),
    )
    op.create_index(
        "ix_automation_webhook_events_automation_id", "automation_webhook_events", ["automation_id"]
    )
    op.create_index(
        "ix_automation_webhook_events_tenant_id", "automation_webhook_events", ["tenant_id"]
    )
    op.create_index(
        "ix_automation_webhook_events_external_event_id",
        "automation_webhook_events",
        ["external_event_id"],
    )
    op.create_index(
        "ix_automation_webhook_events_received_at", "automation_webhook_events", ["received_at"]
    )
    op.execute("ALTER TABLE automation_webhook_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE automation_webhook_events FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY automation_webhook_events_owner_only ON automation_webhook_events
        USING (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        WITH CHECK (
            tenant_id::text = current_setting('app.tenant_id', true)
            AND user_id::text = current_setting('app.user_id', true)
        )
        """)

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE automations TO aks_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE automation_runs TO aks_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE composio_webhook_subscriptions TO aks_app"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE automation_webhook_events TO aks_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS automations_owner_only ON automations")
    op.execute("DROP POLICY IF EXISTS automation_runs_owner_only ON automation_runs")
    op.execute(
        "DROP POLICY IF EXISTS composio_webhook_subscriptions_owner_only ON composio_webhook_subscriptions"
    )
    op.execute(
        "DROP POLICY IF EXISTS automation_webhook_events_owner_only ON automation_webhook_events"
    )
    op.drop_table("automation_webhook_events")
    op.drop_table("composio_webhook_subscriptions")
    op.drop_table("automation_runs")
    op.drop_table("automations")
