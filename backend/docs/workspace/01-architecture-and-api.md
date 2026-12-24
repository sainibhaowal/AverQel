# Workspace — Architecture and REST API

## Module layout

```
backend/app/workspace/
├── __init__.py
├── models.py                  # SQLAlchemy ORM models (WorkspaceTodo, WorkspacePersona, WorkspacePin, WorkspaceBriefingSnapshot)
├── briefing_openui/           # Daily Briefing OpenUI generation (lanes, enrichment, prompt, storage, service)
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

The router is registered in `backend/app/main.py`:

```python
app.include_router(workspace_router, prefix=settings.api_prefix)
```

With the default `api_prefix = "/api/v1"`, all endpoints live under `/api/v1/workspace/*`.

## Authentication

Every endpoint requires `AuthContext` via `Depends(get_auth_context)`. The service layer receives `auth.tenant_id` and `auth.user_id` as strings and scopes every query by both columns. See [07-security-and-tenant-isolation.md](07-security-and-tenant-isolation.md) for the full isolation model.

## Endpoint inventory (31 route decorators in `api/router.py`)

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
| GET | `/workspace/briefing/summary` | `get_daily_briefing_summary` | `WorkspaceService.build_daily_briefing()` (database-only; no MCP) |
| GET | `/workspace/briefing` | `get_daily_briefing` | `build_live_daily_briefing(db, auth)` (side effect: auto-creates/re-activates the schedule when sources are connected — see below) |
| GET | `/workspace/briefing/openui/latest` | `get_latest_daily_briefing_openui` | `briefing_openui.get_latest_briefing_snapshot()` (200 with `null` when none) |
| GET | `/workspace/briefing/weather` | `get_briefing_weather` | `briefing_openui.fetch_live_weather(city)` (200 with `null` on failure; `city` query 1–80, default `Berlin`) |
| POST | `/workspace/briefing/openui/stream` | `stream_daily_briefing_openui` | `briefing_openui.stream_briefing_openui_events()` (SSE OpenUI Lang stream; failures are SSE `error` events, not HTTP codes; request body `{library_prompt? (ignored), weather_city?, topics?}`) |
| GET | `/workspace/briefing/schedule` | `get_briefing_schedule` | `WorkspaceService.get_briefing_schedule()` |
| POST | `/workspace/briefing/schedule` | `create_briefing_schedule` | `WorkspaceService.ensure_briefing_schedule()` / create `DeepSpaceSchedule(kind="daily_briefing", conversation_id=None)` (201; existing row → re-enable/re-time, `name`/`enabled=false` ignored on that branch) |
| PATCH | `/workspace/briefing/schedule` | `update_briefing_schedule` | `WorkspaceService.update_briefing_schedule()` |
| DELETE | `/workspace/briefing/schedule` | `delete_briefing_schedule` | `WorkspaceService.delete_briefing_schedule()` |

Async endpoint. Builds the base briefing from `WorkspaceService.build_daily_briefing()`, then enriches it with live MCP mail/calendar data via `InboxCalendarService.list_inbox(limit=6)` and `list_calendar_events(limit=6)` using `asyncio.gather`. When mail/calendar sources are connected, `build_live_daily_briefing` calls `ensure_briefing_schedule()` — which **auto-creates the schedule if missing, and on an existing row re-activates it (`status="active"`) and recomputes `next_run_at`** (a non-`None` interval counts as a schedule-time change). Any live briefing build with a connected source therefore silently un-pauses a paused schedule and pushes its next run forward; this is current code behavior (capability 16 §5.1), not configuration semantics.

**Briefing schedule** (`kind="daily_briefing"` on `DeepSpaceSchedule`):

| Method | Path | Behavior |
|---|---|---|
| GET | `/workspace/briefing/schedule` | Returns the user's daily_briefing schedule, or `null` if none exists. |
| POST | `/workspace/briefing/schedule` | Creates (or re-enables) a daily_briefing schedule. Body `BriefingScheduleCreate{name="Daily Briefing" ≤160, interval_minutes=1440 (60–43200), enabled=true, timezone? ≤64, run_time? HH:MM}`. Fresh row without `run_time`: `next_run_at = now` (due at next Beat minute); with `run_time`: next local occurrence. Invalid timezone → `422 INVALID_TIMEZONE`. |
| PATCH | `/workspace/briefing/schedule` | Pause/resume (`status: active\|paused`), rename, or retime (`interval_minutes`, `timezone`, `run_time`); any timing change recomputes `next_run_at`. `404 BRIEFING_SCHEDULE_NOT_FOUND` when no schedule exists **and also when the service swallows an internal error** (e.g. invalid timezone). |
| DELETE | `/workspace/briefing/schedule` | Deletes the daily_briefing schedule (empty 204). Known frontend mismatch: `deleteBriefingSchedule()` expects a JSON body and rejects on the 204 (capability 16 §7). |

Every endpoint is tenant- and user-scoped via `AuthContext`. A `DeepSpaceSchedule` row with `kind="daily_briefing"` and `conversation_id=NULL` represents the briefing schedule; regular `kind="deepspace"` schedules are unaffected.

**Native agent tool: `workspace_briefing`**

DeepSpace and Aevora can natively control the briefing and its schedule via the single `workspace_briefing` tool (mode: `write`):

| Operation | Parameters | Behavior |
|---|---|---|
| `get_briefing` | none (default) | Returns the live briefing (todos, notifications, schedules, pins, mail/calendar). |
| `get_schedule` | none | Returns the current briefing schedule or `null`. |
| `create_schedule` | `name?`, `interval_minutes?` | Creates or re-enables the schedule. |
| `pause_schedule` | none | Sets schedule status to `paused`. |
| `resume_schedule` | none | Sets schedule status to `active`. |
| `update_interval` | `interval_minutes` | Changes the repeat interval (60–43200 min). |
| `delete_schedule` | none | Deletes the schedule. |

This follows the same pattern as all other workspace tools (`workspace_todos`, `workspace_memory`, `workspace_inbox_calendar`, `workspace_personas`, `workspace_pins`, `workspace_automations`) — one tool with an `operation` parameter. All seven are mode `write` in both DeepSpace registries (approval-gated); `workspace_briefing` typed arguments are `{operation, name? ≤160, interval_minutes? 60–43200}` — the tool schema has no timezone/run_time fields (REST-only). See capability 16 §7.

**Morning triage worker:** The Celery beat task `deepspace.dispatch_briefing_schedules` (every minute) picks up active `daily_briefing` schedules whose `next_run_at` is due (`SKIP LOCKED`, limit 100). For each, it builds the live briefing, **pre-generates and persists the OpenUI snapshot** (best-effort), creates up to 5 reply drafts for recent inbox messages (**drafts only — never sends**; deduplicated by message id in schedule metadata), posts a daily `UserNotification` (idempotency `briefing-{schedule_id}-{YYYYMMDD}`), publishes a `proactive_daily_briefing` realtime alert, and advances `next_run_at` via `compute_next_briefing_run_at` — next local `run_time` when set (**interval then ignored**), otherwise `now + interval_minutes`. The stored schedule `prompt` is ignored by this worker. Regular `deepspace` schedules continue to be handled by `deepspace.dispatch_schedules` (kind-filtered). Full contract: [`../capabilities/16-daily-briefing-openui.md`](../capabilities/16-daily-briefing-openui.md).

**OpenUI generation endpoints:** `POST /workspace/briefing/openui/stream` generates the briefing page in 14 parallel lanes and streams merged-so-far code per finished lane (SSE `meta`/`lane`/`done`/`error`); the result is upserted into `workspace_briefing_snapshots` (one row per user, no history). `GET /workspace/briefing/openui/latest` returns the persisted snapshot for DB-first page loads. `get_briefing` (chat tool) returns live briefing JSON only — it never generates or persists an OpenUI program.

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
