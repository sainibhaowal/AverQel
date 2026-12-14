# Workspace — Architecture and REST API

## Module layout

```
backend/app/workspace/
├── __init__.py
├── models.py                  # SQLAlchemy ORM models (WorkspaceTodo, WorkspacePersona, WorkspacePin)
├── schemas.py                 # Pydantic v2 request/response schemas
├── agent_tools.py             # Shared tool definitions + execute_workspace_tool() dispatcher
├── api/
│   ├── __init__.py
│   └── router.py              # FastAPI APIRouter (prefix=/workspace, tags=["workspace"])
└── services/
    ├── __init__.py
    ├── service.py             # WorkspaceService + format_active_persona_instruction()
    └── inbox_calendar_service.py  # InboxCalendarService + build_live_daily_briefing()
```

The router is registered in `backend/app/main.py` at line 156:

```python
app.include_router(workspace_router, prefix=settings.api_prefix)
```

With the default `api_prefix = "/api/v1"`, all endpoints live under `/api/v1/workspace/*`.

## Authentication

Every endpoint requires `AuthContext` via `Depends(get_auth_context)`. The service layer receives `auth.tenant_id` and `auth.user_id` as strings and scopes every query by both columns. See [07-security-and-tenant-isolation.md](07-security-and-tenant-isolation.md) for the full isolation model.

## Endpoint inventory (22 endpoints)

### 1. Persistent Todo & Project Workspace

| Method | Path | Handler | Service call |
|---|---|---|---|
| GET | `/workspace/todos` | `list_workspace_todos` | `WorkspaceService.list_todos` |
| POST | `/workspace/todos` | `create_workspace_todo` | `WorkspaceService.create_todo` (201) |
| PATCH | `/workspace/todos/{todo_id}` | `update_workspace_todo` | `WorkspaceService.update_todo` |
| DELETE | `/workspace/todos/{todo_id}` | `delete_workspace_todo` | `WorkspaceService.delete_todo` |

**List query parameters:** `status`, `priority`, `project`, `search`, `limit` (1–250, default 100).

**Response shape** (`list_todos`):

```json
{
  "items": [ { "id": "...", "title": "...", "status": "pending", ... } ],
  "counts": { "total": 0, "pending": 0, "in_progress": 0, "completed": 0 }
}
```

### 2. Proactive Daily Briefing

| Method | Path | Handler | Service call |
|---|---|---|---|
| GET | `/workspace/briefing` | `get_daily_briefing` | `build_live_daily_briefing(db, auth)` |

Async endpoint. Builds the base briefing from `WorkspaceService.build_daily_briefing()`, then enriches it with live MCP mail/calendar data via `InboxCalendarService.list_inbox(limit=6)` and `list_calendar_events(limit=6)` using `asyncio.gather`.

### 3. Explicit User Memory Manager

Memory endpoints delegate to `app.deepspace.memory.service.MemoryService` — the same store DeepSpace uses. There is no separate workspace memory table.

| Method | Path | Handler | Service call |
|---|---|---|---|
| GET | `/workspace/memory` | `list_user_memories` | `MemoryService.list_all_memories` or `search_memories` |
| POST | `/workspace/memory` | `create_user_memory` | `MemoryService.store_fact` (201) |
| PATCH | `/workspace/memory/{memory_id}` | `update_user_memory` | `MemoryService.update_memory` |
| DELETE | `/workspace/memory/{memory_id}` | `delete_user_memory` | `MemoryService.forget_memory` |
| GET | `/workspace/memory/preferences` | `get_memory_preferences` | `MemoryService.get_preferences` |
| PUT | `/workspace/memory/preferences` | `update_memory_preferences` | `MemoryService.update_preferences` |

**List query parameters:** `search`, `scope` (`user` | `session` | `all`), `limit` (1–200, default 50).

**Response shape** (list):

```json
{
  "items": [ { "id": "...", "key": "...", "value": "...", "scope": "user", ... } ],
  "preferences": {
    "automatic_capture_enabled": true,
    "review_inferred_memories": true,
    "memory_retrieval_enabled": true
  }
}
```

### 4. Unified Mail & Calendar Workspace

| Method | Path | Handler | Service call |
|---|---|---|---|
| GET | `/workspace/inbox` | `get_workspace_inbox` | `InboxCalendarService.list_inbox` |
| POST | `/workspace/inbox/draft` | `create_workspace_email_draft` | `InboxCalendarService.create_draft` |
| POST | `/workspace/inbox/to-todo` | `convert_email_to_todo` | `InboxCalendarService.convert_email_to_todo` (201) |
| GET | `/workspace/calendar` | `get_workspace_calendar` | `InboxCalendarService.list_calendar_events` |

**Inbox/calendar query parameters:** `limit` (1–50, default 15).

These endpoints query **connected MCP servers** (Gmail, Outlook, Google Calendar) discovered via `MCPServer` + `MCPConnectionPolicy` tables. They do not store email or calendar data locally.

### 5. Custom Personas & Reusable Playbooks / Skills

| Method | Path | Handler | Service call |
|---|---|---|---|
| GET | `/workspace/personas` | `list_workspace_personas` | `WorkspaceService.list_personas` |
| POST | `/workspace/personas` | `create_workspace_persona` | `WorkspaceService.create_persona` (201) |
| PATCH | `/workspace/personas/{persona_id}` | `update_workspace_persona` | `WorkspaceService.update_persona` |
| POST | `/workspace/personas/{persona_id}/activate` | `activate_workspace_persona` | `WorkspaceService.activate_persona` |
| DELETE | `/workspace/personas/{persona_id}` | `delete_workspace_persona` | `WorkspaceService.delete_persona` |

**List query parameters:** `kind` (`persona` | `playbook`), `include_builtin` (default `true`).

**Response shape** (list):

```json
{
  "items": [ { "id": "...", "kind": "persona", "name": "...", "is_active": false, "is_builtin": false, ... } ],
  "active_persona": { "id": "...", "name": "...", ... } | null
}
```

Builtin presets (`BUILTIN_PERSONA_PRESETS` in `service.py`) are returned with `is_builtin: true` and synthetic IDs like `preset-executive-assistant`. Activating a builtin materializes it into a user-owned row via `create_persona`.

### 6. Pinned Messages & Bookmarks

| Method | Path | Handler | Service call |
|---|---|---|---|
| GET | `/workspace/pins` | `list_workspace_pins` | `WorkspaceService.list_pins` |
| POST | `/workspace/pins` | `create_workspace_pin` | `WorkspaceService.create_pin` (201) |
| DELETE | `/workspace/pins/{pin_id}` | `delete_workspace_pin` | `WorkspaceService.delete_pin` |

**List query parameters:** `surface` (`deepspace` | `query` | `aevora` | `all`), `search`, `limit` (1–250, default 100).

## Request/response schemas (`schemas.py`)

All schemas are Pydantic v2 `BaseModel` with `Field` constraints. Key type aliases:

```python
TodoStatus   = Literal["pending", "in_progress", "completed", "archived"]
TodoPriority = Literal["low", "medium", "high", "urgent"]
TodoSource   = Literal["manual", "deepspace", "aevora", "mail", "briefing"]
PersonaKind  = Literal["persona", "playbook"]
PersonaMode  = Literal["deepspace", "aevora", "both"]
PinSurface   = Literal["deepspace", "query", "aevora"]
```

### Create schemas

| Schema | Required fields | Notable constraints |
|---|---|---|
| `WorkspaceTodoCreate` | `title` (1–300) | `description` ≤4000, `tags` ≤20, `subtasks` ≤30, `source_ref` ≤255 |
| `WorkspacePersonaCreate` | `name` (1–120), `system_instructions` (1–8000) | `description` ≤500, `steps` ≤25, `default_mode` default `"both"` |
| `WorkspacePinCreate` | `title` (1–240), `excerpt` (1–12000) | `conversation_id`/`message_id` ≤120, `tags` ≤20 |
| `WorkspaceMemoryCreate` | `key` (1–200), `value` (1–4000) | `scope` default `"user"`, `importance_score` 0.0–1.0 default 0.7 |
| `EmailDraftRequest` | `to` (3–320), `subject` (1–300), `body` (1–15000) | — |
| `EmailToTodoRequest` | `subject` (1–300) | `sender` ≤320, `snippet` ≤4000, `message_id` ≤255, `priority` default `"medium"` |

### Update schemas

`WorkspaceTodoUpdate`, `WorkspacePersonaUpdate`, and `WorkspaceMemoryUpdate` use `exclude_unset=True` semantics — only fields explicitly present in the request body are applied. `None` values for optional fields clear the column (e.g., setting `description: null` clears it).

## Error handling

The service layer raises `ApiError(code="NOT_FOUND", status_code=404)` when a resource does not exist **or** belongs to a different tenant/user — cross-tenant access is indistinguishable from a missing row (no existence leak).

Inbox/calendar endpoints catch MCP failures and return structured error payloads (`{"connected": true, "messages": [], "error": "..."}`) rather than raising HTTP 500 — the UI can display a graceful "connect your mail server" state.
