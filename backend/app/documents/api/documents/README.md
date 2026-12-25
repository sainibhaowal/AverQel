# documents - Documents API

Split from the monolithic `documents.py` into focused route modules while preserving
`from app.documents.api.documents import router` and every URL/tag/dependency unchanged.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Mounts all sub-routers onto `router` and re-exports shared symbols |
| `shared.py` | — | Shared imports, constants, Pydantic schemas, helpers, and managers |
| `listing_and_webhooks.py` | 14 | Route group |
| `shares_and_uploads.py` | 14 | Route group |
| `versions_and_ai_actions.py` | 13 | Route group |
| `bulk_and_status.py` | 13 | Route group |
