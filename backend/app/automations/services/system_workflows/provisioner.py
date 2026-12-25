"""Idempotent provisioning of zero-config system workflows on MCP/OAuth connect."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.automations.models.automation import Automation
from app.automations.services.service import AutomationService
from app.automations.services.system_workflows.definitions import (
    SystemWorkflowTemplate,
    matching_system_templates,
)
from app.core.config import Settings, get_settings
from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.notifications.models.user_notification_preference import UserNotificationPreference
from app.notifications.services.user_notifications import add_user_notification

logger = logging.getLogger(__name__)


def _resolve_user_timezone(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> str:
    try:
        tz = db.execute(
            select(UserNotificationPreference.timezone).where(
                UserNotificationPreference.tenant_id == tenant_id,
                UserNotificationPreference.user_id == user_id,
            )
        ).scalar_one_or_none()
        if tz:
            candidate = str(tz).strip()
            ZoneInfo(candidate)
            return candidate
    except (ZoneInfoNotFoundError, ValueError, Exception):  # noqa: BLE001
        logger.debug("Falling back to UTC timezone for system workflow provisioning")
    return "UTC"


def _existing_system_workflow_keys(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> set[str]:
    """Return every system_workflow_key ever provisioned for this user (all statuses).

    Including paused and deleted rows ensures reconnecting a tool never
    resurrects a default workflow the user intentionally removed or paused.
    """
    rows = db.execute(
        select(Automation.metadata_json).where(
            Automation.tenant_id == tenant_id,
            Automation.user_id == user_id,
        )
    ).scalars()
    keys: set[str] = set()
    for meta in rows:
        if isinstance(meta, dict):
            key = meta.get("system_workflow_key")
            if isinstance(key, str) and key.strip():
                keys.add(key.strip())
    return keys


def _build_automation_row(
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    template: SystemWorkflowTemplate,
    timezone_name: str,
    next_run_at: datetime,
    provider_slug: str | None,
    server_name: str | None,
) -> Automation:
    return Automation(
        tenant_id=tenant_id,
        user_id=user_id,
        name=template.name,
        description=template.description,
        trigger_kind="time",
        cadence=template.cadence,
        interval_seconds=None,
        timezone=timezone_name,
        run_time=template.run_time,
        weekday=None,
        target_product=template.target_product,
        target_prompt=template.target_prompt,
        target_conversation_id=None,
        status="active",
        confirmation_state="none",
        confirmed_at=None,
        next_run_at=next_run_at,
        metadata_json={
            "system_workflow": True,
            "system_workflow_key": template.key,
            "provisioned_by": "tool_connect",
            "source_provider_slug": (provider_slug or "").strip() or None,
            "source_server_name": (server_name or "").strip() or None,
        },
    )


def provision_system_workflows_for_server(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    provider_slug: str | None,
    server_name: str | None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> list[str]:
    """Create missing default system workflows for a newly connected MCP/OAuth server.

    Safe to call repeatedly and never raises into caller connect flows.
    Returns the list of newly created ``system_workflow_key`` values.
    """
    templates = matching_system_templates(
        server_name=server_name,
        provider_slug=provider_slug,
    )
    if not templates:
        return []

    created_keys: list[str] = []
    try:
        set_db_tenant_context(db, tenant_id)
        set_db_user_context(db, user_id)

        existing_keys = _existing_system_workflow_keys(
            db,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        missing = [template for template in templates if template.key not in existing_keys]
        if not missing:
            return []

        timezone_name = _resolve_user_timezone(db, tenant_id=tenant_id, user_id=user_id)
        current = (now or datetime.now(UTC)).astimezone(UTC)
        service = AutomationService(db, settings or get_settings())
        created_names: list[str] = []

        for template in missing:
            next_run_at = service.compute_next_run(
                cadence=template.cadence,
                interval_seconds=None,
                timezone_name=timezone_name,
                run_time=template.run_time,
                weekday=None,
                now=current,
            )
            row = _build_automation_row(
                tenant_id=tenant_id,
                user_id=user_id,
                template=template,
                timezone_name=timezone_name,
                next_run_at=next_run_at,
                provider_slug=provider_slug,
                server_name=server_name,
            )
            db.add(row)
            created_keys.append(template.key)
            created_names.append(template.name)

        db.flush()

        # Notify the user so zero-config setup is visible and easy to pause/edit.
        joined_names = ", ".join(created_names)
        add_user_notification(
            db,
            tenant_id=tenant_id,
            recipient_user_id=user_id,
            event_domain="system",
            event_type="system_workflow_provisioned",
            title=f"Automatic workflows ready ({len(created_names)})",
            message=(
                f"Enabled {joined_names} after connecting {server_name or provider_slug}. "
                "You can pause, customize, or delete them anytime in Automations."
            ),
            href="/dashboard/automations",
            idempotency_key=f"system_workflows:{user_id}:{'+'.join(sorted(created_keys))}",
        )
        db.commit()
        return created_keys
    except Exception:  # noqa: BLE001 - onboarding must never break tool connection
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        logger.debug("System workflow provisioning skipped", exc_info=True)
        return []


def safe_provision_for_server(db: Session, server: Any) -> list[str]:
    """Convenience wrapper accepting an ``MCPServer`` ORM instance."""
    try:
        tenant_id = uuid.UUID(str(server.tenant_id))
        user_id = uuid.UUID(str(server.user_id))
    except Exception:  # noqa: BLE001
        return []
    return provision_system_workflows_for_server(
        db,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_slug=getattr(server, "provider_slug", None),
        server_name=getattr(server, "name", None),
    )
