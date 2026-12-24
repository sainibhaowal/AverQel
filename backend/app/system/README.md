# system - Core platform administration, audit, idempotency, cache, and rate limiting

## Purpose
Slimmed core administration and cross-cutting runtime package after splitting `observability/`,
`billing/`, `notifications/`, `storage/`, and `support/` into dedicated packages.

## Layout
```
system/
├── __init__.py
├── api/
│   ├── __init__.py             Re-exports `admin`, `capabilities`
│   ├── admin.py                Platform admin routes (admin.access_router, admin.router)
│   └── capabilities.py         Public/runtime capabilities route
├── models/
│   ├── __init__.py
│   ├── audit_log.py            AuditLog model
│   ├── break_glass_grant.py    Break-glass access grant model
│   └── idempotency_key.py      Idempotency key model
├── repositories/
│   ├── __init__.py
│   ├── audit_logs.py
│   ├── base.py
│   └── idempotency_keys.py
├── schemas/
│   ├── __init__.py
│   ├── common.py
│   ├── conversation.py
│   └── errors.py
├── services/
│   ├── __init__.py
│   ├── audit_service.py
│   ├── cache_service.py
│   ├── conversation_profiles.py
│   ├── idempotency_service.py
│   └── rate_limit_service.py
└── workers/
    ├── __init__.py
    └── tasks_maintenance.py    Celery maintenance tasks
```

## Public API / entry points
Registered in `app/main.py`: `capabilities.router`, `admin.access_router`, `admin.router` under
`settings.api_prefix`.

## Data models
- `audit_log.py`, `break_glass_grant.py`, `idempotency_key.py` (registered in
  `app/infra/database/model_registry.py`).

## Background jobs / workers
- `app.system.workers.tasks_maintenance` (registered in `app/infra/worker/celery_app.py`).

## Dependencies
- Core/infra: `app.core`, `app.infra.database`, `app.infra.worker`, `app.auth`.

## Security & tenancy notes
- Admin endpoints enforce platform admin RBAC and break-glass grant controls.
- Audit logs record tenant/user actions; rate limiting and idempotency protect mutating endpoints.

## Tests
- `backend/tests/unit/test_cache_service.py`
- `backend/tests/unit/test_embedding_and_rate_limit_edges.py`
- `backend/tests/unit/test_idempotency_service.py`
- `backend/tests/unit/test_worker_tasks.py`
- `backend/tests/unit/test_capabilities_voice.py`
- `backend/tests/integration/test_admin_user_management.py`
- `backend/tests/integration/test_audit_logs_endpoint.py`
- `backend/tests/security/test_rate_limiting.py`

## Related docs
- [backend/docs/platform/06-platform-administration.md](../../docs/platform/06-platform-administration.md)
- [backend/docs/architecture/app-layout.md](../../docs/architecture/app-layout.md)
