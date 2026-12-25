# query - Grounded Q&A, streaming answers, chat history and dataset indexing

## Purpose
Runs tenant-scoped questions over documents and attachments: retrieval, reranking,
answer synthesis (including SSE streaming), citations, follow-ups, structured/visual
responses, and chat-history management (list, rename, delete, message edit/regenerate/versions).
Also prepares uploaded tabular datasets for exact-table querying.

## Layout
```
query/
├── __init__.py            package docstring only
├── api/
│   ├── queries.py         /queries router (run, stream, attachments, datasets, capabilities, citation feedback)
│   ├── chats.py           /chats router (conversation + message management, regenerate streams)
│   └── intelligence.py    /intelligence router (query, batch)
├── models/                SQLAlchemy models (see "Data models")
├── repositories/          chat.py, queries.py, workspace.py - DB access
├── schemas/               Pydantic: queries, chats, batch, followups, stream_events,
│                          structured_response, visual_document, workspace
├── services/              3 sub-domain folders (13 modules; see services/README.md):
│   ├── orchestration/     classifier, service (QueryService), trace_service
│   ├── retrieval/         chunk_cache, dataset_indexing, reranker_service,
│   │                      retrieval_service, snippet_service
│   └── generation/        answer_service, followup_service, prompt_templates,
│                          synthesis_service, visual_blocks
└── workers/
    └── dataset_indexing.py  Celery task for dataset indexing
```

## Public API / entry points
Registered in `app/main.py` (`from app.query.api import chats, intelligence, queries`), each with
`prefix=settings.api_prefix`.
- `/queries` (tag `queries`): `POST ""` (run query), `POST /stream`, `POST /attachments/resolve`,
  `GET /attachments`, `POST /datasets/{document_id}/prepare`, `GET /datasets/{document_id}/status`,
  `GET /datasets/{document_id}/rows`, `GET /capabilities/chat`,
  `POST /{query_id}/citations/{chunk_id}/feedback`.
- `/chats` (tag `chats`): `GET ""`, `GET /{conversation_id}/messages`, `PATCH /{conversation_id}`,
  `DELETE /{conversation_id}`, `POST /bulk-delete`, `DELETE|PATCH /{conversation_id}/messages/{message_id}`,
  `PATCH .../messages/{message_id}/versions/{version_id}/activate`,
  `POST .../messages/{message_id}/regenerate/stream`, `POST .../edit-and-regenerate/stream`.
- `/intelligence` (tag `intelligence`): `POST /query`, `POST /batch`.
- Key class: `QueryService` in `services/service.py`; dataset indexing via `QueryDatasetIndexService`.

## Data models
Registered in `app/infra/database/model_registry.py`:
- `Query` (`queries`), `QueryCitation` (`query_citations`), `QueryDatasetIndex` (`query_dataset_indexes`),
  `Feedback` (`feedbacks`), `Comment` (`comments`), `PinnedFinding` (`pinned_findings`).
- `models/conversation.py`, `message.py`, `message_version.py` are compatibility re-exports of
  `Conversation`, `Message`, `MessageVersion`, which are owned by `app.deepspace.models`.

## Background jobs / workers
- `workers/dataset_indexing.py`: Celery task `queries.index_dataset`
  (`index_grounded_query_dataset(document_id, tenant_id)`), queue `grounded_query_datasets`.
  Module is included in `app/infra/worker/celery_app.py` (`app.query.workers.dataset_indexing`).
  It sets the DB tenant context via `set_db_tenant_context` before calling `QueryDatasetIndexService`.

## Dependencies
- Imports from app packages: `core`, `auth`, `platform`, `providers`, `documents`, `ingestion`,
  `deepspace`, `system`.
- Imported by: `main`, `platform` (model registry, celery app), `analytics`, `auth`, `automations`,
  `deepspace`, `documents`, `integrations`, `system`.
- Settings (`app.core.config`): `query_top_k_min`, `query_top_k_max`, `query_cache_ttl_seconds`,
  `query_no_result_answer_text`; provider/embedding settings are consumed through `app.providers`.

## Security & tenancy notes
- Routes in `queries.py` and `chats.py` use `require_permissions("queries:run")` and `get_auth_context`;
  `queries.py` and `intelligence.py` also use `require_request_tenant_id`.
- Worker sets the tenant DB context before touching data. Chat/message data is owned by DeepSpace models.
- `intelligence.py` declares no `require_permissions` dependency (only auth context + tenant id).

## Tests
Under `backend/tests`: `unit/test_query_*.py` (attachment scope, cache/synthesis, capabilities,
classifier, dataset indexing, multilingual search), `unit/test_benchmark_week3_queries.py`;
`integration/test_queries_endpoint.py`, `test_query_dataset_index_access.py`, `test_query_document_inventory.py`,
`test_query_provider_*.py`, `test_structured_query_pipeline.py`, `test_chat_history_pagination.py`,
`test_chat_message_versions.py`. DB-backed tests must run via `./backend/scripts/test-isolated.sh`.

## Related docs
- [docs/query/README.md](../../docs/query/README.md) and the numbered files in `backend/docs/query/`
- [docs/security/isolated-test-runs.md](../../docs/security/isolated-test-runs.md)
- [docs/platform/03-testing.md](../../docs/platform/03-testing.md)
