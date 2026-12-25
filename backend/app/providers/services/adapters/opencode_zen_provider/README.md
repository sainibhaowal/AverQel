# opencode_zen_provider - OpenCode Zen provider adapter package

Split from monolithic `opencode_zen_provider.py` while preserving `from app.providers.services.adapters.opencode_zen_provider import OpenCodeZenProvider`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`OpenCodeZenProvider` + all module symbols) |
| `_base.py` | — | `OpenCodeZenMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, exceptions, dataclasses, constants |
| `service.py` | 1 | `OpenCodeZenProvider` composing all mixins |
| `requests_and_stream.py` | 20 | request building, chat, and streaming |
| `parsing_and_utils.py` | 19 | model listing, response parsing, and error helpers |
