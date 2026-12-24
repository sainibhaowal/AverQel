# storage - Object storage, quotas, lifecycle, cleanup, and retention

## Purpose
Owns object storage access, tenant storage quotas/allocations, lifecycle policies, cleanup tracking,
and retention Celery workers (split out from `app/system/`).

## Layout
```
storage/
├── __init__.py
├── api/
│   ├── __init__.py
│   └── storage.py                     Storage API routes
├── models/
│   ├── __init__.py
│   ├── storage_cleanup.py             Cleanup job model
│   ├── storage_lifecycle.py           Lifecycle and quota reservation models
│   └── tenant_storage_allocation.py   Tenant storage allocation model
├── services/
│   ├── __init__.py
│   ├── storage_lifecycle.py           Lifecycle orchestration
│   ├── storage_lifecycle_adapters.py  Lifecycle storage adapters
│   ├── storage_quota.py               Quota reservation and enforcement
│   └── storage_service.py             S3/MinIO object storage client wrapper
└── workers/
    ├── __init__.py
    └── tasks_retention.py             Celery retention cleanup tasks
```

## Public API / entry points
Registered in `app/main.py`: `from app.storage.api import storage` and
`app.include_router(storage.router, prefix=settings.api_prefix)`.

## Data models
- `storage_cleanup.py`, `storage_lifecycle.py`, `tenant_storage_allocation.py`
  (registered in `app/infra/database/model_registry.py`).

## Background jobs / workers
- `app.storage.workers.tasks_retention` (registered in `app/infra/worker/celery_app.py`).

## Dependencies
- Core/infra: `app.core`, `app.infra.database`, `app.infra.worker`, `app.auth`.

## Security & tenancy notes
- Storage objects and quota reservations are strictly scoped by `tenant_id`.

## Tests
- `backend/tests/unit/test_storage_service.py`
- `backend/tests/integration/test_storage_quota_locks.py`
- `backend/tests/integration/test_retention_jobs.py`

## Related docs
- [backend/docs/storage/01-storage-backup-and-disaster-recovery.md](../../docs/storage/01-storage-backup-and-disaster-recovery.md)
- [backend/docs/storage/02-storage-retention-production-guide.md](../../docs/storage/02-storage-retention-production-guide.md)
- [backend/docs/architecture/app-layout.md](../../docs/architecture/app-layout.md)
