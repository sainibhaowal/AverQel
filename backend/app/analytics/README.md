# analytics - Workspace dashboard statistics

## Purpose
Read-only aggregation endpoints that feed the workspace dashboard and grounded-query status UI
(document counts, query counts, storage, jobs, provider runtime, collections, activity trends).

## Layout
```
analytics/
├── __init__.py
├── api/dashboard.py              Router (prefix /dashboard); api/__init__.py exports `dashboard`
├── schemas/dashboard.py          Pydantic response models (schemas/__init__.py empty)
└── services/dashboard_service.py DashboardService (services/__init__.py empty)
```

## Public API / entry points
Registered in `app/main.py`: `from app.analytics.api import dashboard` and
`app.include_router(dashboard.router, prefix=settings.api_prefix)`.
Router prefix `/dashboard`:
- `GET /stats` -> `DashboardStatsResponse` (total_documents, total_queries, storage_used_bytes, active_jobs)
- `GET /overview` -> `DashboardOverviewResponse` (stats, document breakdown, recent documents, provider
  runtimes, collections, recent activity, 7-day activity and provider trends)
- `GET /query-stats` -> `DashboardQueryStatsResponse` (stats, breakdown, provider runtimes)

## Data models
None (no tables owned). Reads `Document`, `Query`, `AuditLog`, `ProviderHealthCheck` and uses
repositories from documents, ingestion and providers.

## Background jobs / workers
None.

## Dependencies
- Imports: `app.auth.dependencies`, `app.auth.tenancy`, `app.core.config`, `app.infra.database.session`,
  `app.documents` (Document model, collections/documents repositories), `app.ingestion.repositories.jobs`,
  `app.providers` (health check model, config/health repositories, `ProviderSelectionService`),
  `app.query.models.query`, `app.system` (`AuditLog`, `metrics_service.observe_db_query`).
- Imported by: `app/main.py` only.
- External: none. Settings: only `get_settings()` is used inside the service.

## Security & tenancy notes
- Routes depend on `get_tenant_context` (all) and `get_auth_context` (`/overview`); no `require_permissions` is applied.
- All queries filter by `tenant_id`; `/overview` collections use `list_accessible_for_user_global(user_id=...)`.
- Provider runtime data uses cached provider metadata only (no live provider calls while rendering).
- `total_queries` is counted from `AuditLog` rows with action `queries.create`.

## Tests
`backend/tests/unit/test_dashboard_service.py`.

## Related docs
No dedicated analytics doc found; see [docs/platform/03-testing.md](../../docs/platform/03-testing.md).
