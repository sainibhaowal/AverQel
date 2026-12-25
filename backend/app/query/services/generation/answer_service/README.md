# answer_service - Grounded query answer synthesis and streaming service package

Split from the monolithic `answer_service.py` into cohesive mixin modules while preserving
`from app.query.services.generation.answer_service import AnswerService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`AnswerService` + all module symbols) |
| `_base.py` | — | `AnswerServiceMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, exceptions, dataclasses, constants |
| `service.py` | 1 | `AnswerService` composing all mixins |
| `synthesis.py` | 16 | answer synthesis and streaming core |
| `streaming_helpers.py` | 16 | streaming chunks, citations, and formatting |
| `circuit_and_cache.py` | 15 | circuit breaker, caching, and retry helpers |
| `prompts_and_parse.py` | 15 | prompt assembly and response parsing helpers |
