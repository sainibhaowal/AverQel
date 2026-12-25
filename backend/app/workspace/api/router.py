"""FastAPI endpoints for AverQel Workspace features (Todos, Briefing, Memory, Inbox/Calendar, Personas, Pins)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.config import get_settings
from app.core.errors import ApiError
from app.deepspace.memory.service import MemoryService
from app.infra.database.session import get_db
from app.workspace.briefing_openui import (
    get_latest_briefing_snapshot,
    stream_briefing_openui_events,
)
from app.workspace.briefing_openui.enrichment import fetch_live_weather
from app.workspace.schemas import (
    BriefingOpenUIStreamRequest,
    BriefingScheduleCreate,
    BriefingScheduleOut,
    BriefingScheduleUpdate,
    EmailDraftRequest,
    EmailToTodoRequest,
    WorkspaceMemoryCreate,
    WorkspaceMemoryPreferencesUpdate,
    WorkspaceMemoryUpdate,
    WorkspacePersonaCreate,
    WorkspacePersonaUpdate,
    WorkspacePinCreate,
    WorkspaceTodoCreate,
    WorkspaceTodoUpdate,
)
from app.workspace.services.inbox_calendar_service import (
    InboxCalendarService,
    build_live_daily_briefing,
)
from app.workspace.services.service import WorkspaceService

router = APIRouter(prefix="/workspace", tags=["workspace"])


# ----------------------------------------------------------------------
# 1. Persistent Todo & Project Workspace
# ----------------------------------------------------------------------
@router.get("/todos")
def list_workspace_todos(
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    project: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=250),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).list_todos(
        status=status, priority=priority, project=project, search=search, limit=limit
    )


@router.post("/todos", status_code=201)
def create_workspace_todo(
    payload: WorkspaceTodoCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).create_todo(payload)


@router.patch("/todos/{todo_id}")
def update_workspace_todo(
    todo_id: str,
    payload: WorkspaceTodoUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).update_todo(todo_id, payload)


@router.delete("/todos/{todo_id}")
def delete_workspace_todo(
    todo_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).delete_todo(todo_id)


# ----------------------------------------------------------------------
# 2. Proactive Daily Briefing
# ----------------------------------------------------------------------
@router.get("/briefing/summary")
def get_daily_briefing_summary(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return the DB-backed briefing summary without calling live MCP tools."""
    return WorkspaceService(db, auth.tenant_id, auth.user_id).build_daily_briefing()


@router.get("/briefing")
async def get_daily_briefing(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return await build_live_daily_briefing(db, auth)


@router.get("/briefing/openui/latest")
def get_latest_daily_briefing_openui(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any] | None:
    """Return the latest persisted OpenUI Lang Daily Briefing from Postgres, or null."""
    return get_latest_briefing_snapshot(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )


@router.get("/briefing/weather")
async def get_briefing_weather(
    city: str = Query(default="Berlin", min_length=1, max_length=80),
    _auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any] | None:
    """Return live Open-Meteo weather + 12h + 7-day forecast for the requested city."""
    return await fetch_live_weather(city)


@router.post("/briefing/openui/stream")
async def stream_daily_briefing_openui(
    payload: BriefingOpenUIStreamRequest | None = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream an OpenUI Lang Daily Briefing generated from live workspace data."""
    return StreamingResponse(
        stream_briefing_openui_events(
            db=db,
            auth=auth,
            library_prompt=payload.library_prompt if payload else None,
            weather_city=payload.weather_city if payload else None,
            topics=payload.topics if payload else None,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ----------------------------------------------------------------------
# 2b. Daily briefing schedule (proactive morning triage + drafts)
# ----------------------------------------------------------------------
@router.get("/briefing/schedule", response_model=BriefingScheduleOut | None)
def get_briefing_schedule(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> BriefingScheduleOut | None:
    """Return the user's daily_briefing schedule, if one exists."""
    schedule = WorkspaceService(db, auth.tenant_id, auth.user_id).get_briefing_schedule()
    return BriefingScheduleOut.model_validate(schedule) if schedule is not None else None


@router.post("/briefing/schedule", response_model=BriefingScheduleOut, status_code=201)
def create_briefing_schedule(
    payload: BriefingScheduleCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> BriefingScheduleOut:
    """Create (or enable) the daily_briefing schedule for proactive morning triage."""
    svc = WorkspaceService(db, auth.tenant_id, auth.user_id)
    existing = svc.get_briefing_schedule()
    if existing is not None:
        # Re-enable / retime the existing schedule instead of duplicating.
        updated = svc.update_briefing_schedule(
            status="active",
            interval_minutes=payload.interval_minutes,
            timezone=payload.timezone,
            run_time=payload.run_time,
        )
        if updated is None:
            raise ApiError(
                code="BRIEFING_SCHEDULE_ERROR",
                message="Unable to enable briefing schedule.",
                status_code=500,
            )
        return updated  # type: ignore[return-value]
    from datetime import UTC, datetime

    from app.deepspace.models.schedules.schedule import DeepSpaceSchedule

    t_uuid = auth.tenant_id
    u_uuid = auth.user_id
    try:
        t_uuid_parsed = uuid.UUID(str(t_uuid))
        u_uuid_parsed = uuid.UUID(str(u_uuid))
    except (ValueError, AttributeError) as exc:  # noqa: BLE001
        raise ApiError(
            code="INVALID_ID",
            message="Tenant or user id is not a valid UUID.",
            status_code=400,
        ) from exc
    from app.workspace.services.service import (
        _validate_tz_name,
        compute_next_briefing_run_at,
    )

    now = datetime.now(UTC)
    metadata: dict[str, Any] = {
        "kind": "daily_briefing",
        "auto_created": False,
        "enabled": payload.enabled,
    }
    if payload.timezone:
        try:
            metadata["timezone"] = _validate_tz_name(payload.timezone)
        except ValueError as exc:
            raise ApiError(
                code="INVALID_TIMEZONE",
                message=str(exc),
                status_code=422,
            ) from exc
    if payload.run_time:
        metadata["run_time"] = payload.run_time.strip()
    next_run_at = (
        compute_next_briefing_run_at(now, payload.interval_minutes, metadata)
        if metadata.get("run_time")
        else now
    )
    schedule = DeepSpaceSchedule(
        tenant_id=t_uuid_parsed,
        user_id=u_uuid_parsed,
        conversation_id=None,
        name=payload.name.strip(),
        prompt="Run the daily workspace briefing: overdue/due-today todos, unread "
        "notifications, connected mail/calendar highlights, and active schedules.",
        kind="daily_briefing",
        interval_minutes=payload.interval_minutes,
        status="active" if payload.enabled else "paused",
        next_run_at=next_run_at,
        metadata_json=metadata,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return _briefing_schedule_out(schedule)


@router.patch("/briefing/schedule", response_model=BriefingScheduleOut | None)
def update_briefing_schedule(
    payload: BriefingScheduleUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> BriefingScheduleOut | None:
    """Pause/resume, retime, or rename the daily_briefing schedule."""
    svc = WorkspaceService(db, auth.tenant_id, auth.user_id)
    result = svc.update_briefing_schedule(
        status=payload.status,
        interval_minutes=payload.interval_minutes,
        name=payload.name,
        timezone=payload.timezone,
        run_time=payload.run_time,
    )
    if result is None:
        raise ApiError(
            code="BRIEFING_SCHEDULE_NOT_FOUND",
            message="No daily briefing schedule found. Create one first.",
            status_code=404,
        )
    return result  # type: ignore[return-value]


@router.delete("/briefing/schedule", status_code=204)
def delete_briefing_schedule(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    """Delete the daily_briefing schedule."""
    svc = WorkspaceService(db, auth.tenant_id, auth.user_id)
    deleted = svc.delete_briefing_schedule()
    if not deleted:
        raise ApiError(
            code="BRIEFING_SCHEDULE_NOT_FOUND",
            message="No daily briefing schedule found.",
            status_code=404,
        )


def _briefing_schedule_out(schedule: Any) -> BriefingScheduleOut:
    meta = schedule.metadata_json if isinstance(schedule.metadata_json, dict) else {}
    return BriefingScheduleOut(
        id=str(schedule.id),
        name=schedule.name,
        kind=schedule.kind,
        interval_minutes=schedule.interval_minutes,
        status=schedule.status,
        timezone=meta.get("timezone"),
        run_time=meta.get("run_time"),
        next_run_at=schedule.next_run_at.isoformat() if schedule.next_run_at else None,
        last_run_at=schedule.last_run_at.isoformat() if schedule.last_run_at else None,
        created_at=schedule.created_at.isoformat() if schedule.created_at else None,
        updated_at=schedule.updated_at.isoformat() if schedule.updated_at else None,
    )


# ----------------------------------------------------------------------
# 3. Explicit User Memory Manager
# ----------------------------------------------------------------------
@router.get("/memory")
async def list_user_memories(
    search: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    service = MemoryService(db, get_settings())
    if search and search.strip():
        items = await service.search_memories(
            tenant_id=str(auth.tenant_id),
            user_id=str(auth.user_id),
            query=search.strip(),
            limit=limit,
        )
    else:
        items = await service.list_all_memories(
            tenant_id=str(auth.tenant_id),
            user_id=str(auth.user_id),
        )
    if scope and scope != "all":
        items = [item for item in items if item.get("scope") == scope]
    items = items[:limit]
    prefs = await service.get_preferences(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
    )
    return {"items": items, "preferences": prefs}


@router.post("/memory", status_code=201)
async def create_user_memory(
    payload: WorkspaceMemoryCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    service = MemoryService(db, get_settings())
    memory_id = await service.store_fact(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        key=payload.key.strip(),
        value=payload.value.strip(),
        scope=payload.scope,
        tags=payload.tags,
        importance_score=payload.importance_score,
        source="manual",
    )
    created = await service.get_memory(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        memory_id=memory_id,
    )
    return created or {
        "id": memory_id,
        "key": payload.key.strip(),
        "value": payload.value.strip(),
        "scope": payload.scope,
        "tags": payload.tags,
        "importance_score": payload.importance_score,
    }


@router.patch("/memory/{memory_id}")
async def update_user_memory(
    memory_id: str,
    payload: WorkspaceMemoryUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    service = MemoryService(db, get_settings())
    existing = await service.get_memory(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        memory_id=memory_id,
    )
    if existing is None:
        raise ApiError(code="NOT_FOUND", message="Memory item not found", status_code=404)
    updated = await service.update_memory(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        memory_id=memory_id,
        value=(payload.value if payload.value is not None else existing["value"]),
        scope=existing.get("scope", "user"),
        tags=payload.tags if payload.tags is not None else existing.get("tags"),
        importance_score=(
            payload.importance_score
            if payload.importance_score is not None
            else existing.get("importance_score")
        ),
    )
    if updated is None:
        raise ApiError(code="NOT_FOUND", message="Memory item not found", status_code=404)
    return updated


@router.delete("/memory/{memory_id}")
async def delete_user_memory(
    memory_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    service = MemoryService(db, get_settings())
    existing = await service.get_memory(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        memory_id=memory_id,
    )
    if existing is None:
        raise ApiError(code="NOT_FOUND", message="Memory item not found", status_code=404)
    deleted = await service.forget_memory(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        key=existing["key"],
    )
    if not deleted:
        raise ApiError(code="NOT_FOUND", message="Memory item not found", status_code=404)
    return {"deleted": True, "id": memory_id}


@router.get("/memory/preferences")
async def get_memory_preferences(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    return await MemoryService(db, get_settings()).get_preferences(
        tenant_id=str(auth.tenant_id), user_id=str(auth.user_id)
    )


@router.put("/memory/preferences")
async def update_memory_preferences(
    payload: WorkspaceMemoryPreferencesUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    return await MemoryService(db, get_settings()).update_preferences(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        automatic_capture_enabled=payload.automatic_capture_enabled,
        review_inferred_memories=payload.review_inferred_memories,
        memory_retrieval_enabled=payload.memory_retrieval_enabled,
    )


# ----------------------------------------------------------------------
# 4. Unified Mail & Calendar Workspace
# ----------------------------------------------------------------------
@router.get("/inbox")
async def get_workspace_inbox(
    limit: int = Query(default=15, ge=1, le=50),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return await InboxCalendarService(db, auth).list_inbox(limit=limit)


@router.post("/inbox/draft")
async def create_workspace_email_draft(
    payload: EmailDraftRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return await InboxCalendarService(db, auth).create_draft(payload)


@router.post("/inbox/to-todo", status_code=201)
def convert_email_to_todo(
    payload: EmailToTodoRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return InboxCalendarService(db, auth).convert_email_to_todo(payload)


@router.get("/calendar")
async def get_workspace_calendar(
    limit: int = Query(default=15, ge=1, le=50),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return await InboxCalendarService(db, auth).list_calendar_events(limit=limit)


# ----------------------------------------------------------------------
# 5. Custom Personas & Reusable Playbooks / Skills
# ----------------------------------------------------------------------
@router.get("/personas")
def list_workspace_personas(
    kind: str | None = Query(default=None),
    include_builtin: bool = Query(default=True),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).list_personas(
        kind=kind, include_builtin=include_builtin
    )


@router.post("/personas", status_code=201)
def create_workspace_persona(
    payload: WorkspacePersonaCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).create_persona(payload)


@router.patch("/personas/{persona_id}")
def update_workspace_persona(
    persona_id: str,
    payload: WorkspacePersonaUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).update_persona(persona_id, payload)


@router.post("/personas/{persona_id}/activate")
def activate_workspace_persona(
    persona_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).activate_persona(persona_id)


@router.delete("/personas/{persona_id}")
def delete_workspace_persona(
    persona_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).delete_persona(persona_id)


# ----------------------------------------------------------------------
# 6. Pinned Messages & Bookmarks
# ----------------------------------------------------------------------
@router.get("/pins")
def list_workspace_pins(
    surface: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=250),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).list_pins(
        surface=surface, search=search, limit=limit
    )


@router.post("/pins", status_code=201)
def create_workspace_pin(
    payload: WorkspacePinCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).create_pin(payload)


@router.delete("/pins/{pin_id}")
def delete_workspace_pin(
    pin_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).delete_pin(pin_id)
