# infra - Shared database and Celery infrastructure

## Purpose

Cross-feature infrastructure used by every other app package: the SQLAlchemy engine/session
layer (with PostgreSQL role and tenant/user RLS context), the declarative `Base`, the ORM model
registry used for discovery, and the single Celery application (queues, routes, beat schedule).
Contains no HTTP routes and no tables of its own.

## Layout

```
infra/
├── __init__.py              # docstring only
├── database/
│   ├── __init__.py          # re-exports Base, SessionLocal, get_db, get_engine, get_session_factory, reset_db_state, set_db_tenant_context
│   ├── base.py              # Base(DeclarativeBase)
│   ├── session.py           # engine/session factory, managed_db_session, get_db, tenant/user context helpers
│   └── model_registry.py    # imports every feature-owned ORM model (noqa F401) for SQLAlchemy/Alembic discovery; has __all__
└── worker/
    ├── __init__.py
    └── celery_app.py        # `celery_app` (Celery "aks-worker"), task_routes, beat_schedule
```

## Public API / entry points

No routers. Not registered in `app/main.py` except that `main.py` imports
`app.infra.database.session.get_engine`.

- `get_engine()` / `get_session_factory()` - `lru_cache`d; `create_engine(settings.database_url, pool_pre_ping=True, pool_recycle=1800, pool_use_lifo=True, ...)`; sessions use `autocommit=False, autoflush=False, expire_on_commit=False`.
- `get_db()` - FastAPI dependency yielding a session from `managed_db_session()`.
- `managed_db_session()` (in `session.py`, not re-exported by `__init__`) - context manager for non-request code (used by `system/workers/tasks_notifications.py` and some query/deepspace code).
- `SessionLocal()` - compatibility alias for `get_session_factory()()`; it does NOT apply `SET ROLE`.
- `set_db_tenant_context(db, tenant_id)` / `set_db_user_context(db, user_id)` - `set_config('app.tenant_id' | 'app.user_id', ..., true)` (transaction-local) for RLS policies. `set_db_user_context` is in `session.py` but not in `database/__init__`.
- `reset_db_state()` - clears the cached engine and factory (used by tests).
- `celery_app` in `worker/celery_app.py`; it also imports `model_registry` so all models are mapped in workers.

## Data models

None owned. `Base` is the shared declarative base; `model_registry.py` only imports models owned by
`auth`, `automations`, `browser`, `deepspace`, `documents`, `integrations`, `providers`, `query`,
`system` and others so metadata is complete (a new model must be added there to be discovered).

## Background jobs / workers

`celery_app` (broker and result backend = `settings.redis_url`; JSON serialization; UTC;
`task_always_eager=settings.celery_task_always_eager`; default queue `ingestion_light`).

- `include=` lists the task modules of ingestion, documents, system, integrations, deepspace, query and automations workers.
- Queues seen in `task_routes`: `ingestion_heavy`, `ingestion_light`, `maintenance`, `collection_push`, `mcp_catalog`, `deepspace`, `deepspace_control`, `library_uploads`, `library_extraction`, `dataset_indexing`, `media_derivatives`, `grounded_query_datasets`.
- `beat_schedule` (20 entries) includes `maintenance-heartbeat` (every 5 min), `maintenance-retention-cleanup` (02:00), the `notifications-*` jobs, `maintenance-storage-cleanup`, `maintenance-storage-retention-scan`, documents/connector/MCP jobs, `deepspace-dispatch-*` and `automations-*` jobs. See the file for exact crontabs.

## Dependencies

- Imports: `app.core.config` (`get_settings`), `app.observability.services.metrics_service` (checkout-duration histogram in `session.py`), and every feature's `models` (via `model_registry`) and worker modules (via Celery `include`).
- Imported by: ~44 import lines in `app.system` plus most feature packages (`auth`, `deepspace`, `documents`, `ingestion`, `integrations`, `providers`, `query`, `analytics`, `realtime`, `voice`, `workspace`, `automations`, `core`) and `main.py`.
- External: SQLAlchemy, PostgreSQL (role `aks_app`), Celery, Redis.
- Settings: `database_url`, `database_pool_size`, `database_max_overflow`, `database_pool_timeout_seconds`, `database_statement_timeout_seconds`, `database_lock_timeout_seconds`, `redis_url`, `celery_task_always_eager`.

## Security & tenancy notes

- `managed_db_session()` runs `SET ROLE aks_app` first, so queries execute under the restricted application role (RLS applies), then sets transaction-local `statement_timeout` and `lock_timeout`. On exit it rolls back, runs `RESET ROLE` and commits, and closes the session. Callers must commit explicitly.
- Tenant/user isolation relies on callers invoking `set_db_tenant_context` / `set_db_user_context`; the helpers use `set_config(..., true)`, so the value is scoped to the current transaction.
- Tenant context is not set automatically by `get_db()`.

## Tests

No dedicated folder. Covered indirectly across `backend/tests/` (e.g. `tests/integration/test_provider_tenant_boundary.py`, `tests/unit/test_backup_retention.py`; database-backed tests run via `./backend/scripts/test-isolated.sh`).

## Related docs

- [docs/infra/01-api-reliability.md](../../docs/infra/01-api-reliability.md)
- [docs/infra/03-testing.md](../../docs/infra/03-testing.md)
- [docs/security/isolated-test-runs.md](../../docs/security/isolated-test-runs.md)
- [docs/infra/06-platform-administration.md](../../docs/infra/06-platform-administration.md)
