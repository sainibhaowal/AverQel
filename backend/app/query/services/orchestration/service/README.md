# query/services/orchestration/service - Split QueryService package

Split from the original 4,426-line `service.py` monolith into focused mixin modules while preserving
the exact public API (`from app.query.services.orchestration.service import QueryService`).

| File | Responsibility |
| --- | --- |
| `__init__.py` | Public re-exports (`QueryService`, `DocumentWorkspaceRecord`, `QueryExecutionResult`, constants) |
| `_base.py` | `QueryServiceMixinBase` typed attribute stubs (zero circular imports) |
| `constants.py` | Shared imports, regexes, and module constants (`__all__`) |
| `types.py` | `DocumentWorkspaceRecord` and `QueryExecutionResult` dataclasses |
| `service.py` | `QueryService` composing all 5 mixins + `__init__` |
| `streaming/` | `QueryStreamingMixin` package (3 sub-mixins; see `streaming/README.md`) — `execute.py`, `regeneration.py`, `helpers.py` (9 methods) |
| `execution.py` | `QueryExecutionMixin` — `execute`, retrieval tracing, citations, follow-ups, status history (26 methods) |
| `inventory.py` | `QueryInventoryMixin` — document inventory, outlines, comparison, collection analysis (32 methods) |
| `formatting.py` | `QueryFormattingMixin` — status/storage/OCR/quality/collection/failure formatters, health (16 methods) |
| `scope.py` | `QueryScopeMixin` — quota, conversations, collection scope, attachments, dataset chunks, cache key (9 methods) |

See [query/services/README.md](../../README.md) and [query/README.md](../../../README.md).
