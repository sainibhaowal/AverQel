# query/services/orchestration/service/streaming

Split from the 1,309-line `streaming.py` module into 3 focused sub-mixins while preserving
`from app.query.services.orchestration.service.streaming import QueryStreamingMixin`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Composes `QueryStreamingMixin` from all 3 sub-mixins |
| `execute.py` | 1 | Primary `stream_execute()` SSE orchestration method |
| `regeneration.py` | 3 | `regenerate_message_stream()`, `edit_and_regenerate_message_stream()`, `_stream_existing_turn_response()` |
| `helpers.py` | 5 | Display content, metadata, previous messages, answer events, regeneration directive helpers |

See [orchestration/service/README.md](../README.md).
