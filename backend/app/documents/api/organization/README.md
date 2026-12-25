# organization - Documents organization API

Split from monolithic `organization.py` while preserving `from app.documents.api.organization import router` and all URLs/tags.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Imports route modules and re-exports `router` + shared symbols |
| `shared.py` | — | Shared `router`, imports, schemas, helpers |
| `tags_and_folders.py` | 13 | Route group |
| `saved_views_and_smart_collections.py` | 13 | Route group |
| `classification_and_schedules.py` | 12 | Route group |
