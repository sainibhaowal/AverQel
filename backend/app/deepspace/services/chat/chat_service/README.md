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
| `stream_turn.py` | `ChatStreamTurnMixin` — main `stream_turn()` SSE orchestration |

See [deepspace/services/README.md](../../README.md) and [deepspace/README.md](../../../README.md).
