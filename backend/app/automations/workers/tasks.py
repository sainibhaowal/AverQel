"""Celery tasks for global automation dispatch and execution."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text

from app.auth.dependencies import AuthContext
from app.automations.models.automation import Automation
from app.automations.models.automation_run import AutomationRun
from app.automations.services.notifications import (
    persist_run_notification,
    publish_proactive_alert,
    publish_run_event,
)
from app.automations.services.service import AutomationService
from app.core.config import get_settings
from app.deepspace.workers.tasks import run_deepspace_task
from app.infra.database.session import (
    get_session_factory,
    set_db_tenant_context,
    set_db_user_context,
)
from app.infra.worker.celery_app import celery_app
from app.query.services.orchestration.service import QueryService

logger = logging.getLogger(__name__)


def _new_db_session() -> Any:
    return get_session_factory()()


def _parse_uuid(value: str) -> uuid.UUID:
    return uuid.UUID(str(value))


@celery_app.task(name="automations.dispatch_due")  # type: ignore[misc]
def dispatch_due() -> int:
    """Claim due active time automations and enqueue run tasks.

    Runs once per minute via Celery Beat. The outer scan only enumerates due
    ids (no lock); each automation is then claimed per-owner with
    ``FOR UPDATE SKIP LOCKED`` so multiple beat instances never dispatch the
    same automation twice. Locking in the outer scan would make every
    per-owner re-claim skip its own lock.
    """
    db = _new_db_session()
    now = datetime.now(UTC)
    count = 0
    try:
        # Worker bypass: no tenant context on this enumeration scan. All
        # writes happen later, per-owner, under tenant+user RLS context.
        due = [
            (row.id, row.tenant_id, row.user_id)
            for row in db.execute(
                select(Automation.id, Automation.tenant_id, Automation.user_id)
                .where(
                    Automation.trigger_kind == "time",
                    Automation.status == "active",
                    Automation.next_run_at <= now,
                )
                .limit(100)
            ).all()
        ]
        db.commit()
        settings = get_settings()
        for automation_id, tenant_id_value, user_id_value in due:
            try:
                parsed_tenant_id = uuid.UUID(str(tenant_id_value))
                parsed_user_id = uuid.UUID(str(user_id_value))
                # Claim inside a per-owner session so RLS allows the update.
                with _owner_session(parsed_tenant_id, parsed_user_id) as owner_db:
                    owner_service = AutomationService(owner_db, settings)
                    candidate = owner_service.db.execute(
                        select(Automation)
                        .where(
                            Automation.id == automation_id,
                            Automation.tenant_id == parsed_tenant_id,
                            Automation.user_id == parsed_user_id,
                            Automation.trigger_kind == "time",
                            Automation.status == "active",
                            Automation.next_run_at <= now,
                        )
                        .with_for_update(skip_locked=True)
                    ).scalar_one_or_none()
                    if candidate is None:
                        continue
                    # Advance the next run before dispatching to prevent duplicates.
                    owner_service.advance_next_run(automation=candidate, now=now)
                    run = owner_service.create_run(
                        automation=candidate,
                        trigger_source="beat",
                    )
                    owner_db.commit()
                    run_id = str(run.id)
                    tenant_id = str(candidate.tenant_id)
            except Exception:  # noqa: BLE001
                logger.exception("Failed to claim automation %s", automation_id)
                continue
            try:
                run_automation_task.delay(
                    run_id=run_id,
                    tenant_id=tenant_id,
                )
                count += 1
            except Exception:  # noqa: BLE001
                logger.exception("Failed to enqueue automation run %s", run_id)
        db.commit()
        return count
    finally:
        db.close()


def _owner_session(tenant_id: uuid.UUID, user_id: uuid.UUID) -> Any:
    """Context manager yielding a DB session with owner tenant/user context set."""

    class _OwnerSession:
        def __enter__(self) -> Any:
            self.db = _new_db_session()
            self.db.execute(text("SET ROLE aks_app"))
            set_db_tenant_context(self.db, tenant_id)
            set_db_user_context(self.db, user_id)
            return self.db

        def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            try:
                if exc_type is not None:
                    self.db.rollback()
                self.db.execute(text("RESET ROLE"))
                self.db.commit()
            except Exception:  # noqa: BLE001
                try:
                    self.db.rollback()
                except Exception:  # noqa: BLE001
                    pass
            self.db.close()
            return None

    return _OwnerSession()


@celery_app.task(bind=True, name="automations.run")  # type: ignore[misc]
def run_automation_task(
    self: Any,
    *,
    run_id: str,
    tenant_id: str,
) -> str:
    """Execute a queued automation run against Query, DeepSpace, or Aevora."""
    settings = get_settings()
    parsed_tenant_id = uuid.UUID(tenant_id)
    parsed_run_id = uuid.UUID(run_id)
    session = _new_db_session()
    lock = None
    lock_key = f"automation:worker-lock:{run_id}"
    lock_token = str(getattr(getattr(self, "request", None), "id", None) or uuid.uuid4())
    lock_acquired = False
    try:
        lock = __import__("redis").Redis.from_url(settings.redis_url, decode_responses=True)
        lock_acquired = bool(lock.set(lock_key, lock_token, nx=True, ex=24 * 60 * 60))
        if not lock_acquired:
            return "already-running"

        # Automation tables use owner-only RLS (tenant + user), so locate the
        # run on the default connection role first, then bind tenant+user
        # context and drop to aks_app for the actual work.
        run = session.execute(
            select(AutomationRun).where(
                AutomationRun.id == parsed_run_id,
                AutomationRun.tenant_id == parsed_tenant_id,
            )
        ).scalar_one_or_none()
        if run is None:
            return "not-found"

        automation = session.execute(
            select(Automation).where(
                Automation.id == run.automation_id,
                Automation.tenant_id == parsed_tenant_id,
            )
        ).scalar_one_or_none()
        if automation is None:
            run.status = "failed"
            run.error = "Automation definition not found."
            run.completed_at = datetime.now(UTC)
            session.commit()
            return "failed"

        parsed_user_id = uuid.UUID(str(automation.user_id))
        session.execute(text("SET ROLE aks_app"))
        set_db_tenant_context(session, parsed_tenant_id)
        set_db_user_context(session, parsed_user_id)

        if run.status != "queued":
            return f"already-{run.status}"

        run.status = "running"
        run.started_at = datetime.now(UTC)
        session.commit()
        # Commits clear transaction-local RLS settings; rebind for execution.
        set_db_tenant_context(session, parsed_tenant_id)
        set_db_user_context(session, parsed_user_id)

        parsed_conversation_id = (
            uuid.UUID(str(automation.target_conversation_id))
            if automation.target_conversation_id
            else None
        )

        permissions = ["user"]
        roles = frozenset({"user"})
        auth = AuthContext(
            user_id=parsed_user_id,
            tenant_id=parsed_tenant_id,
            roles=roles,
            permissions=frozenset(permissions),
            token_id=f"automation-worker:{run.request_id}",
            auth_type="worker",
        )

        service = AutomationService(session, settings)
        try:
            if automation.target_product == "query":
                _execute_query(
                    session=session,
                    settings=settings,
                    auth=auth,
                    automation=automation,
                    conversation_id=parsed_conversation_id,
                )
            elif automation.target_product == "deepspace":
                if parsed_conversation_id is None:
                    parsed_conversation_id = service.ensure_automation_conversation(
                        auth=auth,
                        automation=automation,
                    )
                    session.commit()
                    set_db_tenant_context(session, parsed_tenant_id)
                    set_db_user_context(session, parsed_user_id)
                _execute_deepspace(
                    session=session,
                    settings=settings,
                    auth=auth,
                    automation=automation,
                    conversation_id=parsed_conversation_id,
                    run_request_id=run.request_id,
                )
                # DeepSpace execution continues asynchronously in deepspace.run,
                # which shares this request id and finalizes the run (status,
                # notification, next-run advance) when the turn terminates.
                session.commit()
                return "started"
            elif automation.target_product == "aevora":
                _execute_aevora(
                    session=session,
                    settings=settings,
                    auth=auth,
                    automation=automation,
                    conversation_id=parsed_conversation_id,
                )
            else:
                raise ValueError(f"Unknown target product: {automation.target_product}")

            run.status = "completed"
            run.completed_at = datetime.now(UTC)
            try:
                persist_run_notification(
                    session, automation=automation, run=run, status="completed"
                )
            except Exception:  # noqa: BLE001 - notification must not fail a finished run
                session.rollback()
                run.status = "completed"
                logger.warning("Automation completion notification failed", exc_info=True)
            session.commit()
            publish_run_event(
                settings=settings,
                automation=automation,
                run=run,
                status="completed",
                db=session,
            )
            service.advance_next_run(automation=automation)
            session.commit()
            return "completed"
        except Exception as exc:  # noqa: BLE001
            logger.exception("Automation run %s failed", run_id)
            run.status = "failed"
            run.error = str(exc)[:2000]
            run.completed_at = datetime.now(UTC)
            try:
                persist_run_notification(session, automation=automation, run=run, status="failed")
            except Exception:  # noqa: BLE001
                session.rollback()
                run.status = "failed"
                run.error = str(exc)[:2000]
                run.completed_at = datetime.now(UTC)
            session.commit()
            publish_run_event(
                settings=settings,
                automation=automation,
                run=run,
                status="failed",
                db=session,
            )
            try:
                service.advance_next_run(automation=automation)
                session.commit()
            except Exception:  # noqa: BLE001
                session.rollback()
            raise
    finally:
        try:
            session.rollback()
            session.execute(text("RESET ROLE"))
            session.commit()
        except Exception:  # noqa: BLE001
            try:
                session.rollback()
            except Exception:  # noqa: BLE001
                pass
        session.close()
        if lock_acquired and lock:
            try:
                if lock.get(lock_key) == lock_token:
                    lock.delete(lock_key)
            except Exception:  # noqa: BLE001
                pass
        if lock:
            try:
                lock.close()
            except Exception:  # noqa: BLE001
                pass


def _execute_query(
    *,
    session: Any,
    settings: Any,
    auth: AuthContext,
    automation: Automation,
    conversation_id: uuid.UUID | None,
) -> None:
    prompt = automation.target_prompt or automation.name
    query_service = QueryService(db=session, settings=settings)
    # QueryService.execute already persists the user turn and assistant
    # answer in the (possibly newly created) conversation.
    query_service.execute(
        auth=auth,
        query_text=prompt,
        top_k=5,
        filters={},
        document_ids=None,
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        collection_id=None,
        conversation_id=conversation_id,
        conversation_kind="query",
        search_mode="hybrid",
        thinking_enabled=False,
    )


def _execute_deepspace(
    *,
    session: Any,
    settings: Any,
    auth: AuthContext,
    automation: Automation,
    conversation_id: uuid.UUID | None,
    run_request_id: str,
) -> None:
    if conversation_id is None:
        raise ValueError("DeepSpace automation requires a target conversation.")
    # Share the automation run's request id so deepspace.run can finalize
    # this exact AutomationRun when the turn terminates.
    run_deepspace_task.delay(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        roles=["user"],
        permissions=["user"],
        conversation_id=str(conversation_id),
        prompt=automation.target_prompt or automation.name,
        client_request_id=run_request_id,
        thinking_enabled=True,
    )


def _execute_aevora(
    *,
    session: Any,
    settings: Any,
    auth: AuthContext,
    automation: Automation,
    conversation_id: uuid.UUID | None,
) -> None:
    from app.voice.api import aevora as aevora_api
    from app.voice.services.aevora.core.constants import (
        AEVORA_SYSTEM_IDENTITY,
    )
    from app.voice.services.aevora_sessions import AevoraSessionStore
    from app.workspace.services.service import format_active_persona_instruction

    if conversation_id is None:
        raise ValueError("Aevora automation requires a target session.")

    store = AevoraSessionStore(session, settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
    session_context_prompt = asyncio.run(store.build_voice_context_prompt(conversation_id))
    active_persona_prompt = format_active_persona_instruction(
        session, auth.tenant_id, auth.user_id, mode="aevora"
    )
    effective_system_instruction = (
        f"{AEVORA_SYSTEM_IDENTITY}\n{active_persona_prompt}{session_context_prompt}"
    )

    provider = aevora_api._select_voice_provider(
        session,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_id=None,
    )
    api_key = aevora_api.ProviderSecretService(session).get_secret_value(
        tenant_id=auth.tenant_id,
        provider_config_id=provider.id,
        secret_type="api_key",
    )

    user_text = automation.target_prompt or automation.name

    # Reuse the target session's recent transcript as conversation history.
    conversation = store._get_conversation(str(conversation_id))
    serialized = store._serialize(conversation) if conversation is not None else None
    if conversation is None:
        raise ValueError("Aevora target session not found.")
    existing_messages: list[dict[str, Any]] = (
        list(serialized.get("messages") or []) if serialized else []
    )
    history = [
        {
            "role": str(message.get("role") or "user"),
            "content": str(message.get("text") or ""),
        }
        for message in existing_messages
        if str(message.get("text") or "").strip()
    ][-12:]

    # Collect streamed sentences into a single assistant reply.
    collected: list[str] = []

    async def _run() -> None:
        async for sentence in aevora_api._stream_pipeline_reply_sentences(
            settings=settings,
            provider=provider,
            api_key=api_key,
            llm_model=None,
            system_instruction=effective_system_instruction,
            history=history,
            user_text=user_text,
            auth=auth,
            session_id=conversation_id,
        ):
            if sentence:
                collected.append(sentence)

    asyncio.run(_run())
    answer = "".join(collected).strip() or "I have processed your request."

    # Append user and assistant messages to the Aevora session.
    messages = [*existing_messages]
    messages.append({"role": "user", "text": user_text, "id": str(uuid.uuid4())})
    messages.append({"role": "assistant", "text": answer, "id": str(uuid.uuid4())})
    store.update_session(str(conversation_id), messages=messages)
    session.flush()


@celery_app.task(name="automations.check_proactive_todos")  # type: ignore[misc]
def check_proactive_todos() -> int:
    """Alert users proactively about high/urgent todos due soon or overdue.

    Runs every 15 minutes via Celery Beat. Uses Redis TTL keys to avoid
    repeating the same alert for the same task window. Persists a Notification
    Centre entry and broadcasts a proactive realtime event so Aevora can
    speak a natural reminder when voice mode is active.
    """
    from app.notifications.services.user_notifications import add_user_notification
    from app.system.services.cache_service import get_redis_client
    from app.workspace.models import WorkspaceTodo

    settings = get_settings()
    db = _new_db_session()
    now = datetime.now(UTC)
    soon = now + timedelta(hours=2)
    alerted = 0
    try:
        rows = (
            db.execute(
                select(WorkspaceTodo)
                .where(
                    WorkspaceTodo.status.in_(["pending", "in_progress"]),
                    WorkspaceTodo.priority.in_(["high", "urgent"]),
                    WorkspaceTodo.due_at.is_not(None),
                    WorkspaceTodo.due_at <= soon,
                )
                .limit(100)
            )
            .scalars()
            .all()
        )
        if not rows:
            return 0
        redis_client = None
        try:
            redis_client = get_redis_client()
        except Exception:  # noqa: BLE001
            redis_client = None

        for todo in rows:
            is_overdue = todo.due_at is not None and todo.due_at < now
            bucket = "overdue" if is_overdue else "due_soon"
            tenant_id = uuid.UUID(str(todo.tenant_id))
            user_id = uuid.UUID(str(todo.user_id))
            from app.notifications.services.quiet_hours import (
                ProactiveUrgency,
                get_user_quiet_hours,
                should_suppress_for_quiet_hours,
            )

            urgency: ProactiveUrgency = "urgent" if todo.priority == "urgent" else "routine"

            quiet_hours = get_user_quiet_hours(db, tenant_id=tenant_id, user_id=user_id)
            if should_suppress_for_quiet_hours(quiet_hours, urgency=urgency, now=now):
                logger.debug(
                    "Held proactive todo alert %s during quiet hours (urgency=%s, user=%s)",
                    todo.id,
                    urgency,
                    user_id,
                )
                continue

            dedupe_key = f"proactive:todo:{todo.id}:{bucket}:{now.strftime('%Y%m%d%H')}"
            if redis_client is not None:
                try:
                    if not redis_client.set(dedupe_key, "1", nx=True, ex=6 * 3600):
                        continue
                except Exception:  # noqa: BLE001
                    pass

            due_label = "overdue" if is_overdue else "due within the next 2 hours"
            try:
                add_user_notification(
                    db,
                    tenant_id=tenant_id,
                    recipient_user_id=user_id,
                    event_domain="workspace",
                    event_type="proactive_todo_due",
                    title=(
                        f"Overdue {todo.priority} task: {todo.title}"
                        if is_overdue
                        else f"Upcoming {todo.priority} task: {todo.title}"
                    ),
                    message=f"'{todo.title}' ({todo.priority}) is {due_label}.",
                    href="/dashboard/todos",
                    resource_id=todo.id,
                    idempotency_key=dedupe_key,
                )
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
                continue

            publish_proactive_alert(
                tenant_id=tenant_id,
                user_id=user_id,
                event_type="proactive_todo_due",
                title=todo.title,
                context_details=f"This {todo.priority}-priority task is {due_label}",
                destination="Todos",
                href="/dashboard/todos",
                extra_data={
                    "todo_id": str(todo.id),
                    "priority": todo.priority,
                    "due_bucket": bucket,
                },
                db=db,
                settings=settings,
                urgency=urgency,
            )
            alerted += 1
        return alerted
    finally:
        db.close()


def _parse_event_start(event: dict[str, Any]) -> datetime | None:
    raw_start = event.get("start") or event.get("start_time") or event.get("startTime")
    if isinstance(raw_start, dict):
        raw_start = raw_start.get("dateTime") or raw_start.get("date")
    if not raw_start or not isinstance(raw_start, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw_start.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError:
        return None


@celery_app.task(name="automations.check_proactive_meetings")  # type: ignore[misc]
def check_proactive_meetings() -> int:
    """Alert users proactively about calendar meetings starting within 30 minutes.

    Runs every 10 minutes via Celery Beat for owners with a connected calendar
    MCP server. Uses Redis TTL keys to avoid duplicate alerts for the same
    meeting window.
    """
    from app.integrations.models.mcp_server import MCPServer
    from app.notifications.services.user_notifications import add_user_notification
    from app.system.services.cache_service import get_redis_client
    from app.workspace.services.connected_sources import CALENDAR_KEYWORDS as _CALENDAR_KEYWORDS
    from app.workspace.services.inbox_calendar_service import InboxCalendarService

    settings = get_settings()
    db = _new_db_session()
    now = datetime.now(UTC)
    window_start = now - timedelta(minutes=2)
    window_end = now + timedelta(minutes=30)
    alerted = 0
    try:
        servers = (
            db.execute(select(MCPServer).where(MCPServer.enabled.is_(True)).limit(200))
            .scalars()
            .all()
        )
        owners: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for server in servers:
            if InboxCalendarService._server_matches_domain(server, _CALENDAR_KEYWORDS):
                owners.add((uuid.UUID(str(server.tenant_id)), uuid.UUID(str(server.user_id))))
        if not owners:
            return 0

        redis_client = None
        try:
            redis_client = get_redis_client()
        except Exception:  # noqa: BLE001
            redis_client = None

        for tenant_id, user_id in owners:
            auth = AuthContext(
                user_id=user_id,
                tenant_id=tenant_id,
                roles=frozenset({"user"}),
                permissions=frozenset({"user"}),
                token_id="proactive-meetings",
                auth_type="worker",
            )
            try:
                inbox_svc = InboxCalendarService(db, auth)
                result = asyncio.run(inbox_svc.list_calendar_events(limit=10))
                events = list((result or {}).get("events") or [])
            except Exception:  # noqa: BLE001
                logger.debug("Skipping proactive calendar check for %s", user_id, exc_info=True)
                continue

            for event in events:
                if not isinstance(event, dict):
                    continue
                start_dt = _parse_event_start(event)
                if start_dt is None or not (window_start <= start_dt <= window_end):
                    continue
                title = str(
                    event.get("summary") or event.get("title") or "Upcoming meeting"
                ).strip()[:160]
                event_id = str(event.get("id") or f"{title}:{start_dt.isoformat()}")
                mins_away = max(0, int((start_dt - now).total_seconds() // 60))
                from app.notifications.services.quiet_hours import (
                    ProactiveUrgency,
                    get_user_quiet_hours,
                    should_suppress_for_quiet_hours,
                )

                urgency: ProactiveUrgency = "urgent" if mins_away <= 10 else "routine"

                quiet_hours = get_user_quiet_hours(db, tenant_id=tenant_id, user_id=user_id)
                if should_suppress_for_quiet_hours(quiet_hours, urgency=urgency, now=now):
                    logger.debug(
                        "Held proactive meeting alert %s during quiet hours (urgency=%s, user=%s)",
                        event_id,
                        urgency,
                        user_id,
                    )
                    continue
                dedupe_key = f"proactive:meeting:{tenant_id}:{user_id}:{event_id}"
                if redis_client is not None:
                    try:
                        if not redis_client.set(dedupe_key, "1", nx=True, ex=6 * 3600):
                            continue
                    except Exception:  # noqa: BLE001
                        pass
                when_label = (
                    "starting right now"
                    if mins_away <= 1
                    else f"starting in about {mins_away} minutes"
                )
                try:
                    add_user_notification(
                        db,
                        tenant_id=tenant_id,
                        recipient_user_id=user_id,
                        event_domain="workspace",
                        event_type="proactive_meeting_soon",
                        title=f"Upcoming meeting: {title}",
                        message=f"'{title}' is {when_label}.",
                        href="/dashboard/inbox",
                        idempotency_key=dedupe_key[:160],
                    )
                    db.commit()
                except Exception:  # noqa: BLE001
                    db.rollback()
                    continue

                publish_proactive_alert(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    event_type="proactive_meeting_soon",
                    title=title,
                    context_details=f"This calendar meeting is {when_label}",
                    destination="Inbox & Calendar",
                    href="/dashboard/inbox",
                    extra_data={
                        "meeting_id": event_id,
                        "minutes_away": mins_away,
                    },
                    db=db,
                    settings=settings,
                    urgency=urgency,
                )
                alerted += 1
        return alerted
    finally:
        db.close()
