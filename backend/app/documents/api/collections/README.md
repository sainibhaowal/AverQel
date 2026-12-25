# collections - Collections API

Split from the monolithic `collections.py` into focused route modules while preserving
`from app.documents.api.collections import router` and every URL/tag/dependency unchanged.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Mounts all sub-routers onto `router` and re-exports shared symbols |
| `shared.py` | — | Shared imports, constants, Pydantic schemas, helpers, and managers |
| `collections_and_notifications.py` | 10 | Route group |
| `documents_and_permissions.py` | 10 | Route group |
| `chats_and_encryption.py` | 10 | Route group |
