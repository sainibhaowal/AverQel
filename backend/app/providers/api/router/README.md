# router - Providers API

Split from monolithic `router.py` while preserving `from app.providers.api.router import router` and all URLs/tags.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Imports route modules and re-exports `router` + shared symbols |
| `shared.py` | — | Shared `router`, imports, schemas, helpers |
| `providers_and_assignments.py` | 9 | Route group |
| `provider_actions_and_models.py` | 9 | Route group |
| `oauth_secrets_and_catalog.py` | 9 | Route group |
