# AverQel Backend Application Layout (`backend/app/`)

Architecture map of all 17 packages under `backend/app/`. Each package also has a co-located
`README.md` covering purpose, layout, public API, data models, workers, dependencies, security,
tests, and related docs.

## High-level runtime topology

- **Main API (`app/main.py`)**: FastAPI application that mounts all HTTP and WebSocket routers
  under `settings.api_prefix` (excluding `inference/` and `ingestion/`).
- **Standalone inference service (`app/inference/`)**: Separate CPU-only ONNX embedding and rerank
  FastAPI app started via `backend/scripts/start_inference.sh`
  (`uvicorn app.inference.main:app --host 0.0.0.0 --port 1011`). Deployed as its own `inference`
  service container.
- **Background workers (`app/infra/worker/`)**: Celery runtime executing tasks owned by domain
  packages (`automations`, `deepspace`, `documents`, `ingestion`, `integrations`, `query`, `system`).

## Standard domain package layout

Domain packages follow a layered structure (omitting layers they do not own):

```
<domain>/
├── __init__.py
├── README.md
├── api/            FastAPI routers
├── models/         SQLAlchemy ORM models
├── repositories/   Database query/persistence helpers
├── schemas/        Pydantic request/response models
├── services/       Business logic and external clients
└── workers/        Celery tasks
```

## Package directory (17 packages)

| Package | Responsibility | Internal layout | Mounted in `app/main.py` |
| --- | --- | --- | --- |
| `analytics/` | Read-only workspace dashboard statistics | `api/`, `schemas/`, `services/` | Yes (`/dashboard`) |
| `auth/` | Auth, sessions, OAuth, API keys, RBAC, tenancy | Flat helpers + `models/`, `repositories/`, `schemas/`, `services/` | Yes |
| `automations/` | Proactive automations, drafting, notifications, webhooks | `api/`, `models/`, `schemas/`, `services/`, `workers/` | Yes (`/automations`) |
| `browser/` | Approval-gated browser use via isolated worker | `api/`, `models/`, `services/` | Yes (`/browser`) |
| `core/` | Config, contextvars, errors, IDs, logging, middleware, shared prompts | Flat cross-cutting utilities | Direct imports |
| `deepspace/` | DeepSpace agent runtime, chats, artifacts, sandbox, schedules, memory | Layered + `integrations/`, `memory/` | Yes |
| `documents/` | Documents, collections, sharing, security, organization | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | Yes |
| `inference/` | Standalone CPU ONNX embedding and rerank service | `main.py`, `runtime.py`, `schemas/` (`__init__.py` marks boundary) | No (separate service) |
| `ingestion/` | Background extraction, chunking, and embedding pipeline | `models/`, `repositories/`, `services/`, `workers/` (no `api/`) | No (internal pipeline) |
| `integrations/` | External integrations and MCP server/tool connections | Layered + `catalog/` | Yes |
| `infra/` | Database session/model registry and Celery worker runtime (renamed from `platform/`) | `database/`, `worker/` | `get_engine` import |
| `providers/` | LLM/embedding/rerank/voice provider configs, secrets, routing | Layered + `data/` (runtime catalog shards) | Yes |
| `query/` | Grounded query, retrieval, conversations, citations | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | Yes |
| `realtime/` | Authenticated WebSocket event stream and Redis Streams bus | `api.py`, `event_bus.py` | Yes (`/realtime`) |
| `system/` | Health, admin, billing, support, storage, metrics, audit | Layered + `assets/` (runtime email logo) | Yes |
| `voice/` | Aevora live voice pipeline, sessions, workspace, and browser routes | `api/`, `schemas/`, `services/aevora/` | Yes (`/voice/aevora`) |
| `workspace/` | Todos, personas, pins, memory, Daily Briefing, inbox/calendar | `api/`, `models/`, `schemas/`, `services/`, `briefing_openui/`, `agent_tools.py` | Yes (`/workspace`) |

## Non-code files & intentional co-location

- **Moved to `backend/docs/deepspace/`**: `library_filesystem.md` and `universal_tools.md` (pure
  documentation files previously inside `backend/app/deepspace/`).
- **Kept co-located for runtime loading**:
  - `backend/app/providers/data/` (`models_catalog-00.json.gz`, `models_catalog-01.json.gz`) —
    loaded relative to `app/providers/services/models_catalog.py`.
  - `backend/app/system/assets/` (`averqel-contact-email-logo.png`) — loaded relative to
    `app/system/api/contact.py`.
- **`backend/app/workspace/briefing_openui/`**: Python subpackage (6 `.py` files), not static assets.

## Cleanup and layout decisions

- **`evaluation/`**: Removed (contained only stale `__pycache__` with no Python sources or active references).
- **`inference/`**: Added `backend/app/inference/__init__.py` documenting its standalone service boundary.
- **Tracked `__pycache__/`**: All 30 previously tracked `.pyc` files under `backend/app/` were untracked via `git rm --cached`; `backend/.gitignore` ignores them.
- **Refactored to standard layered subpackages**: `browser/`, `automations/`, and `workspace/` (`models/`, `schemas/`).
- **Renamed `platform/` -> `infra/`**: Eliminates potential shadowing of Python's stdlib `platform` module. All 265 Python files and 25 config/script/doc files updated (`app.infra.*`, `backend/scripts/start_worker.sh`, `backend/scripts/start_scheduler.sh`, `backend/pyproject.toml`).
- **Intentionally kept as-is**:
  - `core/` (360 importing files): flat cross-cutting utilities.
  - `realtime/` (14 importing files): only 2 modules (`api.py`, `event_bus.py`).
  - `ingestion/` (75 importing files): internal pipeline with no HTTP endpoints of its own.

## Future split plan for `system/`

`system/` currently spans multiple distinct concerns (69 Python files). When ready to split in
dedicated PRs (one domain per PR, keeping compatibility re-exports during migration):

1. `observability/` — `api/health.py`, `api/metrics.py`, `services/metrics_service.py`, `services/otel.py`, `services/quality_service.py`, `services/vitals_service.py`
2. `support/` — `api/support.py`, `api/support_encryption.py`, `api/contact.py`, `api/app_feedback.py`, `api/feedback.py`, related models/schemas/services
3. `notifications/` — `api/notifications.py`, `models/user_notification*.py`, `models/notification_delivery.py`, `services/user_notifications.py`, `services/smtp_client.py`, `workers/tasks_notifications.py`
4. `storage/` — `api/storage.py`, `models/storage_*.py`, `models/tenant_storage_allocation.py`, `services/storage_*.py`, `workers/tasks_retention.py`
5. `billing/` — `api/plans.py`, `models/usage_record.py`, `services/billing_service.py`, `schemas/plans.py`
6. `system/` (remaining core platform/admin) — `api/admin.py`, `api/capabilities.py`, `models/audit_log.py`, `models/break_glass_grant.py`, `models/idempotency_key.py`, `services/audit_service.py`, `services/cache_service.py`, `services/idempotency_service.py`, `services/rate_limit_service.py`, `workers/tasks_maintenance.py`

## Related docs

- [backend/app/README.md](../../app/README.md)
- [backend/docs/README.md](../README.md)
- [backend/docs/platform/03-testing.md](../platform/03-testing.md)
- [backend/docs/release/04-vps-deployment.md](../release/04-vps-deployment.md)
