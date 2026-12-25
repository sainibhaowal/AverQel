# workspace - Productivity, todos, personas, pins, memory, briefing, and inbox/calendar

## Purpose
User- and tenant-scoped workspace productivity APIs and shared agent tools: todos, personas/playbooks,
pinned items, memory preferences, connected MCP inbox/calendar actions, and the OpenUI Lang Daily
Briefing generator with PostgreSQL snapshot persistence.

## Layout
```
workspace/
├── __init__.py
├── agent_tools.py                  Shared native workspace tools used by DeepSpace and Aevora
├── api/
│   ├── __init__.py
│   └── router.py                   APIRouter (prefix /workspace)
├── models/
│   ├── __init__.py                 Re-exports all SQLAlchemy models
│   └── workspace.py                4 workspace tables (todos, personas, pins, briefing snapshots)
├── schemas/
│   ├── __init__.py                 Re-exports all Pydantic v2 schemas
│   └── workspace.py                Request/response schemas for workspace features
├── briefing_openui/                OpenUI Lang Daily Briefing subsystem
│   ├── __init__.py
│   ├── enrichment.py               Live enrichment helpers for the 7 extended briefing lanes
│   ├── lanes.py                    Multi-lane planner and namespace-safe merger
│   ├── prompt.py                   Prompt builder for Daily Briefing OpenUI Lang generation
│   ├── service.py                  SSE streaming service (parallel multi-lane + Postgres)
│   └── storage.py                  PostgreSQL snapshot persistence helpers
└── services/
    ├── __init__.py
    ├── connected_sources.py        Discovery of connected tenant/user MCP sources
    ├── inbox_calendar_service.py   Unified Mail & Calendar service over MCP/OAuth accounts
    └── service.py                  Core tenant- and user-scoped workspace services
```

## Public API / entry points
Registered in `app/main.py`: `from app.workspace.api.router import router as workspace_router` and
`app.include_router(workspace_router, prefix=settings.api_prefix)`.

Router prefix `/workspace` (`tags=["workspace"]`):
- Todos: `GET/POST /todos`, `PATCH/DELETE /todos/{todo_id}`
- Daily Briefing: `GET /briefing/summary`, `GET /briefing`, `GET /briefing/openui/latest`,
  `GET /briefing/weather`, `POST /briefing/openui/stream`,
  `GET/POST/PATCH/DELETE /briefing/schedule`
- Memory: `GET/POST /memory`, `PATCH/DELETE /memory/{memory_id}`, `GET/PUT /memory/preferences`
- Inbox & Calendar: `GET /inbox`, `POST /inbox/draft`, `POST /inbox/to-todo`, `GET /calendar`
- Personas: `GET/POST /personas`, `PATCH/DELETE /personas/{persona_id}`, `POST /personas/{persona_id}/activate`
- Pins: `GET/POST /pins`, `DELETE /pins/{pin_id}`

## Data models
Defined in `app/workspace/models.py` and registered in `app/infra/database/model_registry.py`:
- `workspace_todos` (`WorkspaceTodo`)
- `workspace_personas`
- `workspace_pins`
- `workspace_briefing_snapshots`

## Background jobs / workers
No `workers/` folder inside `workspace/`. Scheduled briefing generation is triggered by
`app/deepspace/workers/schedules.py`, which calls into `app/workspace/briefing_openui` and
`app/workspace/services`.

## Dependencies
- Imports: `app.auth.dependencies` (`AuthContext`, `get_auth_context`), `app.core.config`,
  `app.core.errors` (`ApiError`), and MCP/memory/provider helpers inside services.
- Imported by: `app/main.py`, `app/deepspace/services/chat/chat_service/`,
  `app/deepspace/workers/schedules.py`, `app/voice/api/aevora_voice_routes.py`,
  `app/voice/services/aevora_tools.py`, `app/automations/workers/tasks.py`,
  `app/infra/database/model_registry.py`.
- External: `fastapi`, `sqlalchemy`, `pydantic`.

## Security & tenancy notes
- All routes authenticate via `get_auth_context`.
- Services scope todos, personas, pins, briefings, and connected MCP source lookups by
  `tenant_id` and `user_id`.

## Tests
- `backend/tests/unit/test_briefing_openui.py`
- `backend/tests/unit/test_briefing_openui_lanes.py`
- `backend/tests/unit/test_briefing_worker.py`
- `backend/tests/unit/test_workspace_and_stream_schemas_complete.py`
- `backend/tests/unit/test_workspace_api_e2e.py`
- `backend/tests/unit/test_workspace_briefing_schedule.py`
- `backend/tests/unit/test_workspace_connected_sources.py`
- `backend/tests/unit/test_workspace_productivity.py`
- `backend/tests/unit/test_aevora_workspace_widget_save.py`

## Related docs
- [docs/workspace/README.md](../../docs/workspace/README.md)
- [docs/workspace/01-architecture-and-api.md](../../docs/workspace/01-architecture-and-api.md)
- [docs/workspace/02-data-model-and-migrations.md](../../docs/workspace/02-data-model-and-migrations.md)
- [docs/workspace/03-services-and-business-logic.md](../../docs/workspace/03-services-and-business-logic.md)
- [docs/workspace/07-security-and-tenant-isolation.md](../../docs/workspace/07-security-and-tenant-isolation.md)
- [docs/capabilities/16-daily-briefing-openui.md](../../docs/capabilities/16-daily-briefing-openui.md)
