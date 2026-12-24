# Workspace — Testing and Verification

## Test files

| File | Type | Marker | Tests | Coverage |
|---|---|---|---|---|
| `backend/tests/unit/test_workspace_productivity.py` | Unit (SQLite in-memory) | `unit_no_db` | 6 test functions | Service layer, tool wiring, tenant isolation, MCP normalization, persona injection |
| `backend/tests/unit/test_workspace_api_e2e.py` | API e2e (FastAPI TestClient + SQLite) | `unit_no_db` | 2 test functions | HTTP endpoints, cross-tenant isolation, persona prompt injection, benchmark |
| `backend/tests/unit/test_workspace_and_stream_schemas_complete.py` | Schema validation | `unit_no_db` | — | Pydantic schema completeness |
| `backend/tests/unit/test_aevora_workspace_widget_save.py` | Aevora widget | `unit_no_db` | — | Aevora workspace widget save flow |
| `frontend/tests/unit/features/workspace/features.test.tsx` | Frontend unit | — | — | Workspace UI components, wake word matching/listener errors, spotlight |
| `frontend/tests/unit/features/aevora/wake-word-permission.test.tsx` | Frontend unit | — | 5 tests | No startup microphone/wake-word start, explicit permission requests, denial handling, provider-refresh stability |
| `backend/tests/unit/test_briefing_openui.py` | Unit | `unit_no_db` | 5 tests | Compact-snapshot bounds, snippet cleaning, no-provider stream error, parallel stream persist (mocked lanes) |
| `backend/tests/unit/test_briefing_openui_lanes.py` | Unit | `unit_no_db` | 8 tests | Lane planning (empty → summary only; full → all 14), namespacing, `CardSection` normalization, merge root/footer, prompt scoping, thumbnail/URL helpers |
| `backend/tests/unit/test_briefing_worker.py` | Unit (SQLite) | `unit_no_db` | 3 tests | Due schedule runs, draft creation + dedupe, proactive alert, retime math (Europe/Berlin); worker OpenUI generation only incidental |
| `backend/tests/unit/test_workspace_briefing_schedule.py` | Unit | `unit_no_db` | 18 tests | Schedule get/ensure/pause/resume/retime/delete, tenant isolation, agent-tool ops, registry mode `write`/`write_serial` |
| `frontend/tests/unit/features/openui/briefing-openui.test.tsx` | Frontend unit | — | 2 tests | Library root `BriefingPage`, required component subset, generated prompt contents (subset omits several real components) |
| `frontend/e2e/briefing-schedule.spec.ts` | Browser e2e (route-mocked) | — | 1 test | Enable → Pause → Resume → Remove via accessible names; does not mock/assert `openui/latest` or `openui/stream` |

Related suites outside the workspace folder: automations
(`test_automations_*.py`, `test_proactive_automations.py`, integration
`test_automations_crud.py`), browser (`test_browser_policy.py`,
`test_browser_service.py`, frontend panel/workspace-tabs tests) — see
capabilities 14 §13, 15 §10, 16 §13 for coverage and explicit untested paths.

## `test_workspace_productivity.py`

### `test_workspace_todos_crud_and_tenant_isolation()`

- Creates a todo via `WorkspaceService.create_todo()`
- Lists todos and verifies counts
- Attempts cross-user access (different `user_id`, same `tenant_id`) — verifies `ApiError(404)`
- Updates todo status to `completed`, verifies `completed_at` is set
- Deletes todo, verifies removal

### `test_workspace_personas_activation_and_pins()`

- Creates a persona with `is_active=False`
- Activates it via `activate_persona()`
- Verifies `get_active_persona()` returns it
- Creates a second persona, activates it — verifies first is deactivated (single-active invariant)
- Creates a playbook, activates it — verifies persona remains active (playbooks don't deactivate personas)
- Creates and deletes a pin

### `test_daily_briefing_aggregation()`

- Creates todos with various due dates (overdue, due-today, future, no due date)
- Creates pins
- Activates a persona
- Calls `build_daily_briefing()` and verifies:
  - `stats.open_todos` count
  - `stats.overdue_todos` count
  - `stats.due_today_todos` count
  - `stats.pinned_items` count
  - `active_persona` is present
  - `overdue_todos` and `due_today_todos` lists are populated correctly

### `test_deepspace_and_aevora_workspace_tools_and_prompts()` (async)

- Verifies all 7 workspace tools are in `WORKSPACE_TOOL_NAMES` (incl. `workspace_automations`)
- Verifies `NATIVE_TOOL_REGISTRY` has typed argument models for all 7 tools (all mode `write` including `workspace_briefing`, which gained `operation`/`name`/`interval_minutes` arguments)
- Verifies `_TOOL_MODES` classification (read vs write)
- Calls `execute_workspace_tool()` for each tool with various operations
- Verifies `gemini_tool_declarations()` and `openai_tool_declarations()` include workspace tools
- Verifies `format_active_persona_instruction()` returns correct prompt for both `mode="deepspace"` and `mode="aevora"`
- Verifies mode filtering: persona with `default_mode="deepspace"` is NOT injected into Aevora prompts

### `test_inbox_calendar_mcp_record_normalization()`

- Tests `_normalize_email_record()` with Gmail-style `payload.headers` arrays
- Tests `_normalize_email_record()` with flat header dicts
- Tests `_normalize_calendar_record()` with `start.dateTime`/`start.date` structures
- Tests `_extract_record_list()` with nested MCP content wrapping
- Tests `_build_limit_args()` with various tool schema parameter names

### `test_voice_options_fallback_prevents_503(monkeypatch)`

- Tests Aevora voice options endpoint fallback behavior

### `test_mcp_broker_synonym_search_and_inline_schema()`

- Tests MCP broker tool search with synonym matching
- Tests inline schema generation

## `test_workspace_api_e2e.py`

### `test_workspace_http_endpoints_end_to_end(monkeypatch)`

Full HTTP-level test using FastAPI `TestClient` with SQLite in-memory database:

1. **Todos CRUD:** POST create → GET list → PATCH update (cross-user 404 check) → DELETE
2. **Personas:** POST create → POST activate → verify `format_active_persona_instruction()` for both DeepSpace and Aevora modes
3. **Pins:** POST create → verify in briefing → DELETE
4. **Briefing:** GET → verify stats (open_todos, due_today_todos, pinned_items, active_persona)
5. **Inbox/Calendar:** GET inbox (connected=false) → GET calendar (connected=false) → POST email-to-todo → verify source="mail"
6. **Memory:** PUT preferences → GET memory → verify preferences reflected

### `test_workspace_end_to_end_benchmark()`

Performance benchmark using `WorkspaceService` directly:

- 100 todo creates — asserts avg < 25ms per create
- 1 list query (100 items) — asserts < 50ms
- 20 briefing aggregations — asserts avg < 25ms per briefing

## Running tests

### Database-free unit tests (no PostgreSQL required)

```bash
cd backend
pytest -m unit_no_db tests/unit/test_workspace_productivity.py -v
pytest -m unit_no_db tests/unit/test_workspace_api_e2e.py -v
```

### With database isolation (full integration)

```bash
cd backend
./scripts/test-isolated.sh tests/unit/test_workspace_productivity.py tests/unit/test_workspace_api_e2e.py
```

The isolated runner creates disposable PostgreSQL + Redis containers and removes them on exit. Never point tests at active development/staging/production databases.

### Frontend tests

```bash
cd frontend
pnpm test tests/unit/features/workspace/features.test.tsx
```

## Coverage map

| Code path | Test coverage |
|---|---|
| `WorkspaceService.list_todos()` | ✅ `test_workspace_todos_crud_and_tenant_isolation` |
| `WorkspaceService.create_todo()` | ✅ Same + benchmark |
| `WorkspaceService.update_todo()` | ✅ Same |
| `WorkspaceService.delete_todo()` | ✅ Same |
| `WorkspaceService.list_personas()` | ✅ `test_workspace_personas_activation_and_pins` |
| `WorkspaceService.create_persona()` | ✅ Same |
| `WorkspaceService.activate_persona()` | ✅ Same (including builtin materialization) |
| `WorkspaceService.update_persona()` | ⚠️ Partial (not explicitly tested) |
| `WorkspaceService.delete_persona()` | ✅ Same |
| `WorkspaceService.list_pins()` | ✅ `test_workspace_personas_activation_and_pins` |
| `WorkspaceService.create_pin()` | ✅ Same |
| `WorkspaceService.delete_pin()` | ✅ Same |
| `WorkspaceService.build_daily_briefing()` | ✅ `test_daily_briefing_aggregation` |
| `format_active_persona_instruction()` | ✅ `test_deepspace_and_aevora_workspace_tools_and_prompts` + e2e |
| `InboxCalendarService.list_inbox()` | ⚠️ Partial (normalization tested, MCP call not integration-tested) |
| `InboxCalendarService.create_draft()` | ⚠️ Partial |
| `InboxCalendarService.list_calendar_events()` | ⚠️ Partial |
| `InboxCalendarService.convert_email_to_todo()` | ✅ e2e test |
| `build_live_daily_briefing()` | ⚠️ Partial (base briefing tested, live enrichment not) |
| `execute_workspace_tool()` — all 7 tools | ✅ `test_deepspace_and_aevora_workspace_tools_and_prompts` |
| Briefing OpenUI lanes/merge/compact | ✅ `test_briefing_openui.py`, `test_briefing_openui_lanes.py` (mocked providers; no real-DB storage or HTTP-route coverage) |
| Briefing schedule service + worker | ✅ `test_workspace_briefing_schedule.py`, `test_briefing_worker.py` (worker snapshot persistence not asserted) |
| DeepSpace tool registry contracts | ✅ Same |
| Aevora tool declarations | ✅ Same |
| Persona mode filtering | ✅ Same |
| All 22 HTTP endpoints | ✅ `test_workspace_http_endpoints_end_to_end` |
| Cross-tenant isolation | ✅ Both test files |
| Wake word detection | ✅ `frontend/tests/unit/features/workspace/features.test.tsx` |
| Wake word / microphone permission lifecycle | ✅ `frontend/tests/unit/features/aevora/wake-word-permission.test.tsx` |

## Known gaps

- `WorkspaceService.update_persona()` is not explicitly tested (only create/activate/delete are).
- `InboxCalendarService` MCP tool calls are not integration-tested against real MCP servers — only the normalization helpers are unit-tested.
- `build_live_daily_briefing()` live enrichment (MCP mail/calendar merge) is not tested with mocked MCP responses.
- The benchmark test uses SQLite, not PostgreSQL — production performance may differ.
