"""FastAPI endpoints for AverQel Workspace features (Todos, Briefing, Memory, Inbox/Calendar, Personas, Pins)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.config import get_settings
from app.core.errors import ApiError
from app.deepspace.memory.service import MemoryService
from app.platform.database.session import get_db
from app.workspace.schemas import (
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
