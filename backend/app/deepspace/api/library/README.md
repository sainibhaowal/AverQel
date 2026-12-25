# library - DeepSpace library API

Split from the monolithic `library.py` into focused route modules while preserving
`from app.deepspace.api.library import router` and every URL/tag/dependency unchanged.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Mounts all sub-routers onto `router` and re-exports shared symbols |
| `shared.py` | — | Shared imports, constants, Pydantic schemas, helpers, and managers |
| `uploads.py` | 8 | Route group |
| `folders_and_files.py` | 8 | Route group |
| `assets_and_versions.py` | 8 | Route group |
| `datasets_and_streams.py` | 8 | Route group |
