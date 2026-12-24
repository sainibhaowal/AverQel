# billing - Plans, usage records, and billing service

## Purpose
Owns subscription plan catalog endpoints, usage record persistence, and billing calculation logic
(split out from `app/system/`).

## Layout
```
billing/
├── __init__.py
├── api/
│   ├── __init__.py
│   └── plans.py            Plan catalog and subscription endpoints
├── models/
│   ├── __init__.py
│   └── usage_record.py     SQLAlchemy model for usage records
├── schemas/
│   ├── __init__.py
│   └── plans.py            Pydantic schemas for plans
└── services/
    ├── __init__.py
    └── billing_service.py  Billing and usage helpers
```

## Public API / entry points
Registered in `app/main.py`: `from app.billing.api import plans` and
`app.include_router(plans.router, prefix=settings.api_prefix)`.

## Data models
- `usage_record.py` (registered in `app/infra/database/model_registry.py`).

## Background jobs / workers
None.

## Dependencies
- Core/infra: `app.core`, `app.infra.database`, `app.auth`.

## Security & tenancy notes
- Plan and usage endpoints use existing auth/tenant dependencies preserved from `app/system/`.

## Tests
Under `backend/tests/` (unit and integration tests covering plans and usage records).

## Related docs
- [backend/docs/architecture/app-layout.md](../../docs/architecture/app-layout.md)
- [backend/app/README.md](../README.md)
