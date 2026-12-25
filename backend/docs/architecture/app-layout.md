# AverQel Backend Application Layout (`backend/app/`)

Architecture map of all 22 packages under `backend/app/`. Each package also has a co-located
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

## Package directory (22 packages)

| Package | Responsibility | Internal layout | Mounted in `app/main.py` |
| --- | --- | --- | --- |
| `analytics/` | Read-only workspace dashboard statistics | `api/`, `schemas/`, `services/` | Yes (`/dashboard`) |
| `auth/` | Auth, sessions, OAuth, API keys, RBAC, tenancy | Flat helpers + `models/`, `repositories/`, `schemas/`, `services/` | Yes |
| `automations/` | Proactive automations, drafting, notifications, webhooks | `api/`, `models/`, `schemas/`, `services/`, `workers/` | Yes (`/automations`) |
| `billing/` | Subscription plans, usage records, and billing service | `api/`, `models/`, `schemas/`, `services/` | Yes |
| `browser/` | Approval-gated browser use via isolated worker | `api/`, `models/`, `services/` | Yes (`/browser`) |
| `core/` | Config, contextvars, errors, IDs, logging, middleware, shared prompts | Flat cross-cutting utilities | Direct imports |
| `deepspace/` | DeepSpace agent runtime, chats, artifacts, sandbox, schedules, memory | Layered + `integrations/`, `memory/` | Yes |
| `documents/` | Documents, collections, sharing, security, organization | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | Yes |
| `inference/` | Standalone CPU ONNX embedding and rerank service | `main.py`, `runtime.py`, `schemas/` (`__init__.py` marks boundary) | No (separate service) |
| `ingestion/` | Background extraction, chunking, and embedding pipeline | `models/`, `repositories/`, `services/`, `workers/` (no `api/`) | No (internal pipeline) |
| `integrations/` | External integrations and MCP server/tool connections | Layered + `catalog/` | Yes |
| `notifications/` | User notifications, preferences, delivery tracking, SMTP | `api/`, `models/`, `schemas/`, `services/`, `workers/` | Yes |
| `observability/` | Health checks, Prometheus metrics, OpenTelemetry, quality, vitals | `api/`, `schemas/`, `services/` | Yes |
| `infra/` | Database session/model registry and Celery worker runtime (renamed from `platform/`) | `database/`, `worker/` | `get_engine` import |
| `providers/` | LLM/embedding/rerank/voice provider configs, secrets, routing | Layered + `data/` (runtime catalog shards) | Yes |
| `query/` | Grounded query, retrieval, conversations, citations | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | Yes |
| `realtime/` | Authenticated WebSocket event stream and Redis Streams bus | `api/`, `services/` | Yes (`/realtime`) |
| `storage/` | Object storage, quotas, lifecycle policies, retention workers | `api/`, `models/`, `services/`, `workers/` | Yes |
| `support/` | Support tickets, encryption, feedback, public contact, logo asset | Layered + `assets/` (runtime email logo) | Yes |
| `system/` | Core admin, capabilities, audit, break-glass, idempotency, cache, rate limits | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | Yes |
| `voice/` | Aevora live voice pipeline, sessions, workspace, and browser routes | `api/`, `schemas/`, `services/aevora/` | Yes (`/voice/aevora`) |
| `workspace/` | Todos, personas, pins, memory, Daily Briefing, inbox/calendar | `api/`, `models/`, `schemas/`, `services/`, `briefing_openui/`, `agent_tools.py` | Yes (`/workspace`) |

## Non-code files & intentional co-location

- **Moved to `backend/docs/deepspace/`**: `library_filesystem.md` and `universal_tools.md` (pure
  documentation files previously inside `backend/app/deepspace/`).
- **Kept co-located for runtime loading**:
  - `backend/app/providers/data/` (`models_catalog-00.json.gz`, `models_catalog-01.json.gz`) —
    loaded relative to `app/providers/services/catalog/models_catalog.py`.
  - `backend/app/support/assets/` (`averqel-contact-email-logo.png`) — loaded relative to
    `app/support/api/contact.py` (moved from `app/system/`).
- **`backend/app/workspace/briefing_openui/`**: Python subpackage (6 `.py` files), not static assets.

## Cleanup and layout decisions

- **`evaluation/`**: Removed (contained only stale `__pycache__` with no Python sources or active references).
- **`inference/`**: Added `backend/app/inference/__init__.py` documenting its standalone service boundary.
- **Tracked `__pycache__/`**: All 30 previously tracked `.pyc` files under `backend/app/` were untracked via `git rm --cached`; `backend/.gitignore` ignores them.
- **Refactored to standard layered subpackages**: `browser/`, `automations/`, `workspace/` (`models/`, `schemas/`), and `realtime/` (`api/routes.py`, `services/event_bus.py`).
- **Renamed `platform/` -> `infra/`**: Eliminates potential shadowing of Python's stdlib `platform` module. All 265 Python files and 25 config/script/doc files updated (`app.infra.*`, `backend/scripts/start_worker.sh`, `backend/scripts/start_scheduler.sh`, `backend/pyproject.toml`).
- **Root-level placement decisions (verified by dependency graph — no cycles)**:
  - `core/` (360 importing files): shared kernel sitting alongside `infra/`. Moving it inside `system/` would create circular dependencies across the whole backend; keeping its 8 small modules flat is idiomatic.
  - `realtime/` (14 importing files): now layered (`api/routes.py`, `services/event_bus.py`). Kept at root because `api/routes.py` imports `auth`, `deepspace`, `infra`, and `system` (moving it under `infra/` would invert layering).
  - `ingestion/` (75 importing files): already follows the layered structure (`models/`, `repositories/`, `services/`, `workers/`). It is a peer pipeline imported by 8 packages and intentionally has no `api/` because uploads enter through `documents/api/`.

## Completed `system/` split

`system/` was split cleanly into 6 focused packages (preserving all table names, routes, and
Celery task names):

1. `observability/` — `api/{health,metrics}.py`, `schemas/metrics_summary.py`, `services/{metrics_service,otel,quality_service,vitals_service}.py`
2. `billing/` — `api/plans.py`, `models/usage_record.py`, `schemas/plans.py`, `services/billing_service.py`
3. `notifications/` — `api/notifications.py`, `models/{notification_delivery,user_notification,user_notification_preference}.py`, `schemas/notifications.py`, `services/{smtp_client,user_notifications}.py`, `workers/tasks_notifications.py`
4. `storage/` — `api/storage.py`, `models/{storage_cleanup,storage_lifecycle,tenant_storage_allocation}.py`, `services/{storage_lifecycle,storage_lifecycle_adapters,storage_quota,storage_service}.py`, `workers/tasks_retention.py`
5. `support/` — `api/{app_feedback,contact,feedback,support,support_encryption}.py`, `assets/averqel-contact-email-logo.png`, `models/{app_feedback,app_feedback_message,support_encryption_key,support_ticket,support_ticket_attachment,support_ticket_message}.py`, `schemas/{app_feedback,feedback,public_contact,support,support_encryption}.py`, `services/support_encryption.py`
6. `system/` (remaining core admin/platform) — `api/{admin,capabilities}.py`, `models/{audit_log,break_glass_grant,idempotency_key}.py`, `repositories/{audit_logs,base,idempotency_keys}.py`, `schemas/{common,conversation,errors}.py`, `services/{audit_service,cache_service,conversation_profiles,idempotency_service,rate_limit_service}.py`, `workers/tasks_maintenance.py`

## Related docs

- [backend/docs/architecture/engineering-standard.md](engineering-standard.md)
- [backend/app/README.md](../../app/README.md)
- [backend/docs/README.md](../README.md)
- [backend/docs/platform/03-testing.md](../platform/03-testing.md)
- [backend/docs/release/04-vps-deployment.md](../release/04-vps-deployment.md)
