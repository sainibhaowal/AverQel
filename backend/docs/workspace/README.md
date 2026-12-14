# AverQel Workspace — Technical Documentation

This section documents the **Workspace Productivity** module: persistent todos, daily briefing, explicit user memory, unified mail/calendar inbox, custom personas/playbooks, pinned messages, Spotlight quick-ask, and the Aevora wake word. Every document is derived from the current source code, migrations, tests, and runtime wiring — not from stale assumptions.

## Scope

The workspace module spans three runtime surfaces:

1. **REST API** — `backend/app/workspace/api/router.py` (22 endpoints under `/api/v1/workspace`)
2. **Agent tools** — `backend/app/workspace/agent_tools.py` (6 tools shared by DeepSpace and Aevora)
3. **Client surfaces** — `frontend/app/dashboard/*` pages, `frontend/lib/workspace-api.ts`, `frontend/lib/wake-word.ts`, and Electron IPC in `applications/desktop/electron/main.cjs`

Memory persistence reuses the DeepSpace `AgentMemory` / `AgentMemoryPreferences` tables via `app.deepspace.memory.service.MemoryService`; it does **not** introduce a parallel memory store.

## Documents

| File | Content |
|---|---|
| [01-architecture-and-api.md](01-architecture-and-api.md) | Module layout, router registration, endpoint inventory, request/response schemas, validation rules |
| [02-data-model-and-migrations.md](02-data-model-and-migrations.md) | SQLAlchemy models, column types, indexes, Alembic migration `20261208_0001`, JSON payload shapes |
| [03-services-and-business-logic.md](03-services-and-business-logic.md) | `WorkspaceService`, `InboxCalendarService`, briefing aggregation, MCP tool discovery, normalization helpers |
| [04-deepspace-and-aevora-integration.md](04-deepspace-and-aevora-integration.md) | Tool definitions, DeepSpace registry contracts, Aevora tool specs, persona prompt injection, wake-word gating |
| [05-frontend-surfaces.md](05-frontend-surfaces.md) | Dashboard pages, `workspace-api.ts` client, Spotlight quick-ask, wake-word listener, Electron IPC |
| [06-testing-and-verification.md](06-testing-and-verification.md) | Unit, API e2e, and benchmark tests; commands; coverage map |
| [07-security-and-tenant-isolation.md](07-security-and-tenant-isolation.md) | Auth context, tenant/user scoping, tool permission modes, MCP policy checks, data boundaries |

## Related documentation

- Product overview: [`../capabilities/13-workspace-productivity-and-desktop.md`](../capabilities/13-workspace-productivity-and-desktop.md)
- User guide: [`../../../frontend/app/documentation/workspace-productivity/page.tsx`](../../../frontend/app/documentation/workspace-productivity/page.tsx)
- DeepSpace runtime: [`../deepspace/04-deepspace-agent-runtime.md`](../deepspace/04-deepspace-agent-runtime.md)
- Aevora voice: [`../aevora/README.md`](../aevora/README.md)
- MCP integrations: [`../capabilities/mcp/README.md`](../capabilities/mcp/README.md)
