# service - Browser automation service package

Split from monolithic `service.py` while preserving `from app.browser.services.service import BrowserAutomationService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`BrowserAutomationService` + all module symbols) |
| `_base.py` | — | `BrowserServiceMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, helpers, types, constants |
| `service.py` | 1 | `BrowserAutomationService` composing all mixins |
| `approvals.py` | 12 | site/action approvals and preflight |
| `sessions.py` | 12 | session lifecycle and live panel |
| `execution.py` | 11 | action execution and result sanitization |
