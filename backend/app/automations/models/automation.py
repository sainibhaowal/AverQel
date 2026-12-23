"""Global automation ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import generate_uuid7_with_fallback
from app.platform.database.base import Base


class Automation(Base):
    """A tenant-owned time or event automation that runs a prompt on Query, DeepSpace, or Aevora.

    Time automations fire on a recurring cadence. Event automations fire when a
    registered Composio trigger delivers a matching webhook event. Event
    automations start in ``pending_confirmation`` and must be confirmed before
    they can run.
    """

    __tablename__ = "automations"
    __table_args__ = (
        CheckConstraint(
            "trigger_kind IN ('time', 'event')",
            name="ck_automations_trigger_kind",
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'pending_confirmation', 'deleted')",
            name="ck_automations_status",
        ),
        CheckConstraint(
            "confirmation_state IN ('none', 'pending_confirmation', 'confirmed')",
            name="ck_automations_confirmation_state",
        ),
        CheckConstraint(
            "target_product IN ('query', 'deepspace', 'aevora')",
            name="ck_automations_target_product",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid7_with_fallback
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="time")
    cadence: Mapped[str | None] = mapped_column(String(20), nullable=True)
    interval_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    run_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_product: Mapped[str] = mapped_column(String(32), nullable=False, default="query")
    target_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", index=True)
    confirmation_state: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    @property
    def is_time_trigger(self) -> bool:
        return self.trigger_kind == "time"

    @property
    def is_event_trigger(self) -> bool:
        return self.trigger_kind == "event"

    @property
    def is_active(self) -> bool:
        if self.status != "active":
            return False
        # Time automations need no confirmation; event automations do.
        return self.trigger_kind == "time" or self.confirmation_state == "confirmed"

    @property
    def is_pending_confirmation(self) -> bool:
        return self.confirmation_state == "pending_confirmation"

    @property
    def can_run(self) -> bool:
        return self.is_active and self.next_run_at is not None

    def serialize(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "user_id": str(self.user_id),
            "name": self.name,
            "description": self.description,
            "trigger_kind": self.trigger_kind,
            "cadence": self.cadence,
            "interval_seconds": self.interval_seconds,
            "timezone": self.timezone,
            "run_time": self.run_time,
            "weekday": self.weekday,
            "target_product": self.target_product,
            "target_prompt": self.target_prompt,
            "target_conversation_id": (
                str(self.target_conversation_id) if self.target_conversation_id else None
            ),
            "status": self.status,
            "confirmation_state": self.confirmation_state,
            "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            "next_run_at": self.next_run_at.isoformat() if self.next_run_at else None,
            "last_run_at": self.last_run_at.isoformat() if self.last_run_at else None,
            "metadata_json": self.metadata_json,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
