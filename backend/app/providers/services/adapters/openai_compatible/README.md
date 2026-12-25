# openai_compatible - OpenAI-compatible provider adapter package

Split from the monolithic `openai_compatible.py` into cohesive mixin modules while preserving
`from app.providers.services.adapters.openai_compatible import OpenAICompatibleProvider`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`OpenAICompatibleProvider` + all module symbols) |
| `_base.py` | — | `OpenAICompatibleMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, exceptions, dataclasses, constants |
| `service.py` | 1 | `OpenAICompatibleProvider` composing all mixins |
| `chat_requests.py` | 17 | chat payload building and request dispatch |
| `chat_streaming.py` | 16 | SSE streaming and delta parsing |
| `embeddings_rerank.py` | 16 | embeddings, rerank, and model discovery |
| `response_utils.py` | 16 | usage, reasoning, tool-call, and error helpers |
