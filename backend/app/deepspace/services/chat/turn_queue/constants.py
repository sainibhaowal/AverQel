"""Durable, ordered dispatch for user-submitted DeepSpace turns."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.deepspace.models.chat.conversation import Conversation
from app.deepspace.models.chat.message import Message
from app.deepspace.models.chat.queue_control import DeepSpaceQueueControl
from app.deepspace.models.chat.queued_turn import DeepSpaceQueuedTurn
from app.deepspace.models.runtime.agent_runtime import DeepSpaceAgentRun, DeepSpaceRunEvent
from app.deepspace.services.chat.run_events import append_event
from app.infra.database.session import set_db_tenant_context
from app.realtime.services.event_bus import publish_event_sync
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import StorageQuotaService
from app.system.services.cache_service import get_redis_client

QUEUEABLE_STATUSES = {"queued", "running", "cancelling", "awaiting_user", "awaiting_approval"}

QUEUE_VISIBLE_STATUSES = {"queued", "awaiting_user", "awaiting_approval", "failed"}

ACTIVE_QUEUE_STATUSES = {"running", "cancelling", "awaiting_user", "awaiting_approval"}

TERMINAL_QUEUE_STATUSES = {"completed", "cancelled", "failed"}

PAUSED_QUEUE_STATUSES = {"awaiting_user", "awaiting_approval"}

MAX_TURNS_PER_CONVERSATION = 100

STALE_DISPATCH_AFTER = timedelta(minutes=10)

logger = logging.getLogger(__name__)


class QueueTurnEditConflictError(ValueError):
    """Raised when the queued prompt changed after the editor was opened."""


class QueueTurnNotEditableError(ValueError):
    """Raised when a worker or terminal transition already owns the turn."""


@dataclass(frozen=True)
class ClaimedTurn:
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    conversation_id: uuid.UUID
    client_request_id: str
    regenerate_message_id: uuid.UUID | None
    resume_from_request_id: str | None
    prompt: str
    thinking_enabled: bool
    reasoning_effort: str | None
    roles: list[str]
    permissions: list[str]
    attachment_file_ids: list[str]


@dataclass(frozen=True)
class QueueState:
    paused: bool
    reason: str | None = None
    failed_request_id: str | None = None
    paused_at: datetime | None = None


__all__ = [
    "ACTIVE_QUEUE_STATUSES",
    "ClaimedTurn",
    "Conversation",
    "DeepSpaceAgentRun",
    "DeepSpaceQueueControl",
    "DeepSpaceQueuedTurn",
    "DeepSpaceRunEvent",
    "MAX_TURNS_PER_CONVERSATION",
    "Message",
    "PAUSED_QUEUE_STATUSES",
    "QUEUEABLE_STATUSES",
    "QUEUE_VISIBLE_STATUSES",
    "QueueState",
    "QueueTurnEditConflictError",
    "QueueTurnNotEditableError",
    "STALE_DISPATCH_AFTER",
    "Session",
    "StorageLifecycleService",
    "StorageQuotaService",
    "TERMINAL_QUEUE_STATUSES",
    "UTC",
    "append_event",
    "case",
    "dataclass",
    "datetime",
    "func",
    "get_redis_client",
    "get_settings",
    "json",
    "logger",
    "logging",
    "or_",
    "publish_event_sync",
    "select",
    "set_db_tenant_context",
    "timedelta",
    "uuid",
]
