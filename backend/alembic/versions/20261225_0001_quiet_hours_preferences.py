"""Add quiet hours columns to user_notification_preferences."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261225_0001"
down_revision = "20261222_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_notification_preferences",
        sa.Column(
            "quiet_hours_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "user_notification_preferences",
        sa.Column(
            "quiet_hours_start",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("22"),
        ),
    )
    op.add_column(
        "user_notification_preferences",
        sa.Column(
            "quiet_hours_end",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("8"),
        ),
    )
    op.add_column(
        "user_notification_preferences",
        sa.Column(
            "quiet_hours_urgent_breakthrough",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.create_check_constraint(
        "ck_user_notification_preferences_quiet_hours_start",
        "user_notification_preferences",
        "quiet_hours_start >= 0 AND quiet_hours_start <= 23",
    )
    op.create_check_constraint(
        "ck_user_notification_preferences_quiet_hours_end",
        "user_notification_preferences",
        "quiet_hours_end >= 0 AND quiet_hours_end <= 23",
    )
    op.create_check_constraint(
        "ck_user_notification_preferences_quiet_hours_span",
        "user_notification_preferences",
        "quiet_hours_start <> quiet_hours_end",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_user_notification_preferences_quiet_hours_span",
        "user_notification_preferences",
        type_="check",
    )
    op.drop_constraint(
        "ck_user_notification_preferences_quiet_hours_end",
        "user_notification_preferences",
        type_="check",
    )
    op.drop_constraint(
        "ck_user_notification_preferences_quiet_hours_start",
        "user_notification_preferences",
        type_="check",
    )
    op.drop_column("user_notification_preferences", "quiet_hours_urgent_breakthrough")
    op.drop_column("user_notification_preferences", "quiet_hours_end")
    op.drop_column("user_notification_preferences", "quiet_hours_start")
    op.drop_column("user_notification_preferences", "quiet_hours_enabled")
