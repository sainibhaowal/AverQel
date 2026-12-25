# composio_service - Composio integration service package

Split from monolithic `composio_service.py` while preserving `from app.integrations.services.composio.composio_service import ComposioService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`ComposioService` + all module symbols) |
| `_base.py` | — | `ComposioServiceMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, exceptions, dataclasses, constants |
| `service.py` | 1 | `ComposioService` composing all mixins |
| `connections.py` | 15 | OAuth connections, accounts, and sessions |
| `triggers_and_tools.py` | 15 | trigger catalog, webhooks, and tool execution |
