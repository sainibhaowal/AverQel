# connector_orchestrator - Connector orchestrator service package

Split from monolithic `connector_orchestrator.py` while preserving `from app.integrations.services.connectors.connector_orchestrator import ConnectorOrchestrator`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`ConnectorOrchestrator` + all module symbols) |
| `_base.py` | — | `ConnectorOrchestratorMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, helpers, types, constants |
| `service.py` | 1 | `ConnectorOrchestrator` composing all mixins |
| `sync.py` | 8 | connector sync execution |
| `lifecycle.py` | 8 | CRUD, auth, and token handling |
| `health.py` | 8 | health checks and diagnostics |
