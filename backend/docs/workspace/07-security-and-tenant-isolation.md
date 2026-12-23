# Workspace — Security and Tenant Isolation

## Authentication

Every workspace endpoint requires a valid `AuthContext` obtained via `Depends(get_auth_context)`:

```python
@router.get("/todos")
def list_workspace_todos(
    ...,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return WorkspaceService(db, auth.tenant_id, auth.user_id).list_todos(...)
```

`AuthContext` provides:

- `user_id` — UUID of the authenticated user
- `tenant_id` — UUID of the user's tenant
- `roles` — frozenset of role strings (e.g., `{"member"}`, `{"admin"}`)
- `token_id` — identifier of the auth token used

Unauthenticated requests receive `401 Unauthorized` before reaching the handler.

## Tenant and user isolation

### Database-level scoping

Every query in `WorkspaceService` filters by both `tenant_id` AND `user_id`:

```python
stmt = select(WorkspaceTodo).where(
    WorkspaceTodo.tenant_id == self.tenant_id,
    WorkspaceTodo.user_id == self.user_id,
)
```

This is enforced at the **service layer**, not just the API layer. Even if a caller bypasses the router and calls `WorkspaceService` directly with different IDs, the scoping still applies because the service constructor stores the IDs and every method uses them.

### Cross-tenant access denial

`_get_owned_todo()`, `_get_owned_persona()`, and the pin deletion query all use the same pattern:

```python
row = self.db.execute(
    select(WorkspaceTodo).where(
        WorkspaceTodo.id == str(todo_id),
        WorkspaceTodo.tenant_id == self.tenant_id,
        WorkspaceTodo.user_id == self.user_id,
    )
).scalar_one_or_none()
if row is None:
    raise ApiError(code="NOT_FOUND", message="Workspace todo not found", status_code=404)
```

A resource belonging to a different tenant or user is **indistinguishable from a nonexistent resource** — both return `404 NOT_FOUND`. This prevents existence leaks (an attacker cannot determine whether a resource ID exists in another tenant).

### Memory isolation

Memory endpoints delegate to `MemoryService` which applies the same `tenant_id` + `user_id` scoping to the `agent_memory` table. Memory items are never shared across users or tenants.

### MCP server isolation

`InboxCalendarService._connected_servers()` filters MCP servers by:

```python
MCPServer.tenant_id == self.auth.tenant_id,
MCPServer.user_id == self.auth.user_id,
MCPServer.enabled.is_(True),
MCPServer.status.in_(("connected", "active", "ready")),
```

Only the user's own connected MCP servers are queried. `MCPConnectionPolicy` can further restrict which tools are available per-user.

## Agent tool security

### DeepSpace tool registry

Workspace tools are registered in `NATIVE_TOOL_REGISTRY` with typed argument models (`WorkspaceTodosArguments`, etc.) and mode classifications:

- All seven workspace tools → `write` mode (mutate state), including `workspace_briefing` (its schedule operations create/pause/delete schedules — it was previously `read` with no parameters; it now takes `operation`/`name`/`interval_minutes` and is approval-gated like other writes) and `workspace_automations` (event confirmation additionally fails closed unless `user_confirmed=true`; see capability 14 §6/§11)

Write-mode tools get `concurrency="write_serial"` — they execute one at a time to prevent race conditions on shared state (e.g., two concurrent `workspace_todos(create)` calls).

**Briefing data-egress boundary:** OpenUI generation sends the enriched snapshot (email subjects/snippets, todo titles, memory values ≤ 220 chars, notification text) to the selected external LLM provider (`candidates[0]` only) and persists it in `workspace_briefing_snapshots` indefinitely (string tenant/user scope, no FK cascade on account deletion). There is no per-field redaction beyond length bounds. Treat provider selection for briefing generation as an egress decision (capability 16 §3.2/§11).

### Aevora tool execution

Aevora creates a **fresh database session** for each workspace tool call:

```python
if name in WORKSPACE_TOOL_NAMES:
    with _scoped_session(auth) as workspace_db:  # tenant + user RLS context
        return await execute_workspace_tool(
            db=workspace_db,
            auth=auth,
            tool_name=name,
            arguments=args,
            source_surface="aevora",
        )
```

This isolates the tool call from the voice session's database connection. The `auth` context is passed through, so tenant/user scoping is preserved.

### Tool argument validation

Both DeepSpace and Aevora validate tool arguments against typed Pydantic models before execution:

- DeepSpace: `ToolRegistry.validate()` → `ToolArguments` model validation
- Aevora: The tool definitions include JSON Schema constraints (`maxLength`, `enum`, `minimum`, `maximum`) that the LLM provider enforces

Invalid arguments raise validation errors before reaching the service layer.

### `source_surface` tracking

The `execute_workspace_tool()` function accepts a `source_surface` parameter (`"deepspace"` or `"aevora"`) that is recorded in the `source` column of created todos and the `source_surface` column of created pins. This provides an audit trail of which surface created each resource.

## Persona injection security

`format_active_persona_instruction()` is designed to **never break the chat pipeline**:

- All exceptions are caught and return `""`
- The function only reads the user's own active persona (tenant/user scoped)
- The persona's `system_instructions` are injected as a system message, not user input — they cannot override the base system policy
- Mode filtering (`default_mode`) prevents personas from leaking across surfaces

The injected content is:

```
Active Workspace Persona (Precision Engineer):
Verify every invariant with tests.
```

This is appended to the system prompt, not the user message, so it cannot be confused with user input or used for prompt injection attacks.

## MCP security

### Server discovery

`InboxCalendarService` only queries MCP servers that:

1. Belong to the authenticated user's tenant and user ID
2. Are explicitly enabled (`enabled=True`)
3. Have a connected/active/ready status
4. Are not disabled by `MCPConnectionPolicy`

### Tool execution

MCP tool calls go through `execute_mcp_server_tool()` which:

- Validates the server belongs to the user's tenant
- Checks tool permissions via the MCP connection policy
- Applies rate limiting and timeout (8 seconds for inbox/calendar)
- Normalizes results through `normalize_mcp_result_for_agent()`

### Data handling

- Email and calendar data is **never stored** in the workspace database — it is fetched live from MCP servers on each request
- Email-to-todo conversion stores only the subject, sender, snippet, and message ID — not the full email body
- The `raw_result` field in inbox/calendar responses contains the normalized MCP response for debugging, but the frontend does not display it by default

## Input validation

### Pydantic schema constraints

All request bodies are validated by Pydantic v2 schemas with strict constraints:

| Field | Constraint | Example |
|---|---|---|
| `title` | `min_length=1, max_length=300` | Prevents empty titles, limits DB column size |
| `description` | `max_length=4000` | Prevents oversized payloads |
| `tags` | `max_length=20` items | Prevents tag spam |
| `subtasks` | `max_length=30` items | Prevents deeply nested payloads |
| `system_instructions` | `min_length=1, max_length=8000` | Prevents empty or oversized prompts |
| `excerpt` | `min_length=1, max_length=12000` | Prevents oversized pin content |
| `importance_score` | `ge=0.0, le=1.0` | Prevents out-of-range scores |
| `limit` | `ge=1, le=250` (todos/pins), `ge=1, le=50` (inbox/calendar), `ge=1, le=200` (memory) | Prevents unbounded queries |

### Search safety

Search queries are used in **in-memory substring matching** (Python `in` operator on lowercased strings), not SQL `LIKE` or `ILIKE`. This prevents SQL injection via search parameters.

### JSON column safety

JSON columns (`tags_json`, `subtasks_json`, `steps_json`, `metadata_json`) are populated from validated Pydantic models — arbitrary JSON is never accepted from the client. The `metadata` field in `WorkspacePinCreate` accepts `dict[str, Any]` but is stored as-is after Pydantic serialization.

## Audit trail

### `source` and `source_ref` columns

Todos created via API default to `source="manual"`. Todos created via agent tools get `source="deepspace"` or `source="aevora"`. Email-to-todo conversions get `source="mail"` with `source_ref` set to the email message ID. This provides a basic audit trail of resource origin.

### `source_surface` on pins

Pins record which surface (`deepspace`, `query`, `aevora`) created them, enabling filtering and audit.

### `created_at` / `updated_at` timestamps

All workspace tables have `created_at` and `updated_at` timestamps (where applicable) for temporal auditing.

## Known limitations

1. **No row-level security (RLS):** Tenant isolation is enforced at the application layer, not the database layer. A SQL injection vulnerability could bypass service-layer scoping. PostgreSQL RLS policies would provide defense-in-depth.

2. **No rate limiting on workspace endpoints:** Unlike some other API groups, workspace endpoints do not have explicit rate limiting. The global API rate limiter applies, but workspace-specific limits are not configured.

3. **Search is in-memory:** The `search` parameter in `list_todos()` and `list_pins()` performs substring matching in Python after fetching results from the DB. For large datasets, this could be slow and only searches within the fetched page (not the full table).

4. **No soft delete:** Todos, personas, and pins are hard-deleted. There is no trash/undo mechanism.

5. **Memory preferences are per-user, not per-tenant:** `AgentMemoryPreferences` is scoped to `(tenant_id, user_id)` but the workspace API does not expose tenant-level memory policy controls.
