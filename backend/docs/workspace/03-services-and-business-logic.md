# Workspace — Services and Business Logic

## `WorkspaceService` (`services/service.py`)

The core service class for todos, personas/playbooks, pins, and the base daily briefing. Instantiated per-request with `(db, tenant_id, user_id)`.

### Constructor

```python
class WorkspaceService:
    def __init__(self, db: Session, tenant_id: Any, user_id: Any):
        self.db = db
        self.tenant_id = str(tenant_id)
        self.user_id = str(user_id)
```

Both IDs are coerced to `str` — the ORM models store them as `String`, not `UUID`.

### Todos

#### `list_todos(status, priority, project, search, limit=100)`

- Builds a `SELECT` filtered by `tenant_id` + `user_id`, ordered by `created_at DESC`, limited to `min(limit, 250)`.
- Applies optional `status`, `priority`, `project` filters (skipped when value is `None` or `"all"`).
- `search` performs **in-memory** substring matching on `title`, `description`, and `project` (lowercased) — applied after the DB query, so it only searches within the returned page.
- Returns `{items: [...], counts: {total, pending, in_progress, completed}}` where counts are computed over the filtered result set.

#### `create_todo(payload: WorkspaceTodoCreate)`

- Sets `completed_at = datetime.now(UTC)` if `status == "completed"`, else `None`.
- Strips whitespace from `title`, `description`, `project`, and each tag.
- Serializes subtasks via `s.model_dump()`.
- Commits and returns `_todo_to_dict(todo)`.

#### `update_todo(todo_id, payload: WorkspaceTodoUpdate)`

- Calls `_get_owned_todo(todo_id)` — raises `ApiError(404)` if not found or not owned.
- Uses `payload.model_dump(exclude_unset=True)` to apply only provided fields.
- When `status` changes to `"completed"`, sets `completed_at`; when it changes away from `"completed"`, clears `completed_at`.
- Always updates `updated_at` to `datetime.now(UTC)`.

#### `delete_todo(todo_id)`

- Calls `_get_owned_todo(todo_id)`, deletes, commits, returns `{deleted: true, id}`.

### Personas & Playbooks

#### `list_personas(kind, include_builtin=True)`

- Queries `WorkspacePersona` filtered by tenant/user, optionally by `kind`.
- If `include_builtin`, appends matching entries from `BUILTIN_PERSONA_PRESETS` (4 presets: Executive Assistant, Deep Researcher, Senior Code Reviewer, Morning Triage Playbook) with `is_builtin: true`.
- Returns `{items: [...], active_persona: {...} | null}` where `active_persona` is the first item with `is_active: true`.

#### `get_active_persona()`

- Queries for the single active persona (`kind="persona"`, `is_active=True`) for the tenant/user.
- Returns `_persona_to_dict(row)` or `None`.
- Used by `format_active_persona_instruction()` for prompt injection.

#### `create_persona(payload: WorkspacePersonaCreate)`

- If `payload.is_active` and `payload.kind == "persona"`, calls `_deactivate_all_personas()` first (single-active invariant).
- Strips whitespace from `name`, `description`, `system_instructions`, and each step.
- Commits and returns `_persona_to_dict(row)`.

#### `activate_persona(persona_id)`

- **Builtin path:** If `persona_id` matches a `BUILTIN_PERSONA_PRESETS` entry (e.g., `preset-executive-assistant`), materializes it into a user-owned row via `create_persona` with `is_active=True`. This creates a persistent copy — the builtin preset itself is never mutated.
- **User row path:** Calls `_get_owned_persona(persona_id)`. If `kind == "persona"`, deactivates all other personas, then sets `is_active = True`. Playbooks can be activated without deactivating personas.

#### `update_persona(persona_id, payload: WorkspacePersonaUpdate)`

- Uses `exclude_unset=True`. When `is_active` is set to `True` and `kind == "persona"`, deactivates all other personas first.
- Updates `updated_at` and commits.

#### `delete_persona(persona_id)`

- Calls `_get_owned_persona(persona_id)`, deletes, commits.

### Pins

#### `list_pins(surface, search, limit=100)`

- Queries `WorkspacePin` filtered by tenant/user, ordered by `created_at DESC`, limited to `min(limit, 250)`.
- Optional `surface` filter (skipped when `None` or `"all"`).
- `search` performs in-memory substring matching on `title` and `excerpt`.
- Returns `{items: [...]}`.

#### `create_pin(payload: WorkspacePinCreate)`

- Strips whitespace from `title`, `excerpt`, and each tag.
- Stores `metadata` as `metadata_json`.
- Commits and returns `_pin_to_dict(pin)`.

#### `delete_pin(pin_id)`

- Queries by `id` + `tenant_id` + `user_id`. Raises `ApiError(404)` if not found.
- Deletes and commits.

### Daily Briefing

#### `build_daily_briefing()`

Aggregates data from multiple sources into a single briefing object:

1. **Todos:** Calls `list_todos(status="all", limit=100)`, filters to `pending`/`in_progress`, classifies into `overdue_todos` (due_at < now) and `due_today_todos` (due_at <= now+24h).
2. **Notifications:** If tenant/user IDs parse as UUIDs, queries `UserNotification` for unread, non-dismissed rows (limit 10), groups by `(title, message)` to collapse duplicates with a `count` field. Note `stats.unread_notifications` derives from these capped rows — it is not a true unread total.
3. **Schedules:** Queries all active `DeepSpaceSchedule` rows (all kinds) ordered by `next_run_at`, limit 10.
4. **MCP servers:** Queries `MCPServer` for enabled servers with mail/calendar keywords in the name.
5. **Pins:** Calls `list_pins(limit=5)`. `stats.pinned_items` is the length of this capped list, not a true pin total.
6. **Active persona:** Calls `get_active_persona()`.

Returns:

```python
{
    "generated_at": "2026-01-15T10:30:00+00:00",
    "greeting": "Daily Workspace Briefing",
    "summary": "You have 5 open tasks (2 overdue, 1 due in 24h). 3 unread notifications...",
    "stats": {
        "open_todos": 5, "overdue_todos": 2, "due_today_todos": 1,
        "unread_notifications": 3, "active_schedules": 2,
        "pinned_items": 4
    },
    "overdue_todos": [...],       # max 10
    "due_today_todos": [...],     # max 10
    "top_todos": [...],           # max 8
    "unread_notifications": [...],
    "active_schedules": [...],
    "recent_pins": [...],
    "connected_sources": ["Gmail", "Google Calendar"],
    "active_persona": {...} | None
}
```

All DB queries in the briefing are wrapped in `try/except` — failures are logged at `debug` level and the briefing returns partial data rather than raising.

### `ensure_briefing_schedule()` / `get_briefing_schedule()` / `update_briefing_schedule()` / `delete_briefing_schedule()`

These methods manage the user's proactive daily briefing schedule, stored as a `DeepSpaceSchedule` row with `kind="daily_briefing"` and `conversation_id=NULL`.

- **`get_briefing_schedule()`** — Returns the existing `daily_briefing` schedule dict, or `None` if none exists. Tenant- and user-scoped.
- **`ensure_briefing_schedule(name=None, interval_minutes=None, timezone=None, run_time=None)`** — Creates a `daily_briefing` schedule (default 1440-minute interval, `status="active"`) if none exists; `next_run_at=now` when no `run_time` is set, otherwise the next local `run_time` occurrence. **On an existing row it delegates to `update_briefing_schedule(status="active", interval_minutes=<existing or supplied>, …)`** — i.e. it re-activates a paused schedule and, because a non-`None` interval counts as a timing change, recomputes `next_run_at`. Called automatically by `build_live_daily_briefing` whenever mail/calendar sources are connected (see `build_live_daily_briefing` below), and exposed via `POST /workspace/briefing/schedule`. The REST create path for a fresh row stores `metadata{kind, auto_created: false, enabled, timezone?, run_time?}` and the prompt `"Run the daily workspace briefing: …"` (the worker ignores the stored prompt — capability 16 §5).
- **`update_briefing_schedule(status=None, interval_minutes=None, name=None, timezone=None, run_time=None)`** — Pause/resume (`status: "active"\|"paused"`), rename, or retime. Any timezone/interval/run_time change recomputes `next_run_at` via `compute_next_briefing_run_at(now, interval_minutes, metadata)` (`run_time` set → next local wall-clock occurrence, interval ignored; otherwise `now + interval`). Exposed via `PATCH /workspace/briefing/schedule`; note the router maps a swallowed service error (e.g. invalid timezone) to a misleading `404 BRIEFING_SCHEDULE_NOT_FOUND` (capability 16 §7).
- **`delete_briefing_schedule()`** — Deletes the `daily_briefing` schedule. Exposed via `DELETE /workspace/briefing/schedule` (empty 204).
- **`compute_next_briefing_run_at(now, interval_minutes, metadata)`** — Module-level helper implementing the timing rules above; timezone defaults to `UTC`, validated via `ZoneInfo`; DST gap/ambiguity is not specially handled.

All operations are wrapped in `try/except` — failures are logged at `debug` level and return `None`/`False` rather than raising. Exactly one briefing schedule per `(tenant_id, user_id)` is assumed (`scalar_one_or_none`); duplicates raise inside getters and are swallowed to `None`.

### `format_active_persona_instruction(db, tenant_id, user_id, mode="deepspace")`

Module-level function that returns a formatted system-prompt fragment for the user's active persona.

- Returns `""` if no active persona, no DB session, or the persona's `default_mode` doesn't match the requested `mode`.
- `default_mode` matching: `"both"` matches any mode; `"deepspace"` only matches `mode="deepspace"`; `"aevora"` only matches `mode="aevora"`.
- Returns a string like `"\n\nActive Workspace Persona (Precision Engineer):\nVerify every invariant with tests."`.
- All exceptions are swallowed and return `""` — prompt injection must never break the chat pipeline.

## `InboxCalendarService` (`services/inbox_calendar_service.py`)

Discovers and queries **connected MCP servers** for mail and calendar data. Does not store email/calendar data locally — all data comes from live MCP tool calls.

### Constructor

```python
class InboxCalendarService:
    def __init__(self, db: Session, auth: AuthContext):
        self.db = db
        self.auth = auth
        self.settings = get_settings()
```

### Server discovery

#### `_connected_servers()`

Queries `MCPServer` joined with `MCPConnectionPolicy`:

- `MCPServer.tenant_id == auth.tenant_id`
- `MCPServer.user_id == auth.user_id`
- `MCPServer.enabled == True`
- `MCPServer.status in ("connected", "active", "ready")`
- `MCPConnectionPolicy` is either absent (`id IS NULL`) or `default_enabled == True`
- Ordered by `created_at DESC`, limit 20

Returns `[]` on any exception (logged at debug level).

#### `_server_matches_domain(server, keywords)`

Checks if `server.name + server.provider_slug` (lowercased) contains any keyword from the tuple. Used to classify servers as mail or calendar.

### Tool discovery

#### `_find_matching_tools(domain_keywords, action_keywords)`

Iterates connected servers, reads `server.config["mcp_tools_cache"]` (a cached list of tool dicts from MCP catalog), and matches tools where:

- The combined haystack (`server name + provider_slug + tool name + tool description`) contains any domain keyword
- The tool name contains any action keyword

Returns `[(MCPServer, tool_dict), ...]`.

### Inbox

#### `list_inbox(limit=15)`

1. Finds mail servers via `_MAIL_KEYWORDS = ("gmail", "mail", "outlook", "inbox", "email")`.
2. If no servers: returns `{connected: false, servers: [], messages: [], message: "..."}`.
3. Finds matching tools via action keywords `("list_messages", "list_emails", "fetch_emails", "list_threads", "search", "list")`.
4. If no tools: returns `{connected: true, servers: [...], messages: [], message: "..."}`.
5. Calls `execute_mcp_server_tool()` with a timeout of 8 seconds, passing limit args built by `_build_limit_args()`.
6. Normalizes the result via `normalize_mcp_result_for_agent()`, extracts records via `_extract_record_list()`, and maps each to `{id, subject, from, snippet, date}` via `_normalize_email_record()`.
7. Returns `{connected: true, servers, tool_used, raw_result, messages}`.

**Timeout/error handling:** `TimeoutError` and generic exceptions return `{connected: true, messages: [], error: "..."}` — never raises.

#### `create_draft(payload: EmailDraftRequest)`

1. Finds mail servers and tools matching action keywords `("create_draft", "draft_email", "draft")`.
2. Calls `execute_mcp_server_tool()` with `{to, subject, body}` arguments.
3. Returns `{created: true, result: normalized}` or `{created: false, error/message: "..."}`.

### Calendar

#### `list_calendar_events(limit=15)`

Same pattern as `list_inbox` but with `_CALENDAR_KEYWORDS = ("calendar", "gcal", "event", "schedule")` and action keywords `("list_events", "find_event", "get_events", "list")`. Returns `{connected, servers, tool_used, raw_result, events}` where each event is `{id, summary, start, end, location}`.

### Email-to-Todo

#### `convert_email_to_todo(payload: EmailToTodoRequest)`

Creates a `WorkspaceTodo` via `WorkspaceService.create_todo()`:

- `title` = `payload.subject`
- `description` = `"From: {sender}\n{snippet}"` (omitting empty parts)
- `priority` = `payload.priority`
- `due_at` = `payload.due_at`
- `project` = `"Inbox"`
- `tags` = `["email"]`
- `source` = `"mail"`
- `source_ref` = `payload.message_id`

### `build_live_daily_briefing(db, auth)`

Module-level async function that:

1. Calls `WorkspaceService.build_daily_briefing()` for the base briefing.
2. Runs `InboxCalendarService.list_inbox(limit=6)` and `list_calendar_events(limit=6)` concurrently via `asyncio.gather` (8 s timeout each).
3. Merges results: adds `recent_emails`, `upcoming_events`, updates `connected_sources`, `stats.recent_emails`, `stats.upcoming_events`, and appends a summary sentence.
4. **Side effect:** when `connected_sources` is non-empty, calls `ensure_briefing_schedule()`. As documented under the schedule methods above, this auto-creates the schedule if missing and **re-activates a paused schedule while recomputing `next_run_at`** if one exists. Every live briefing build (`GET /briefing`, the OpenUI stream, the worker) with a connected source therefore un-pauses the schedule — current code behavior (capability 16 §5.1), to be stated plainly wherever briefing pause semantics are described.

## Daily Briefing OpenUI generation (`briefing_openui/`)

`backend/app/workspace/briefing_openui/` (`service.py`, `lanes.py`,
`enrichment.py`, `prompt.py`, `storage.py`) turns the briefing snapshot into
the persisted OpenUI Lang page rendered at `/dashboard/briefing`:

- `compact_briefing_snapshot()` bounds snapshot fields (todos ≤ 12, emails ≤ 12, etc.; persona reduced to `{name}`).
- `enrich_briefing_snapshot()` adds automations activity, memory context, drafts-ready state synchronously from the database, and weather (Open-Meteo), news, and discover items (SearXNG) concurrently; every enrichment failure degrades to an empty value independently.
- `plan_briefing_lanes()` selects among 14 lanes (summary always first; dynamic lanes by score) with per-lane component allowlists, data, and guidance; `merge_lane_programs()` namespaces lane variables, orders wide/compact lanes into `SectionGrid` rows, appends a hardcoded footer, and emits `root = BriefingPage([...])` first (forward references rely on OpenUI Lang hoisting).
- `stream_briefing_openui_events()` (SSE `meta`/`lane`/`done`/`error`) and `generate_and_persist_briefing_openui()` (worker) share lane generation: provider candidates `[0]` only, buffered per lane (temperature 0.25, reasoning disabled), no component-allowlist enforcement or retry in the backend normalizer.
- `upsert_briefing_snapshot()` / `get_latest_briefing_snapshot()` persist one row per `(tenant_id, user_id)` in `workspace_briefing_snapshots` (§02 data model); failed generation never overwrites the previous snapshot.

Legacy helpers `build_briefing_openui_messages()` and
`build_briefing_openui_snapshot_program()` in `prompt.py` have no production
caller (the live path uses `build_lane_messages()` in `lanes.py`); the
frontend-sent `library_prompt` is explicitly discarded server-side. Full
contract, lane table, API, and limitations:
[`../capabilities/16-daily-briefing-openui.md`](../capabilities/16-daily-briefing-openui.md).

## Helper functions (`inbox_calendar_service.py`)

### `_extract_json_value(raw)`

If `raw` is a string starting with `{` or `[`, attempts `json.loads`. Returns parsed value or original string.

### `_extract_record_list(normalized, preferred_keys)`

Recursively walks a nested dict/list structure (max depth 5) to find a list of dicts. Checks `preferred_keys` first at each dict level, then falls back to scanning all values. Handles MCP content wrapping like `[{"type": "text", "text": "{...}"}]`.

### `_normalize_email_record(raw, idx)`

Extracts `{id, subject, from, snippet, date}` from a raw email dict. Handles Gmail-style `payload.headers` arrays and flat header dicts. Falls back to `msg-{idx}` for missing IDs.

### `_normalize_calendar_record(raw, idx)`

Extracts `{id, summary, start, end, location}` from a raw calendar event dict. Handles `start.dateTime`/`start.date` nested structures. Falls back to `evt-{idx}` for missing IDs.

### `_build_limit_args(tool, limit)`

Inspects the tool's `inputSchema.properties` and returns `{candidate: clamped_limit}` for the first matching parameter name among `("max_results", "maxResults", "limit", "page_size", "top", "count")`. Clamps to 1–50. Returns `{}` if no matching parameter exists.
