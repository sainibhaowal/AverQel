# management_service - Provider management service package

Split from monolithic `management_service.py` while preserving `from app.providers.services.management.management_service import ProviderManagementService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`ProviderManagementService` + all module symbols) |
| `_base.py` | — | `ProviderManagementMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, helpers, types, constants |
| `service.py` | 0 | `ProviderManagementService` composing all mixins |
| `configs.py` | 13 | config CRUD and normalization |
| `secrets_and_health.py` | 12 | secret updates and health checks |
| `assignments.py` | 12 | assignment and capability routing |
