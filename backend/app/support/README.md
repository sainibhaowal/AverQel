# support - Support tickets, encrypted payloads, feedback, and contact

## Purpose
Owns support tickets, encrypted support ticket attachments/keys, user/app feedback flows, public
contact endpoints, and the co-located contact email logo asset (split out from `app/system/`).

## Layout
```
support/
├── __init__.py
├── assets/
│   └── averqel-contact-email-logo.png  Inline CID logo loaded by api/contact.py
├── api/
│   ├── __init__.py
│   ├── app_feedback.py                 App feedback endpoints
│   ├── contact.py                      Public contact endpoints
│   ├── feedback.py                     General feedback endpoints
│   ├── support.py                      Support ticket endpoints
│   └── support_encryption.py           Support encryption key endpoints
├── models/
│   ├── __init__.py
│   ├── app_feedback.py
│   ├── app_feedback_message.py
│   ├── support_encryption_key.py
│   ├── support_ticket.py
│   ├── support_ticket_attachment.py
│   └── support_ticket_message.py
├── schemas/
│   ├── __init__.py
│   ├── app_feedback.py
│   ├── feedback.py
│   ├── public_contact.py
│   ├── support.py
│   └── support_encryption.py
└── services/
    ├── __init__.py
    └── support_encryption.py           Support ticket payload encryption helpers
```

## Public API / entry points
Registered in `app/main.py`: `app_feedback`, `contact`, `support`, and `support_encryption` routers
under `settings.api_prefix`.

## Data models
- All 6 models in `models/` are registered in `app/infra/database/model_registry.py`.

## Background jobs / workers
None.

## Dependencies
- Core/infra: `app.core`, `app.infra.database`, `app.auth`.

## Security & tenancy notes
- Support ticket encryption uses dedicated key models and `services/support_encryption.py`.
- Contact logo path resolves relative to `api/contact.py` (`parents[1] / "assets" / "averqel-contact-email-logo.png"`).

## Tests
- `backend/tests/unit/test_public_contact_smtp.py`
- `backend/tests/integration/test_app_feedback_api.py`
- `backend/tests/integration/test_support_encryption_api.py`
- `backend/tests/integration/test_support_notifications_api.py`

## Related docs
- [backend/docs/platform/05-feedback-support-notifications.md](../../docs/platform/05-feedback-support-notifications.md)
- [backend/docs/architecture/app-layout.md](../../docs/architecture/app-layout.md)
