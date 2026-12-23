"""Pydantic v2 request and response schemas for AverQel workspace features."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TodoStatus = Literal["pending", "in_progress", "completed", "archived"]
TodoPriority = Literal["low", "medium", "high", "urgent"]
TodoSource = Literal["manual", "deepspace", "aevora", "mail", "briefing"]
PersonaKind = Literal["persona", "playbook"]
PersonaMode = Literal["deepspace", "aevora", "both"]
PinSurface = Literal["deepspace", "query", "aevora"]


class SubtaskItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    completed: bool = False


class WorkspaceTodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    status: TodoStatus = "pending"
    priority: TodoPriority = "medium"
    due_at: datetime | None = None
    project: str | None = Field(default=None, max_length=120)
    tags: list[str] = Field(default_factory=list, max_length=20)
    subtasks: list[SubtaskItem] = Field(default_factory=list, max_length=30)
    source: TodoSource = "manual"
    source_ref: str | None = Field(default=None, max_length=255)


class WorkspaceTodoUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    status: TodoStatus | None = None
    priority: TodoPriority | None = None
    due_at: datetime | None = None
    project: str | None = Field(default=None, max_length=120)
    tags: list[str] | None = Field(default=None, max_length=20)
    subtasks: list[SubtaskItem] | None = Field(default=None, max_length=30)


class WorkspaceTodoOut(BaseModel):
    id: str
    title: str
    description: str | None = None
    status: str
    priority: str
    due_at: str | None = None
    project: str | None = None
    tags: list[str] = Field(default_factory=list)
    subtasks: list[dict[str, Any]] = Field(default_factory=list)
    source: str
    source_ref: str | None = None
    completed_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class WorkspacePersonaCreate(BaseModel):
    kind: PersonaKind = "persona"
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    system_instructions: str = Field(min_length=1, max_length=8000)
    steps: list[str] = Field(default_factory=list, max_length=25)
    default_mode: PersonaMode = "both"
    is_active: bool = False


class WorkspacePersonaUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    system_instructions: str | None = Field(default=None, min_length=1, max_length=8000)
    steps: list[str] | None = Field(default=None, max_length=25)
    default_mode: PersonaMode | None = None
    is_active: bool | None = None


class WorkspacePinCreate(BaseModel):
    source_surface: PinSurface = "deepspace"
    conversation_id: str | None = Field(default=None, max_length=120)
    message_id: str | None = Field(default=None, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    excerpt: str = Field(min_length=1, max_length=12000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkspaceMemoryCreate(BaseModel):
    key: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=4000)
    scope: Literal["user", "session"] = "user"
    tags: list[str] = Field(default_factory=list, max_length=20)
    importance_score: float = Field(default=0.7, ge=0.0, le=1.0)


class WorkspaceMemoryUpdate(BaseModel):
    key: str | None = Field(default=None, min_length=1, max_length=200)
    value: str | None = Field(default=None, min_length=1, max_length=4000)
    tags: list[str] | None = Field(default=None, max_length=20)
    importance_score: float | None = Field(default=None, ge=0.0, le=1.0)


class WorkspaceMemoryPreferencesUpdate(BaseModel):
    automatic_capture_enabled: bool | None = None
    review_inferred_memories: bool | None = None
    memory_retrieval_enabled: bool | None = None


class EmailDraftRequest(BaseModel):
    to: str = Field(min_length=3, max_length=320)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=15000)


class EmailToTodoRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    sender: str | None = Field(default=None, max_length=320)
    snippet: str | None = Field(default=None, max_length=4000)
    message_id: str | None = Field(default=None, max_length=255)
    priority: TodoPriority = "medium"
    due_at: datetime | None = None


# ---------------------------------------------------------------------------
# Daily briefing schedule (proactive morning triage + drafts)
# ---------------------------------------------------------------------------

BriefingScheduleKind = Literal["daily_briefing"]


class BriefingScheduleCreate(BaseModel):
    name: str = Field(default="Daily Briefing", min_length=1, max_length=160)
    interval_minutes: int = Field(default=1440, ge=60, le=43_200)  # daily by default
    enabled: bool = True
    timezone: str | None = Field(default=None, max_length=64)
    run_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class BriefingScheduleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    interval_minutes: int | None = Field(default=None, ge=60, le=43_200)
    status: str | None = Field(default=None, pattern="^(active|paused)$")
    timezone: str | None = Field(default=None, max_length=64)
    run_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class BriefingScheduleOut(BaseModel):
    id: str
    name: str
    kind: str
    interval_minutes: int
    status: str
    timezone: str | None = None
    run_time: str | None = None
    next_run_at: str | None = None
    last_run_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class BriefingOpenUIStreamRequest(BaseModel):
    """Request body for streaming an OpenUI Lang Daily Briefing."""

    library_prompt: str | None = Field(default=None, max_length=40_000)
    weather_city: str | None = Field(default=None, max_length=80)
    topics: str | None = Field(default=None, max_length=200)
