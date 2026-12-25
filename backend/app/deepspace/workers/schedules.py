"""Celery beat poller for tenant-owned recurring schedules.

Handles two schedule kinds:
- ``deepspace`` — recurring DeepSpace prompt runs (existing behaviour).
- ``daily_briefing`` — proactive morning triage: builds the live briefing,
  creates reply drafts (drafts only, never sends), and posts a workspace
  notification so the user sees the briefing proactively.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.auth.rbac import resolve_permissions
from app.deepspace.models.schedules.schedule import DeepSpaceSchedule
from app.deepspace.models.schedules.schedule_run import DeepSpaceScheduleRun
from app.deepspace.workers.tasks import run_deepspace_task
from app.infra.database.session import get_session_factory
from app.infra.worker.celery_app import celery_app
from app.notifications.models.user_notification import UserNotification
from app.workspace.schemas import EmailDraftRequest
from app.workspace.services.inbox_calendar_service import (
    InboxCalendarService,
    build_live_daily_briefing,
)
from app.workspace.services.service import (
    _parse_uuid,
    compute_next_briefing_run_at,
)

# Bounded ring of drafted email message IDs stored per schedule for dedupe.
_MAX_DRAFTED_MESSAGE_IDS = 200

# Briefing schedules are NOT dispatched through the DeepSpace task runner.
# They are handled by ``dispatch_briefing_schedules`` below.
_DISPATCHABLE_KINDS = {"deepspace"}


@celery_app.task(name="deepspace.dispatch_schedules")  # type: ignore[misc]
def dispatch_schedules() -> int:
    """Claim due DeepSpace schedules once and enqueue normal, auditable runs.

    ``daily_briefing`` schedules are intentionally skipped here; they are
    dispatched by ``dispatch_briefing_schedules``.
    """
    db = get_session_factory()()
    now = datetime.now(UTC)
    count = 0
    try:
        rows = (
            (
                db.execute(
                    select(DeepSpaceSchedule)
                    .where(
                        DeepSpaceSchedule.status == "active",
                        DeepSpaceSchedule.next_run_at <= now,
                        DeepSpaceSchedule.kind.in_(list(_DISPATCHABLE_KINDS)),
                    )
                    .with_for_update(skip_locked=True)
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        permissions = sorted(resolve_permissions(roles=frozenset({"user"})))
        for schedule in rows:
            request_id = f"schedule-{schedule.id}-{uuid.uuid4()}"
            schedule.last_run_at = now
            schedule.last_run_id = request_id
            db.add(
                DeepSpaceScheduleRun(
                    schedule_id=schedule.id,
                    tenant_id=schedule.tenant_id,
                    user_id=schedule.user_id,
                    request_id=request_id,
                    status="queued",
                )
            )
            schedule.next_run_at = now + timedelta(minutes=schedule.interval_minutes)
            run_deepspace_task.delay(
                tenant_id=str(schedule.tenant_id),
                user_id=str(schedule.user_id),
                roles=["user"],
                permissions=permissions,
                conversation_id=str(schedule.conversation_id),
                prompt=schedule.prompt,
                client_request_id=request_id,
                thinking_enabled=True,
            )
            count += 1
        db.commit()
        return count
    finally:
        db.close()


@celery_app.task(name="deepspace.dispatch_briefing_schedules")  # type: ignore[misc]
def dispatch_briefing_schedules() -> int:
    """Run due daily_briefing schedules: morning triage + reply drafts (never sends).

    For each active daily_briefing schedule whose next_run_at is due:
    1. Build the live briefing (todos, notifications, schedules, pins,
       connected mail/calendar highlights).
    2. Create reply drafts for inbox messages (drafts only — never sends).
    3. Post a workspace notification with the briefing summary.
    4. Advance next_run_at by interval_minutes.
    """
    db = get_session_factory()()
    now = datetime.now(UTC)
    count = 0
    try:
        rows = (
            (
                db.execute(
                    select(DeepSpaceSchedule)
                    .where(
                        DeepSpaceSchedule.status == "active",
                        DeepSpaceSchedule.next_run_at <= now,
                        DeepSpaceSchedule.kind == "daily_briefing",
                    )
                    .with_for_update(skip_locked=True)
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )

        for schedule in rows:
            t_uuid = _parse_uuid(schedule.tenant_id)
            u_uuid = _parse_uuid(schedule.user_id)
            if t_uuid is None or u_uuid is None:
                continue

            # Build an AuthContext-like principal for the service layer.
            from app.auth.dependencies import AuthContext

            auth = AuthContext(
                tenant_id=t_uuid,
                user_id=u_uuid,
                roles=frozenset({"user"}),
                token_id=f"briefing-{schedule.id}",
            )

            # 1. Live briefing (includes connected mail/calendar highlights).
            briefing = None
            try:
                briefing = asyncio.run(build_live_daily_briefing(db, auth))
            except Exception:  # noqa: BLE001
                briefing = None

            # 1b. Pre-generate & persist the multi-lane OpenUI Lang briefing in Postgres
            # so opening /dashboard/briefing on any device is instantaneous (0ms wait).
            if briefing is not None:
                try:
                    from app.workspace.briefing_openui import (
                        generate_and_persist_briefing_openui,
                    )

                    asyncio.run(
                        generate_and_persist_briefing_openui(db=db, auth=auth, briefing=briefing)
                    )
                except Exception:  # noqa: BLE001 - never block notifications/advancement
                    pass

            # 2. Auto-drafts: scan the inbox and create drafts (never sends),
            # deduplicated by email message ID across repeat runs.
            drafts_created = 0
            metadata = dict(schedule.metadata_json or {})
            raw_seen_ids = metadata.get("drafted_message_ids")
            seen_ids = (
                [str(mid) for mid in raw_seen_ids if mid] if isinstance(raw_seen_ids, list) else []
            )
            seen_id_set = set(seen_ids)
            drafted_new = False
            try:
                if briefing is not None and briefing.get("recent_emails"):
                    inbox_svc = InboxCalendarService(db, auth)
                    inbox_res = asyncio.run(inbox_svc.list_inbox(limit=10))
                    messages = list((inbox_res or {}).get("messages") or [])
                    for msg in messages[:5]:
                        msg_id = str(msg.get("id") or msg.get("message_id") or "").strip()
                        if msg_id and msg_id in seen_id_set:
                            continue
                        subject = str(msg.get("subject") or "Re: Inbox item")
                        snippet = str(msg.get("snippet") or "")
                        sender = str(msg.get("from") or "")
                        try:
                            asyncio.run(
                                inbox_svc.create_draft(
                                    EmailDraftRequest(
                                        to=sender,
                                        subject=f"Re: {subject}",
                                        body=(
                                            "Auto-drafted reply from your morning briefing.\n\n"
                                            f"Original: {subject}\n{snippet}"
                                        ),
                                    )
                                )
                            )
                            drafts_created += 1
                            if msg_id:
                                seen_ids.append(msg_id)
                                seen_id_set.add(msg_id)
                                drafted_new = True
                        except Exception:  # noqa: BLE001
                            continue
            except Exception:  # noqa: BLE001
                drafts_created = 0
            if drafted_new:
                metadata["drafted_message_ids"] = seen_ids[-_MAX_DRAFTED_MESSAGE_IDS:]
                schedule.metadata_json = metadata
                flag_modified(schedule, "metadata_json")

            # 3. Post a workspace notification with the briefing summary.
            try:
                summary = (
                    briefing.get("summary")
                    if briefing
                    else "Your daily workspace briefing is ready."
                )
                if drafts_created:
                    summary = (
                        f"{summary} ({drafts_created} reply drafts prepared — "
                        "drafts only, nothing sent.)"
                    )
                idempotency_key = f"briefing-{schedule.id}-{now.strftime('%Y%m%d')}"
                existing_notif = db.execute(
                    select(UserNotification.id).where(
                        UserNotification.recipient_user_id == schedule.user_id,
                        UserNotification.idempotency_key == idempotency_key,
                    )
                ).scalar_one_or_none()
                if existing_notif is None:
                    db.add(
                        UserNotification(
                            tenant_id=schedule.tenant_id,
                            recipient_user_id=schedule.user_id,
                            event_domain="briefing",
                            event_type="daily_briefing",
                            title="Daily Briefing",
                            message=summary,
                            href="/dashboard/briefing",
                            resource_id=str(schedule.id),
                            idempotency_key=idempotency_key,
                        )
                    )
                from app.automations.services.notifications import publish_proactive_alert
                from app.core.config import get_settings

                publish_proactive_alert(
                    tenant_id=t_uuid,
                    user_id=u_uuid,
                    event_type="proactive_daily_briefing",
                    title="Your Daily Briefing is ready",
                    context_details=str(summary)[:220],
                    destination="Daily Briefing",
                    href="/dashboard/briefing",
                    db=db,
                    settings=get_settings(),
                )
            except Exception:  # noqa: BLE001
                pass

            # 4. Advance the schedule (timezone-aware when run_time is configured).
            schedule.last_run_at = now
            schedule.next_run_at = compute_next_briefing_run_at(
                now, schedule.interval_minutes, metadata
            )
            count += 1

        db.commit()
        return count
    finally:
        db.close()
