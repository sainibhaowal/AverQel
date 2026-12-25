# chats - DeepSpace chats API

Split from the monolithic `chats.py` into focused route modules while preserving
`from app.deepspace.api.chats import router` and every URL/tag/dependency unchanged.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Mounts all sub-routers onto `router` and re-exports shared symbols |
| `shared.py` | — | Shared imports, constants, Pydantic schemas, helpers, and managers |
| `conversations.py` | 13 | Route group |
| `queue_and_runs.py` | 13 | Route group |
| `messages_and_streaming.py` | 13 | Route group |
| `memory_and_forks.py` | 12 | Route group |
