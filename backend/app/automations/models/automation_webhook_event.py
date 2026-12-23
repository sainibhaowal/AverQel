"""Automation webhook event ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import generate_uuid7_with_fallback
from app.platform.database.base import Base


class AutomationWebhookEvent(Base):
    """A durable record of one verified Composio webhook event used for dedupe.

    The (external_event_id, automation_id) pair is unique, so a repeated
    delivery for the same automation is detected and skipped, while two
    different automations reacting to the same event each keep their own
    record. Matched events link to the AutomationRun they produced.
    """

    __tablename__ = "automation_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "external_event_id",
            "automation_id",
            name="uq_automation_webhook_events_external_automation",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid7_with_fallback
    )
    automation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("automations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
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
    external_event_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    trigger_slug: Mapped[str] = mapped_column(String(256), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    matched: Mapped[bool] = mapped_column(nullable=False, default=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("automation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True
    )

    def serialize(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "automation_id": str(self.automation_id),
            "tenant_id": str(self.tenant_id),
            "user_id": str(self.user_id),
            "external_event_id": self.external_event_id,
            "trigger_slug": self.trigger_slug,
            "payload": self.payload,
            "matched": self.matched,
            "run_id": str(self.run_id) if self.run_id else None,
            "received_at": self.received_at.isoformat() if self.received_at else None,
        }
