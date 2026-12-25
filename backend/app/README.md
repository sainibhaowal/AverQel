# backend/app - AverQel backend package map

Master index for all 22 packages under `backend/app/`. Each package also has its own `README.md`
covering purpose, layout, public API, data models, workers, dependencies, security, tests, and docs.
See the full rules in [docs/architecture/engineering-standard.md](../docs/architecture/engineering-standard.md).

## Architecture at a glance

- `app/main.py` builds the main FastAPI application and registers every domain router under
  `settings.api_prefix`.
- `app/inference/` is a **standalone** FastAPI microservice (not mounted in `app/main.py`). Start it
  with `backend/scripts/start_inference.sh` (`uvicorn app.inference.main:app --port 1011`).
- Standard layered domain layout: `api/`, `models/`, `repositories/`, `schemas/`, `services/`,
  `workers/` (domains omit layers they do not own).

## Package index (22 packages)

| Package | Role | Layout style | Registered in `app/main.py` |
| --- | --- | --- | --- |
| [`analytics/`](analytics/README.md) | Read-only workspace dashboard statistics | Layered (`api`, `schemas`, `services`) | Yes (`/dashboard`) |
| [`auth/`](auth/README.md) | Authentication, sessions, OAuth, API keys, RBAC, tenancy | Mixed (flat helpers + `models`, `repositories`, `schemas`, `services`) | Yes |
| [`automations/`](automations/README.md) | Proactive automations, drafting, notifications, workers | Layered (`api`, `models`, `schemas`, `services`, `workers`) | Yes |
| [`browser/`](browser/README.md) | Browser automation actions, policy, client, API | Layered (`api`, `models`, `services`) | Yes |
| [`billing/`](billing/README.md) | Subscription plans, usage records, and billing service | Layered (`api`, `models`, `schemas`, `services`) | Yes |
| [`core/`](core/README.md) | Shared config, context, errors, IDs, logging, middleware | Flat (cross-cutting utilities) | Direct imports |
| [`deepspace/`](deepspace/README.md) | DeepSpace agent runtime, chats, artifacts, sandbox, schedules | Layered + `integrations`, `memory` | Yes |
| [`documents/`](documents/README.md) | Documents, collections, sharing, security, organization | Layered | Yes |
| [`inference/`](inference/README.md) | Standalone CPU ONNX embedding & rerank service | Standalone (`main.py`, `runtime.py`, `schemas/`) | **No** (separate process) |
| [`ingestion/`](ingestion/README.md) | Background document extraction, chunking, embedding pipeline | Layered (no `api/`) | **No** (internal pipeline) |
| [`integrations/`](integrations/README.md) | External integrations and MCP server/tool connections | Layered + `catalog/` | Yes |
| [`notifications/`](notifications/README.md) | User notifications, preferences, delivery tracking, SMTP | Layered (`api`, `models`, `schemas`, `services`, `workers`) | Yes |
| [`observability/`](observability/README.md) | Health checks, Prometheus metrics, OpenTelemetry, quality, vitals | Layered (`api`, `schemas`, `services`) | Yes |
| [`infra/`](infra/README.md) | Database session/model registry and Celery worker runtime (renamed from `platform/`) | Infra (`database/`, `worker/`) | `get_engine` import |
| [`providers/`](providers/README.md) | LLM/embedding/rerank/voice provider configs, secrets, routing | Layered + `data/` | Yes |
| [`query/`](query/README.md) | Grounded query, retrieval, conversations, citations | Layered | Yes |
| [`realtime/`](realtime/README.md) | WebSocket event stream and Redis Streams event bus | Layered (`api/`, `services/`) | Yes (`/realtime`) |
| [`storage/`](storage/README.md) | Object storage, quotas, lifecycle policies, retention workers | Layered (`api`, `models`, `services`, `workers`) | Yes |
| [`support/`](support/README.md) | Support tickets, encryption, feedback, public contact, logo asset | Layered + `assets/` | Yes |
| [`system/`](system/README.md) | Core admin, capabilities, audit, break-glass, idempotency, cache, rate limits | Layered (`api`, `models`, `repositories`, `schemas`, `services`, `workers`) | Yes |
| [`voice/`](voice/README.md) | Aevora live voice pipeline, sessions, workspace & browser routes | Layered (`api`, `schemas`, `services/aevora/`) | Yes (`/voice/aevora`) |
| [`workspace/`](workspace/README.md) | Todos, personas, pins, memory, Daily Briefing, inbox/calendar | Layered (`api`, `models`, `schemas`, `services`, `briefing_openui`, `agent_tools.py`) | Yes (`/workspace`) |

## Layout consistency review & status

| Package | Importing files | Status |
| --- | ---: | --- |
| `browser/` | 14 | **Done.** Refactored flat modules into `api/`, `models/`, and `services/`. |
| `automations/` | 17 | **Done.** Refactored flat modules into `api/`, `schemas/`, and `services/` (kept `models/`, `workers/`). |
| `workspace/` | 22 | **Done.** Moved `models.py` -> `models/workspace.py` and `schemas.py` -> `schemas/workspace.py` with package `__init__.py` re-exports. |
| `core/` | 360 | **Kept flat by design.** Cross-cutting utility modules (`config.py`, `errors.py`, etc.). |
| `ingestion/` | 75 | **Kept without `api/` by design.** Internal processing pipeline; HTTP routes belong in `documents/api/`. |
| `realtime/` | 14 | **Done.** Refactored into `api/routes.py` + `services/event_bus.py` (`api/__init__.py` re-exports `router`). Kept at root because `api/routes.py` imports `auth`, `deepspace`, `infra`, and `system`. |
| `infra/` | 265 | **Done.** Renamed from `platform/` to avoid shadowing stdlib `platform`; all 265 Python files and 25 config/script/doc files updated. |

### Safe refactoring rules (when executing any phase)
1. One package per PR/commit; never mix layout moves with behavior changes.
2. Add compatibility re-exports only temporarily if needed, update all callers in the same PR,
   then remove shims.
3. Verify Alembic model discovery in `app/infra/database/model_registry.py` whenever moving a
   `models.py` file.
4. Run `ruff check`, `mypy`, and targeted `pytest` unit tests after each package move (and
   `./backend/scripts/test-isolated.sh` for database-backed tests).

## Removed leftovers
- `backend/app/evaluation/` was empty (contained only `__pycache__`) and has been removed.
- Previously tracked `__pycache__/*.pyc` files under `backend/app/` have been untracked from git;
  `backend/.gitignore` ignores them.
