"""Core service for global automations (time + event triggers)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.automations.models.automation import Automation
from app.automations.models.automation_run import AutomationRun
from app.automations.models.automation_webhook_event import AutomationWebhookEvent
from app.automations.models.composio_webhook_subscription import ComposioWebhookSubscription
from app.automations.schemas import (
    AutomationCreate,
    AutomationUpdate,
)
from app.core.config import Settings
from app.core.errors import ApiError
from app.deepspace.models.chat.conversation import Conversation
from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.integrations.services.composio.composio_service import ComposioService

logger = logging.getLogger(__name__)

TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
CADENCES = {"interval", "hourly", "daily", "weekly"}
TRIGGER_KINDS = {"time", "event"}
STATUSES = {"active", "paused", "pending_confirmation", "deleted"}
CONFIRMATION_STATES = {"none", "pending_confirmation", "confirmed"}
TARGET_PRODUCTS = {"query", "deepspace", "aevora"}
TARGET_PRODUCT_KIND = {
    "query": "query",
    "deepspace": "deepspace",
    "aevora": "aevora",
}

MIN_INTERVAL_SECONDS = 60
MAX_INTERVAL_SECONDS = 2_678_400  # 31 days
WEBHOOK_TOLERANCE_SECONDS = 300


class AutomationService:
    """Business logic for global time and event automations."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.composio = ComposioService(db, settings)

    def _set_owner_context(self, auth: AuthContext) -> None:
        set_db_tenant_context(self.db, auth.tenant_id)
        set_db_user_context(self.db, auth.user_id)

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def list_automations(
        self,
        *,
        auth: AuthContext,
    ) -> list[Automation]:
        self._set_owner_context(auth)
        rows = (
            self.db.execute(
                select(Automation)
                .where(
                    Automation.tenant_id == auth.tenant_id,
                    Automation.user_id == auth.user_id,
                    Automation.status != "deleted",
                )
                .order_by(Automation.created_at.desc())
            )
            .scalars()
            .all()
        )
        return list(rows)

    def get_automation(
        self,
        *,
        auth: AuthContext,
        automation_id: uuid.UUID,
    ) -> Automation:
        self._set_owner_context(auth)
        automation = self.db.execute(
            select(Automation).where(
                Automation.id == automation_id,
                Automation.tenant_id == auth.tenant_id,
                Automation.user_id == auth.user_id,
                Automation.status != "deleted",
            )
        ).scalar_one_or_none()
        if automation is None:
            raise ApiError(
                code="AUTOMATION_NOT_FOUND",
                message="Automation not found.",
                status_code=404,
            )
        return automation

    def create_automation(
        self,
        *,
        auth: AuthContext,
        payload: AutomationCreate,
    ) -> Automation:
        self._set_owner_context(auth)
        self._validate_automation_fields(payload)
        self._validate_target_conversation(auth, payload)

        confirmation_state = "none"
        status = "active"
        next_run_at: datetime | None = None

        if payload.trigger_kind == "event":
            # Event automations require explicit confirmation before they run.
            confirmation_state = "pending_confirmation"
            status = "pending_confirmation"
        elif payload.trigger_kind == "time" and payload.status != "paused":
            next_run_at = self.compute_next_run(
                cadence=payload.cadence or "interval",
                interval_seconds=payload.interval_seconds,
                timezone_name=payload.timezone or "UTC",
                run_time=payload.run_time,
                weekday=payload.weekday,
            )

        metadata = {
            "trigger_config": payload.trigger_config or {},
            "connected_account_id": payload.connected_account_id,
            "trigger_slug": payload.trigger_slug,
            "event_filter": payload.event_filter or {},
        }
        target_conversation_id = payload.target_conversation_id
        if payload.target_product == "deepspace" and target_conversation_id is None:
            conversation = self.ensure_deepspace_conversation(
                auth=auth,
                automation_name=payload.name.strip(),
            )
            target_conversation_id = conversation.id

        automation = Automation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            name=payload.name.strip(),
            description=(payload.description or "").strip() or None,
            trigger_kind=payload.trigger_kind,
            cadence=payload.cadence,
            interval_seconds=payload.interval_seconds,
            timezone=payload.timezone,
            run_time=payload.run_time,
            weekday=payload.weekday,
            target_product=payload.target_product,
            target_prompt=(payload.target_prompt or "").strip() or None,
            target_conversation_id=target_conversation_id,
            status=status,
            confirmation_state=confirmation_state,
            confirmed_at=None,
            next_run_at=next_run_at,
            metadata_json=metadata,
        )
        self.db.add(automation)
        self.db.flush()
        self.db.commit()
        return automation

    def update_automation(
        self,
        *,
        auth: AuthContext,
        automation_id: uuid.UUID,
        payload: AutomationUpdate,
    ) -> Automation:
        automation = self.get_automation(auth=auth, automation_id=automation_id)

        updates = payload.model_dump(exclude_unset=True)
        changed_scheduling = False

        if "name" in updates and updates["name"] is not None:
            automation.name = updates["name"].strip()
        if "description" in updates:
            automation.description = updates["description"].strip() or None
        if "target_product" in updates and updates["target_product"] is not None:
            automation.target_product = updates["target_product"]
        if "target_prompt" in updates and updates["target_prompt"] is not None:
            automation.target_prompt = updates["target_prompt"].strip() or None
        if "target_conversation_id" in updates:
            if updates["target_conversation_id"] is not None:
                self._validate_target_conversation_for_id(
                    auth, updates["target_conversation_id"], automation.target_product
                )
            automation.target_conversation_id = updates["target_conversation_id"]
        if "status" in updates and updates["status"] is not None:
            if (
                updates["status"] == "active"
                and automation.trigger_kind == "event"
                and automation.confirmation_state != "confirmed"
            ):
                raise ApiError(
                    code="AUTOMATION_NOT_CONFIRMED",
                    message="Event automation must be confirmed before it can be activated.",
                    status_code=409,
                )
            automation.status = updates["status"]
        if "cadence" in updates:
            automation.cadence = updates["cadence"]
            changed_scheduling = True
        if "interval_seconds" in updates:
            automation.interval_seconds = updates["interval_seconds"]
            changed_scheduling = True
        if "timezone" in updates:
            automation.timezone = updates["timezone"]
            changed_scheduling = True
        if "run_time" in updates:
            automation.run_time = updates["run_time"]
            changed_scheduling = True
        if "weekday" in updates:
            automation.weekday = updates["weekday"]
            changed_scheduling = True

        # Trigger config changes for event automations reset confirmation and
        # unregister the old Composio trigger.
        metadata = dict(automation.metadata_json or {})
        trigger_config_changed = False
        if "trigger_config" in updates:
            metadata["trigger_config"] = updates["trigger_config"] or {}
            trigger_config_changed = True
        if "connected_account_id" in updates:
            metadata["connected_account_id"] = updates["connected_account_id"]
            trigger_config_changed = True
        if "trigger_slug" in updates:
            metadata["trigger_slug"] = updates["trigger_slug"]
            trigger_config_changed = True
        if "event_filter" in updates:
            metadata["event_filter"] = updates["event_filter"] or {}
            trigger_config_changed = True

        if trigger_config_changed and automation.trigger_kind == "event":
            # Resetting confirmation requires re-registration before enabling.
            automation.confirmation_state = "pending_confirmation"
            automation.status = "pending_confirmation"
            automation.confirmed_at = None
            automation.next_run_at = None
            # Unregister the old Composio trigger if one was registered.
            trigger_id = str(metadata.get("composio_trigger_id") or "")
            if trigger_id:
                try:
                    self.composio.delete_trigger(
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        trigger_id=trigger_id,
                    )
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Failed to unregister Composio trigger %s on config reset",
                        trigger_id,
                    )
            metadata.pop("composio_trigger_id", None)
            metadata.pop("composio_connected_account_id", None)

        if changed_scheduling and automation.trigger_kind == "time":
            if automation.status == "active":
                automation.next_run_at = self.compute_next_run(
                    cadence=automation.cadence or "interval",
                    interval_seconds=automation.interval_seconds,
                    timezone_name=automation.timezone or "UTC",
                    run_time=automation.run_time,
                    weekday=automation.weekday,
                )
            else:
                automation.next_run_at = None

        if (
            automation.target_product in {"deepspace", "aevora"}
            and not automation.target_conversation_id
        ):
            raise ApiError(
                code="AUTOMATION_TARGET_NOT_FOUND",
                message=(
                    "Select a DeepSpace conversation."
                    if automation.target_product == "deepspace"
                    else "Select an Aevora session."
                ),
                status_code=422,
            )

        automation.metadata_json = metadata
        self.db.add(automation)
        self.db.flush()
        self.db.commit()
        return automation

    def confirm_automation(
        self,
        *,
        auth: AuthContext,
        automation_id: uuid.UUID,
    ) -> Automation:
        """Confirm a pending event automation: register its Composio trigger and activate it."""
        automation = self.get_automation(auth=auth, automation_id=automation_id)
        if automation.trigger_kind != "event":
            raise ApiError(
                code="AUTOMATION_NOT_CONFIRMED",
                message="Only event automations require confirmation.",
                status_code=409,
            )
        if automation.confirmation_state == "confirmed":
            raise ApiError(
                code="AUTOMATION_ALREADY_CONFIRMED",
                message="This automation is already confirmed.",
                status_code=409,
            )
        if automation.confirmation_state != "pending_confirmation":
            raise ApiError(
                code="AUTOMATION_CONFIRMATION_REQUIRED",
                message="This automation is not awaiting confirmation.",
                status_code=409,
            )

        metadata = dict(automation.metadata_json or {})
        trigger_slug = str(metadata.get("trigger_slug") or "")
        connected_account_id = str(metadata.get("connected_account_id") or "")
        trigger_config_raw = metadata.get("trigger_config")
        trigger_config: dict[str, Any] = (
            trigger_config_raw if isinstance(trigger_config_raw, dict) else {}
        )
        if not trigger_slug:
            raise ApiError(
                code="AUTOMATION_TRIGGER_NOT_FOUND",
                message="No trigger slug configured for this automation.",
                status_code=409,
            )
        if not connected_account_id:
            raise ApiError(
                code="AUTOMATION_NO_CONNECTED_ACCOUNT",
                message="No Composio connected account is linked to this automation.",
                status_code=409,
            )

        # Ensure a webhook subscription exists so Composio can deliver events.
        self._ensure_webhook_subscription(auth=auth)

        try:
            result = self.composio.create_trigger(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                slug=trigger_slug,
                trigger_config=trigger_config,
                connected_account_id=connected_account_id,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Composio trigger registration failed")
            raise ApiError(
                code="AUTOMATION_TRIGGER_REGISTRATION_FAILED",
                message="Could not register the Composio trigger. Check the connected account and trigger config.",
                status_code=502,
            ) from exc

        trigger_id = str(result.get("trigger_id") or "")
        if not trigger_id:
            raise ApiError(
                code="AUTOMATION_TRIGGER_REGISTRATION_FAILED",
                message="Composio did not return a trigger id.",
                status_code=502,
            )

        automation.confirmation_state = "confirmed"
        automation.confirmed_at = datetime.now(UTC)
        automation.status = "active"
        metadata["composio_trigger_id"] = trigger_id
        metadata["composio_connected_account_id"] = connected_account_id
        automation.metadata_json = metadata
        # Event automations do not use next_run_at; they run on webhook events.
        automation.next_run_at = None
        self.db.add(automation)
        self.db.flush()
        self.db.commit()
        return automation

    def pause_resume_automation(
        self,
        *,
        auth: AuthContext,
        automation_id: uuid.UUID,
        status: str,
    ) -> Automation:
        automation = self.get_automation(auth=auth, automation_id=automation_id)
        if status not in {"active", "paused"}:
            raise ApiError(
                code="INVALID_REQUEST",
                message="Status must be active or paused.",
                status_code=400,
            )
        if (
            status == "active"
            and automation.trigger_kind == "event"
            and automation.confirmation_state != "confirmed"
        ):
            raise ApiError(
                code="AUTOMATION_NOT_CONFIRMED",
                message="Event automation must be confirmed before activation.",
                status_code=409,
            )
        automation.status = status
        if status == "active" and automation.trigger_kind == "time":
            automation.next_run_at = self.compute_next_run(
                cadence=automation.cadence or "interval",
                interval_seconds=automation.interval_seconds,
                timezone_name=automation.timezone or "UTC",
                run_time=automation.run_time,
                weekday=automation.weekday,
            )
        elif status == "paused":
            automation.next_run_at = None
        self.db.add(automation)
        self.db.flush()
        self.db.commit()
        return automation

    def delete_automation(
        self,
        *,
        auth: AuthContext,
        automation_id: uuid.UUID,
    ) -> None:
        automation = self.get_automation(auth=auth, automation_id=automation_id)
        # Unregister Composio trigger for event automations.
        metadata = dict(automation.metadata_json or {})
        trigger_id = str(metadata.get("composio_trigger_id") or "")
        if trigger_id:
            try:
                self.composio.delete_trigger(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    trigger_id=trigger_id,
                )
            except Exception:  # noqa: BLE001
                logger.warning("Failed to unregister Composio trigger %s on delete", trigger_id)
        # If this is the last event automation for the owner, clean up the webhook subscription.
        if automation.trigger_kind == "event":
            remaining = (
                self.db.execute(
                    select(Automation).where(
                        Automation.tenant_id == auth.tenant_id,
                        Automation.user_id == auth.user_id,
                        Automation.trigger_kind == "event",
                        Automation.status != "deleted",
                        Automation.id != automation_id,
                    )
                )
                .scalars()
                .first()
            )
            if remaining is None:
                try:
                    self.composio.delete_webhook_subscription(
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                    )
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Failed to delete webhook subscription on last event automation removal"
                    )
        automation.status = "deleted"
        automation.next_run_at = None
        self.db.add(automation)
        self.db.flush()
        self.db.commit()

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------

    def list_runs(
        self,
        *,
        auth: AuthContext,
        automation_id: uuid.UUID | None = None,
        limit: int = 100,
    ) -> list[AutomationRun]:
        set_db_tenant_context(self.db, auth.tenant_id)
        set_db_user_context(self.db, auth.user_id)
        stmt = select(AutomationRun).where(
            AutomationRun.tenant_id == auth.tenant_id,
            AutomationRun.user_id == auth.user_id,
        )
        if automation_id is not None:
            stmt = stmt.where(AutomationRun.automation_id == automation_id)
        stmt = stmt.order_by(AutomationRun.created_at.desc()).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def get_run(
        self,
        *,
        auth: AuthContext,
        run_id: uuid.UUID,
    ) -> AutomationRun:
        self._set_owner_context(auth)
        run = self.db.execute(
            select(AutomationRun).where(
                AutomationRun.id == run_id,
                AutomationRun.tenant_id == auth.tenant_id,
                AutomationRun.user_id == auth.user_id,
            )
        ).scalar_one_or_none()
        if run is None:
            raise ApiError(
                code="AUTOMATION_RUN_NOT_FOUND",
                message="Automation run not found.",
                status_code=404,
            )
        return run

    def create_run(
        self,
        *,
        automation: Automation,
        trigger_source: str,
    ) -> AutomationRun:
        # set_config(..., true) is transaction-local and commits clear it;
        # rebind from the automation owner before writing its run row.
        set_db_tenant_context(self.db, automation.tenant_id)
        set_db_user_context(self.db, automation.user_id)
        request_id = f"automation-{automation.id}-{uuid.uuid4()}"
        run = AutomationRun(
            automation_id=automation.id,
            tenant_id=automation.tenant_id,
            user_id=automation.user_id,
            trigger_source=trigger_source,
            request_id=request_id,
            status="queued",
        )
        self.db.add(run)
        self.db.flush()
        self.db.commit()
        return run

    # ------------------------------------------------------------------
    # Time cadence
    # ------------------------------------------------------------------

    def compute_next_run(
        self,
        *,
        cadence: str,
        interval_seconds: int | None,
        timezone_name: str,
        run_time: str | None,
        weekday: int | None,
        now: datetime | None = None,
    ) -> datetime:
        current = (now or datetime.now(UTC)).astimezone(UTC)
        if cadence == "interval":
            seconds = interval_seconds or MIN_INTERVAL_SECONDS
            seconds = max(MIN_INTERVAL_SECONDS, min(seconds, MAX_INTERVAL_SECONDS))
            return current + timedelta(seconds=seconds)

        try:
            zone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ApiError(
                code="AUTOMATION_INVALID_SCHEDULE",
                message="Timezone is not recognized.",
                status_code=422,
            ) from exc
        local_now = current.astimezone(zone)

        if cadence == "hourly":
            candidate = local_now.replace(minute=0, second=0, microsecond=0)
            if candidate <= local_now:
                candidate += timedelta(hours=1)
            return candidate.astimezone(UTC)

        if not run_time or not TIME_PATTERN.fullmatch(run_time):
            raise ApiError(
                code="AUTOMATION_INVALID_SCHEDULE",
                message="Run time must use HH:MM format.",
                status_code=422,
            )
        hour, minute = (int(value) for value in run_time.split(":"))
        candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if cadence == "weekly":
            if weekday is None:
                raise ApiError(
                    code="AUTOMATION_INVALID_SCHEDULE",
                    message="Weekly schedules require a weekday.",
                    status_code=422,
                )
            days_ahead = (weekday - local_now.weekday()) % 7
            candidate += timedelta(days=days_ahead)
        if candidate <= local_now:
            candidate += timedelta(days=7 if cadence == "weekly" else 1)
        return candidate.astimezone(UTC)

    def claim_due_time_automations(
        self,
        *,
        now: datetime | None = None,
        limit: int = 100,
    ) -> list[Automation]:
        now = now or datetime.now(UTC)
        rows = (
            self.db.execute(
                select(Automation)
                .where(
                    Automation.trigger_kind == "time",
                    Automation.status == "active",
                    Automation.next_run_at <= now,
                )
                .with_for_update(skip_locked=True)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return list(rows)

    def advance_next_run(
        self,
        *,
        automation: Automation,
        now: datetime | None = None,
    ) -> datetime | None:
        if automation.trigger_kind != "time":
            return None
        next_at = self.compute_next_run(
            cadence=automation.cadence or "interval",
            interval_seconds=automation.interval_seconds,
            timezone_name=automation.timezone or "UTC",
            run_time=automation.run_time,
            weekday=automation.weekday,
            now=now or datetime.now(UTC),
        )
        automation.next_run_at = next_at
        automation.last_run_at = now or datetime.now(UTC)
        set_db_tenant_context(self.db, automation.tenant_id)
        set_db_user_context(self.db, automation.user_id)
        self.db.add(automation)
        self.db.flush()
        self.db.commit()
        return next_at

    # ------------------------------------------------------------------
    # Target conversation validation
    # ------------------------------------------------------------------

    def ensure_deepspace_conversation(
        self,
        *,
        auth: AuthContext,
        automation_name: str,
    ) -> Conversation:
        """Create a dedicated DeepSpace conversation owned by this user for an automation."""
        self._set_owner_context(auth)
        title = f"Automation: {automation_name.strip() or 'Workflow'}"[:120]
        conversation = Conversation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            title=title,
            kind="deepspace",
        )
        self.db.add(conversation)
        self.db.flush()
        return conversation

    def ensure_automation_conversation(
        self,
        *,
        auth: AuthContext,
        automation: Automation,
    ) -> uuid.UUID:
        """Return the automation's linked DeepSpace conversation, creating one if missing."""
        if automation.target_conversation_id is not None:
            return uuid.UUID(str(automation.target_conversation_id))
        conversation = self.ensure_deepspace_conversation(
            auth=auth,
            automation_name=automation.name,
        )
        automation.target_conversation_id = conversation.id
        self.db.add(automation)
        self.db.flush()
        return conversation.id

    def _validate_target_conversation(
        self,
        auth: AuthContext,
        payload: Any,
    ) -> None:
        conversation_id = getattr(payload, "target_conversation_id", None)
        target_product = getattr(payload, "target_product", None)
        if target_product == "aevora" and conversation_id is None:
            raise ApiError(
                code="AUTOMATION_TARGET_NOT_FOUND",
                message="Select an Aevora session.",
                status_code=422,
            )
        # DeepSpace automations automatically create their own dedicated
        # conversation when target_conversation_id is omitted.
        if conversation_id is None:
            return
        self._validate_target_conversation_for_id(auth, conversation_id, target_product)

    def _validate_target_conversation_for_id(
        self,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        target_product: str | None = None,
    ) -> None:
        # Ensure owner RLS context is bound before reading the conversation.
        self._set_owner_context(auth)
        conversation = self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == auth.tenant_id,
                Conversation.user_id == auth.user_id,
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ApiError(
                code="AUTOMATION_TARGET_NOT_FOUND",
                message="Target conversation not found.",
                status_code=404,
            )
        expected_kind = TARGET_PRODUCT_KIND.get(target_product or "")
        if expected_kind and conversation.kind != expected_kind:
            raise ApiError(
                code="AUTOMATION_TARGET_NOT_FOUND",
                message="Target conversation is not of the expected product kind.",
                status_code=400,
            )

    def _validate_automation_fields(
        self,
        payload: AutomationCreate,
    ) -> None:
        if payload.trigger_kind not in TRIGGER_KINDS:
            raise ApiError(
                code="INVALID_REQUEST",
                message="trigger_kind must be time or event.",
                status_code=400,
            )
        if payload.target_product not in TARGET_PRODUCTS:
            raise ApiError(
                code="INVALID_REQUEST",
                message="target_product must be query, deepspace, or aevora.",
                status_code=400,
            )
        if payload.trigger_kind == "time":
            if payload.cadence not in CADENCES:
                raise ApiError(
                    code="AUTOMATION_INVALID_SCHEDULE",
                    message="Cadence must be interval, hourly, daily, or weekly.",
                    status_code=422,
                )
            if payload.cadence == "interval":
                if not payload.interval_seconds:
                    raise ApiError(
                        code="AUTOMATION_INVALID_SCHEDULE",
                        message="Interval schedules require interval_seconds.",
                        status_code=422,
                    )
                seconds = max(
                    MIN_INTERVAL_SECONDS, min(payload.interval_seconds, MAX_INTERVAL_SECONDS)
                )
                if seconds != payload.interval_seconds:
                    raise ApiError(
                        code="AUTOMATION_INVALID_SCHEDULE",
                        message=f"interval_seconds must be between {MIN_INTERVAL_SECONDS} and {MAX_INTERVAL_SECONDS}.",
                        status_code=422,
                    )
            if payload.cadence in {"daily", "weekly"} and not payload.run_time:
                raise ApiError(
                    code="AUTOMATION_INVALID_SCHEDULE",
                    message="Daily and weekly schedules require a run time.",
                    status_code=422,
                )
            if payload.cadence == "weekly" and payload.weekday is None:
                raise ApiError(
                    code="AUTOMATION_INVALID_SCHEDULE",
                    message="Weekly schedules require a weekday.",
                    status_code=422,
                )
            try:
                ZoneInfo(payload.timezone or "UTC")
            except ZoneInfoNotFoundError as exc:
                raise ApiError(
                    code="AUTOMATION_INVALID_SCHEDULE",
                    message="Timezone is not recognized.",
                    status_code=422,
                ) from exc
            if payload.run_time and not TIME_PATTERN.fullmatch(payload.run_time):
                raise ApiError(
                    code="AUTOMATION_INVALID_SCHEDULE",
                    message="Run time must use HH:MM format.",
                    status_code=422,
                )
        else:
            # Event trigger validation
            if not payload.trigger_slug:
                raise ApiError(
                    code="AUTOMATION_TRIGGER_NOT_FOUND",
                    message="Event automations require a trigger slug.",
                    status_code=422,
                )
            if not payload.connected_account_id:
                raise ApiError(
                    code="AUTOMATION_NO_CONNECTED_ACCOUNT",
                    message="Event automations require a connected account.",
                    status_code=422,
                )
            if payload.event_filter is not None:
                _validate_event_filter(payload.event_filter)

    # ------------------------------------------------------------------
    # Webhook subscription helpers
    # ------------------------------------------------------------------

    def _ensure_webhook_subscription(
        self,
        *,
        auth: AuthContext,
    ) -> dict[str, Any]:
        existing = self.composio.get_webhook_subscription(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
        if existing is not None:
            return existing
        public_origin = (self.settings.averqel_public_origin or "").strip().rstrip("/")
        if not public_origin:
            raise ApiError(
                code="AUTOMATION_SUBSCRIPTION_NOT_FOUND",
                message="AverQel public origin is not configured. Set AVERQEL_PUBLIC_ORIGIN to receive Composio webhooks.",
                status_code=503,
            )
        webhook_url = f"{public_origin}/api/v1/automations/webhooks/composio"
        return self.composio.set_webhook_subscription(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            webhook_url=webhook_url,
            enabled_events=["composio.trigger.message"],
        )

    # ------------------------------------------------------------------
    # Webhook event processing
    # ------------------------------------------------------------------

    def verify_and_record_webhook_event(
        self,
        *,
        raw_payload: str,
        webhook_id: str,
        webhook_timestamp: str,
        webhook_signature: str,
    ) -> dict[str, Any]:
        """Verify a Composio webhook signature and return the normalized payload.

        Verification is plain HMAC-SHA256 over
        ``{webhook_id}.{timestamp}.{raw_payload}`` (base64, ``v1,`` prefix),
        exactly as Composio signs deliveries. It deliberately does not call
        the Composio API, so it still works if the owner's project key was
        rotated after the subscription was created. The subscription whose
        secret verifies the signature identifies the owner; any owner named
        in the (unverified) metadata must agree with it.
        """
        try:
            raw_obj = json.loads(raw_payload)
        except (TypeError, ValueError) as exc:
            raise ApiError(
                code="AUTOMATION_WEBHOOK_INVALID",
                message="Webhook payload is not valid JSON.",
                status_code=400,
            ) from exc
        if not isinstance(raw_obj, dict):
            raise ApiError(
                code="AUTOMATION_WEBHOOK_INVALID",
                message="Webhook payload must be a JSON object.",
                status_code=400,
            )

        candidates = self._webhook_subscription_candidates(raw_obj)
        if not candidates:
            raise ApiError(
                code="AUTOMATION_WEBHOOK_INVALID",
                message="No valid webhook subscription found.",
                status_code=401,
            )

        verified_record = None
        for record in candidates:
            try:
                secret = self.crypto_decrypt_webhook_secret(record)
            except Exception:  # noqa: BLE001
                continue
            if verify_composio_signature(
                secret=secret,
                webhook_id=webhook_id,
                webhook_timestamp=webhook_timestamp,
                webhook_signature=webhook_signature,
                raw_payload=raw_payload,
            ):
                verified_record = record
                break

        if verified_record is None:
            raise ApiError(
                code="AUTOMATION_WEBHOOK_SIGNATURE_INVALID",
                message="Webhook signature verification failed.",
                status_code=401,
            )

        tenant_id = verified_record.tenant_id
        user_id = verified_record.user_id
        claimed_owner = _parse_owner_id(_raw_metadata_user_id(raw_obj))
        if claimed_owner is not None and claimed_owner != (tenant_id, user_id):
            raise ApiError(
                code="AUTOMATION_WEBHOOK_INVALID",
                message="Webhook subscription owner mismatch.",
                status_code=401,
            )

        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        return {
            "version": "V3",
            "payload": _normalize_composio_payload(raw_obj),
            "raw_payload": raw_obj,
            "tenant_id": tenant_id,
            "user_id": user_id,
        }

    def _webhook_subscription_candidates(
        self, raw_obj: dict[str, Any]
    ) -> list[ComposioWebhookSubscription]:
        """Prefer the subscription named by the payload owner, else all rows.

        The named owner is only a lookup hint: the signature must still
        verify against that subscription's secret before anything is trusted.
        """
        owner = _parse_owner_id(_raw_metadata_user_id(raw_obj))
        if owner is not None:
            tenant_id, user_id = owner
            named = (
                self.db.execute(
                    select(ComposioWebhookSubscription).where(
                        ComposioWebhookSubscription.tenant_id == tenant_id,
                        ComposioWebhookSubscription.user_id == user_id,
                    )
                )
                .scalars()
                .first()
            )
            if named is not None:
                return [named]
            return []
        return list(self.db.execute(select(ComposioWebhookSubscription)).scalars().all())

    def crypto_decrypt_webhook_secret(
        self,
        record: ComposioWebhookSubscription,
    ) -> str:
        return str(
            self.composio.crypto.decrypt(
                ciphertext=record.secret_ciphertext,
                nonce=record.secret_nonce,
                kid=record.secret_kid,
                aad=ComposioService._webhook_secret_aad(
                    tenant_id=record.tenant_id, user_id=record.user_id
                ),
            ).decode("utf-8")
        )

    def event_already_recorded(
        self,
        *,
        automation_id: uuid.UUID,
        external_event_id: str,
        tenant_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
    ) -> bool:
        """True when this automation already processed this Composio event id."""
        if tenant_id is not None and user_id is not None:
            set_db_tenant_context(self.db, tenant_id)
            set_db_user_context(self.db, user_id)
        existing = self.db.execute(
            select(AutomationWebhookEvent.id).where(
                AutomationWebhookEvent.external_event_id == external_event_id,
                AutomationWebhookEvent.automation_id == automation_id,
            )
        ).scalar_one_or_none()
        return existing is not None

    def record_webhook_event(
        self,
        *,
        automation: Automation | None,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        external_event_id: str,
        trigger_slug: str,
        payload: dict[str, Any],
        matched: bool,
        run_id: uuid.UUID | None = None,
    ) -> AutomationWebhookEvent:
        # Idempotent per automation: a redelivery for the same automation is
        # skipped, while another automation reacting to the same event keeps
        # its own record and run.
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        existing = self.db.execute(
            select(AutomationWebhookEvent).where(
                AutomationWebhookEvent.external_event_id == external_event_id,
                AutomationWebhookEvent.automation_id
                == (automation.id if automation is not None else None),
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        event = AutomationWebhookEvent(
            automation_id=automation.id if automation is not None else None,
            tenant_id=tenant_id,
            user_id=user_id,
            external_event_id=external_event_id,
            trigger_slug=trigger_slug,
            payload=payload,
            matched=matched,
            run_id=run_id,
        )
        self.db.add(event)
        self.db.flush()
        self.db.commit()
        return event

    # ------------------------------------------------------------------
    # Event filter matching
    # ------------------------------------------------------------------

    def match_event_filter(
        self,
        *,
        event_filter: dict[str, Any] | None,
        payload: dict[str, Any],
    ) -> bool:
        if not event_filter:
            return True
        match_mode = str(event_filter.get("match") or "all")
        rules = event_filter.get("rules") or []
        if not isinstance(rules, list):
            return False
        results = [self._match_rule(rule, payload) for rule in rules]
        if match_mode == "any":
            return any(results)
        return all(results)

    def _match_rule(
        self,
        rule: dict[str, Any],
        payload: dict[str, Any],
    ) -> bool:
        field = str(rule.get("field") or "")
        operator = str(rule.get("operator") or "equals")
        value = rule.get("value")
        actual = _get_path(payload, field)
        if operator == "exists":
            return actual is not None
        if operator == "not_exists":
            return actual is None
        if actual is None:
            return False
        if operator == "equals":
            return bool(actual == value)
        if operator == "not_equals":
            return bool(actual != value)
        if operator == "contains":
            return isinstance(actual, str) and isinstance(value, str) and value in actual
        if operator == "not_contains":
            return isinstance(actual, str) and isinstance(value, str) and value not in actual
        return False


def verify_composio_signature(
    *,
    secret: str,
    webhook_id: str,
    webhook_timestamp: str,
    webhook_signature: str,
    raw_payload: str,
    tolerance_seconds: int = WEBHOOK_TOLERANCE_SECONDS,
) -> bool:
    """Timing-safe check of a Composio ``v1,`` HMAC-SHA256 webhook signature."""
    if not secret or not webhook_id or not webhook_timestamp or not raw_payload:
        return False
    try:
        sent_at = int(webhook_timestamp)
    except (TypeError, ValueError):
        return False
    if tolerance_seconds > 0 and abs(int(time.time()) - sent_at) > tolerance_seconds:
        return False
    expected = base64.b64encode(
        hmac.new(
            secret.encode("utf-8"),
            f"{webhook_id}.{webhook_timestamp}.{raw_payload}".encode(),
            hashlib.sha256,
        ).digest()
    ).decode("ascii")
    for part in (webhook_signature or "").split(" "):
        if part.startswith("v1,") and hmac.compare_digest(part[3:], expected):
            return True
    return False


def _raw_metadata_user_id(raw_obj: dict[str, Any]) -> str:
    """Best-effort owner hint from an unverified payload (lookup only)."""
    metadata = raw_obj.get("metadata")
    if isinstance(metadata, dict) and metadata.get("user_id"):
        return str(metadata["user_id"])
    data = raw_obj.get("data")
    if isinstance(data, dict) and data.get("user_id"):
        return str(data["user_id"])
    if raw_obj.get("user_id"):
        return str(raw_obj["user_id"])
    return ""


def _normalize_composio_payload(raw_obj: dict[str, Any]) -> dict[str, Any]:
    """Normalize a verified V3 envelope to {trigger_slug, payload, metadata}."""
    metadata_value = raw_obj.get("metadata")
    metadata: dict[str, Any] = metadata_value if isinstance(metadata_value, dict) else {}
    data_value = raw_obj.get("data")
    data: dict[str, Any] = data_value if isinstance(data_value, dict) else {}
    trigger_slug = str(metadata.get("trigger_slug") or raw_obj.get("trigger_slug") or "")
    return {
        "trigger_slug": trigger_slug,
        "payload": data,
        "metadata": metadata,
    }


def _parse_owner_id(user_id_str: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Parse a Composio metadata user_id of the form 'averqel:{tenant}:{user}'."""
    if not user_id_str or not user_id_str.startswith("averqel:"):
        return None
    parts = user_id_str.split(":", 2)
    if len(parts) != 3:
        return None
    try:
        return uuid.UUID(parts[1]), uuid.UUID(parts[2])
    except (ValueError, AttributeError):
        return None


def _validate_event_filter(event_filter: dict[str, Any]) -> None:
    match_mode = str(event_filter.get("match") or "all")
    if match_mode not in {"all", "any"}:
        raise ApiError(
            code="AUTOMATION_EVENT_FILTER_INVALID",
            message="match must be 'all' or 'any'.",
            status_code=422,
        )
    rules = event_filter.get("rules") or []
    if not isinstance(rules, list) or len(rules) > 50:
        raise ApiError(
            code="AUTOMATION_EVENT_FILTER_INVALID",
            message="Event filter rules must be a list with at most 50 entries.",
            status_code=422,
        )
    for rule in rules:
        if not isinstance(rule, dict):
            raise ApiError(
                code="AUTOMATION_EVENT_FILTER_INVALID",
                message="Each filter rule must be an object.",
                status_code=422,
            )
        operator = str(rule.get("operator") or "equals")
        if operator not in {
            "equals",
            "not_equals",
            "contains",
            "not_contains",
            "exists",
            "not_exists",
        }:
            raise ApiError(
                code="AUTOMATION_EVENT_FILTER_INVALID",
                message=f"Unknown filter operator {operator}.",
                status_code=422,
            )
        if operator not in {"exists", "not_exists"} and "value" not in rule:
            raise ApiError(
                code="AUTOMATION_EVENT_FILTER_INVALID",
                message=f"Operator {operator} requires a value.",
                status_code=422,
            )


def _get_path(payload: dict[str, Any], field: str) -> Any:
    """Resolve a dotted path into a nested dict, returning None if absent."""
    current: Any = payload
    for part in field.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current
