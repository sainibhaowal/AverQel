# system - Platform administration, support, notifications, storage, metrics and shared services

## Purpose

Operational feature package: health and metrics endpoints, platform-admin operations (audit logs,
break-glass, data deletions, user/tenant admin), customer support tickets and app feedback (with
optional client-side encryption keys), user notifications and email outbox, public contact form,
plans/usage, tenant storage quota and retention lifecycle, plus shared services (rate limiting,
idempotency, caching, audit, OpenTelemetry, Prometheus metrics) used by many other packages.

## Layout

```
system/
├── __init__.py       # docstring only
├── api/              # FastAPI routers: admin, app_feedback, capabilities, contact, feedback, health, metrics, notifications, plans, storage, support, support_encryption
├── assets/           # averqel-contact-email-logo.png (used in contact email)
├── models/           # ORM models (see Data models)
├── repositories/     # base.py, audit_logs.py, idempotency_keys.py
├── schemas/          # Pydantic: app_feedback, common, conversation, errors, feedback, metrics_summary, notifications, plans, public_contact, support, support_encryption
├── services/         # audit, billing, cache, conversation_profiles, idempotency, metrics, otel, quality, rate_limit, smtp_client, storage_service, storage_quota, storage_lifecycle(+_adapters), support_encryption, user_notifications, vitals
└── workers/          # tasks_maintenance.py, tasks_notifications.py, tasks_retention.py
```

## Public API / entry points

`app/main.py` imports the modules from `app.system.api` and calls
`include_router(<module>.router, prefix=settings.api_prefix)` (default `/api/v1`), except `feedback`
which is mounted with `prefix=api_prefix + "/feedback"`. `admin.access_router` is also included.

| Router prefix | Main endpoints |
|---|---|
| `/health` | `GET /live`, `GET /ready` (runs `SELECT 1`) |
| (none) metrics | `GET /metrics` (Prometheus), `GET /metrics/summary`, `GET /metrics/summary/stream` (SSE) |
| `/capabilities` | `GET ""` |
| `/plans` | `GET /current` |
| `/storage` | `GET /current`, `GET/PUT /retention`, `GET /retention/preview`, `POST /reconcile`, `POST /archives/{item_id}`, `POST /archives/{item_id}/restore` |
| `/notifications` | `GET ""`, `GET/PUT /preferences`, `POST /{id}/read`, `POST /read-all`, `DELETE /{id}`, `DELETE ""` |
| `/feedback` | `POST ""` (see anomalies) |
| `/support` | user: `POST/GET /tickets`, `GET /tickets/{id}`, `POST /tickets/{id}/messages`, `POST /tickets/{id}/attachments`, `GET .../attachments/{aid}`; admin: `GET /admin/tickets`, `/admin/queue`, `/admin/encryption/legacy`, `GET/PATCH /admin/tickets/{id}`, `PUT .../encryption`, `POST .../messages` |
| `/support/encryption` | `GET /admin-public-key`, `GET/PUT /me`, plus three further key/ticket routes in `api/support_encryption.py` |
| `/app-feedback` | `POST /submit`, `GET /mine`, `/mine/{id}`, `POST /mine/{id}/messages`, `GET /campaigns`, `POST /admin/campaigns`, `GET /admin/submissions[/{id}]`, `PUT .../encryption`, `PATCH`, `POST .../messages` |
| `/contact` | `GET /status`, `POST /verification/request`, `POST /verification/confirm`, `POST ""` (submit), `POST /resend-inbound` (hidden from schema) |
| `/admin` | `GET /access`, `/audit-logs`, `/storage-cleanup` (+retry), `/documents/summary`, `/documents/recovery-history`, `/break-glass` (+revoke), `/data-deletions` (create/approve/self-approve/cancel/list/get), `/users` (list/get/disable/reactivate/force-logout/delete), `/tenants` |

Key service entry points: `RateLimitService`, `AuditService`, `IdempotencyService`, `QueryCacheService`
(Redis), `services/otel.py` (`configure_telemetry`, `instrument_sqlalchemy`, `telemetry_span`, used by `main.py`),
`services/metrics_service.py` (Prometheus collectors and runtime metrics store).

## Data models

Tables (`__tablename__`): `audit_logs`, `break_glass_grants`, `idempotency_keys`, `usage_records`,
`support_tickets`, `support_ticket_messages`, `support_ticket_attachments`, `support_encryption_keys`,
`app_feedback`, `feedback_campaigns`, `app_feedback_messages`, `user_notifications`,
`user_notification_preferences`, `notification_deliveries`, `tenant_storage_allocations`,
`storage_cleanup_jobs`, `storage_lifecycle_items`, `storage_retention_runs`,
`storage_retention_decisions`, `storage_quota_reservations`, `storage_archive_manifests`,
`storage_reconciliation_runs`. The `DataDeletion` model used by `/admin/data-deletions` lives in
`app.documents.models.data_deletion`, not here.

## Background jobs / workers

Registered via `app.infra.worker.celery_app` (`include=`). Queue `maintenance` unless noted.

- `workers/tasks_maintenance.py`: `maintenance.heartbeat`, `maintenance.retention_cleanup`, `maintenance.storage_cleanup`, `maintenance.collection_chat_media_orphan_sweep`, `maintenance.deepspace_context_cleanup`, `maintenance.process_data_deletion`.
- `workers/tasks_retention.py`: `maintenance.storage_retention_scan`.
- `workers/tasks_notifications.py`: `notifications.dispatch_email_outbox`, `notifications.check_support_sla`, `notifications.cleanup_retention`.

All except `maintenance.process_data_deletion` have beat entries in `celery_app.py`.

## Dependencies

- Imports from: `auth` (context, RBAC, repositories), `core` (config, errors), `deepspace`, `documents`, `ingestion`, `integrations`, `providers`, `query`, `platform`, and a few `automations`/`browser`/`realtime`/`voice`/`workspace` references (grep of `from app.*`).
- Imported by: nearly every package (`deepspace`, `providers`, `auth`, `documents`, `ingestion`, `integrations`, `query`, `analytics`, `automations`, `core`, `platform`, `realtime`, `voice`, `workspace`), mostly for `services` (metrics, rate limit, audit, storage quota) and `models`. Note `platform/database/session.py` imports `system.services.metrics_service`, while `system` imports `platform`.
- External: Redis (rate limits, cache, runtime metrics, pubsub), SMTP, OpenTelemetry, Prometheus client, Celery.
- Settings (`app.core.config.Settings`): `bootstrap_super_admin_emails`, `admin_break_glass_enabled`, `platform_admin_mfa_required`, `platform_admin_reauth_window_minutes`, `admin_single_owner_deletion_delay_hours`, `rate_limit_*`, `notification_smtp_*`, `otel_*`, `tenant_max_storage_bytes`, `storage_retention_automatic_archive_enabled`, `api_prefix`.

## Security & tenancy notes

- Admin: `require_platform_admin_access` (applied to `admin.router` and metrics summary routes) requires an admin role, an email in `bootstrap_super_admin_emails`, and, if `platform_admin_mfa_required`, TOTP enabled plus a session-bound MFA-verified JWT. Destructive actions need recent MFA login (`RECENT_MFA_AUTH_REQUIRED`). Break-glass is gated by `admin_break_glass_enabled`. Metrics summary routes also need permission `admin:metrics:read`.
- Deletion approve/cancel checks permissions `admin:data_deletions:approve` / `admin:data_deletions:write`.
- User routes (support, notifications, storage, plans, capabilities) use `get_auth_context`; support admin routes live under `/support/admin/...`.
- Audit details are redacted (`redact_audit_details`); audit writes go through `AuditService`.
- Support/app-feedback encryption: per-user public/private key records in `support_encryption_keys` and legacy/ticket encryption endpoints.
- `GET /metrics` and `/health/*` are unauthenticated (route docstring: kept for internal scraper compatibility); restrict at the deployment edge.
- `POST /contact*` is public; rate limited via `rate_limit_public_contact_*` settings.

## Tests

Under `backend/tests/`: `api/` (`test_health.py`, `test_metrics_endpoint.py`, `test_plans_api.py`, `test_audit_logs_endpoint.py`, `test_admin_user_management.py`, `test_app_feedback_api.py`, `test_support_encryption_api.py`, `test_support_notifications_api.py`, `test_storage_retention_workflow.py`, `test_storage_quota_locks.py`, `test_retention_jobs.py`, `test_platform_admin_mfa_security_history.py`); `unit/` (`test_metrics_service.py`, `test_storage_quota.py`, `test_storage_service.py`, `test_idempotency_service.py`, `test_cache_service.py`, `test_notification_preferences.py`, `test_public_contact_smtp.py`, `test_support_encryption.py`, `test_runtime_metrics_store.py`, `test_metrics_summary_stream.py`); `security/` (`test_audit_log_redaction.py`, `test_rate_limiting.py`, `test_metrics_deployment_boundary.py`, `test_metrics_no_sensitive_labels.py`, `test_metrics_capabilities_auth.py`).

## Related docs

- [docs/platform/05-feedback-support-notifications.md](../../docs/platform/05-feedback-support-notifications.md)
- [docs/platform/06-platform-administration.md](../../docs/platform/06-platform-administration.md)
- [docs/platform/01-api-reliability.md](../../docs/platform/01-api-reliability.md)
- [docs/platform/notification-preferences-production-plan.md](../../docs/platform/notification-preferences-production-plan.md)
- [docs/storage/02-storage-retention-production-guide.md](../../docs/storage/02-storage-retention-production-guide.md)
- [docs/security/account-erasure.md](../../docs/security/account-erasure.md)
