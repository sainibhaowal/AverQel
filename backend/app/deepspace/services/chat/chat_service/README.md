# deepspace/services/chat/chat_service - Split DeepSpaceChatService package

Split from the original 10,587-line `chat_service.py` monolith into focused mixin modules while
preserving the exact public API (`from app.deepspace.services.chat.chat_service import DeepSpaceChatService`).

| File | Responsibility |
| --- | --- |
| `__init__.py` | Public re-exports (`DeepSpaceChatService`, exception classes, helpers, `asyncio`) |
| `service.py` | `DeepSpaceChatService` composing all 6 domain mixins + `__init__`, `_now`, `_record_model_message_step` |
| `constants.py` | Shared imports, exceptions, prompts, regexes, and module constants |
| `helpers.py` | Standalone helpers (`normalize_ask_user_payload`, `sse`, `_TimedProviderItem`, `_mark_provider_output_event`, `_normalize_reasoning_effort`) |
| `attachments.py` | `ChatAttachmentsMixin` — image capability checks, vision input loading, OCR fallback (8 methods) |
| `provider_stream.py` | `ChatProviderStreamMixin` — cancellable streaming, retry, provider error normalization (11 methods) |
| `context.py` | `ChatContextMixin` — history, encrypted continuations, summaries, cache invalidation, token budgeting (26 methods) |
| `tools/` | `ChatToolsMixin` package (5 sub-mixins; see `tools/README.md`) — parsing, lifecycle, MCP/web, execution, productivity (29 methods) |
| `telemetry.py` | `ChatTelemetryMixin` — request metrics, failure persistence, replay, redaction (7 methods) |
| `stream_turn.py` | `ChatStreamTurnMixin` — main `stream_turn()` SSE orchestration (see phase map below) |

### `stream_turn.py` phase map (5,469 lines)

`stream_turn()` is a single async generator sharing mutable turn state across phases. Jump directly to:

| Lines | Phase |
| --- | --- |
| 84–758 | Turn validation, conversation setup/creation, attachments, and initial SSE setup |
| 759–965 | Provider resolution, circuit breaker handling, and model selection |
| 966–1466 | Tool bridge scoping, native/connected-account tool filtering, and task ledger setup |
| 1467–1512 | Model-loop deadline and usage tracking setup |
| 1513–5219 | Main model/tool streaming loop (includes `provider_turn_usage_snapshot()` at L1513) |
| 5220–5469 | Final event-log cursor, context metadata persistence, and cancellation/completion guard |

See [deepspace/services/README.md](../../README.md) and [deepspace/README.md](../../../README.md).
