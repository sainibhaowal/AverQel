# notifications - User notifications, preferences, delivery, and SMTP

## Purpose
Owns user notification feeds, notification preferences, delivery tracking, SMTP email client, and
notification Celery worker tasks (split out from `app/system/`).

## Layout
```
notifications/
├── __init__.py
├── api/
│   ├── __init__.py
│   └── notifications.py               Notification API routes
├── models/
│   ├── __init__.py
│   ├── notification_delivery.py       Delivery tracking model
│   ├── user_notification.py           User notification model
│   └── user_notification_preference.py User preferences model
├── schemas/
│   ├── __init__.py
│   └── notifications.py               Pydantic schemas
├── services/
│   ├── __init__.py
│   ├── quiet_hours.py                 User-local quiet hours window & urgency gate
│   ├── smtp_client.py                 SMTP email sending helper
│   └── user_notifications.py          Notification creation and dispatch service
└── workers/
    ├── __init__.py
    └── tasks_notifications.py         Celery tasks for notification delivery
```

## Public API / entry points
Registered in `app/main.py`: `from app.notifications.api import notifications` and
`app.include_router(notifications.router, prefix=settings.api_prefix)`.

## Data models
- `notification_delivery.py`, `user_notification.py`, `user_notification_preference.py`
  (registered in `app/infra/database/model_registry.py`).

## Background jobs / workers
- `app.notifications.workers.tasks_notifications` (registered in `app/infra/worker/celery_app.py`).

## Dependencies
- Core/infra: `app.core`, `app.infra.database`, `app.infra.worker`, `app.auth`.

## Security & tenancy notes
- Notifications and preferences are scoped to authenticated tenant/user context.

## Tests
- `backend/tests/unit/test_quiet_hours.py`
- `backend/tests/unit/test_notification_preferences.py`
- `backend/tests/unit/test_public_contact_smtp.py`
- `backend/tests/integration/test_support_notifications_api.py`

## Related docs
- [backend/docs/platform/05-feedback-support-notifications.md](../../docs/platform/05-feedback-support-notifications.md)
- [backend/docs/architecture/app-layout.md](../../docs/architecture/app-layout.md)
