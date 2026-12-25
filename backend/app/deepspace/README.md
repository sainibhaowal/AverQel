# deepspace - DeepSpace agentic chat, Library workspace, runtime and schedules

## Purpose

DeepSpace is the agent-style chat product: streamed chat turns with a tool loop,
a durable per-conversation turn queue, run/step/event records, long-term agent
memory, a per-conversation "Library" file workspace (uploads, folders,
versions, dataset tools, exports), artifacts, schedules, STT, a code sandbox
client and a Codex runtime bridge.

## Layout

```
deepspace/
├── __init__.py            package docstring only
├── api/                   FastAPI routers (see below)
│   ├── chats.py           /deepspace/chats (chat, queue, memory, permissions, retention)
│   ├── library.py         /deepspace/library (uploads, files, folders, datasets)
│   ├── artifacts.py  schedules.py  documents.py  export.py  sandbox.py
│   ├── stt.py  client_storage.py  codex_runtime.py
├── models/                Organized into 8 sub-domain folders (25 modules; see models/README.md):
│   ├── chat/  context/  library/  memory/  research/  runtime/  schedules/  voice/
├── schemas/chats.py       Pydantic request/response schemas for chats
├── repositories/          chat.py, context_summaries.py, request_metrics.py
├── services/              Organized into 7 sub-domain folders (33 modules):
│   ├── chat/              chat_service, conversation_retrieval, provider_circuit,
│   │                      reasoning_privacy, run_events, turn_queue
│   ├── context/           context_budget, context_cache, context_epoch
│   ├── library/           dataset_derivatives, library_storage, library_uploads,
│   │                      media_artifacts, temporary_assets
│   ├── research/          browser_reader, sandbox_executor, url_reader
│   ├── runtime/           execution_batches, instruction_discovery, permission_rules,
│   │                      replay_trace, runtime_policy, runtime_store,
│   │                      runtime_transitions, task_loop
│   ├── tools/             mcp_bridge, mcp_result_store, mcp_tool_broker,
│   │                      native_tool_broker, tool_registry, tool_result_store
│   └── voice/             stt_service, tts_service
├── memory/service.py      agent memory service
├── integrations/          client_proxy.py, codex_proxy.py, export_service.py
└── workers/               Celery tasks: tasks.py, library_uploads.py, schedules.py
```

## Public API / entry points

All routers are registered in `app/main.py` with `prefix=settings.api_prefix`.

| Router prefix | Notable endpoints |
|---|---|
| `/deepspace/chats` | `GET/POST ""`, `POST /stream`, `/{id}/messages` (+edit/delete/versions/regenerate streams), `/{id}/cancel`, queue (`/{id}/queue`, `/queue/state`, `pause`, `resume`, `clear`, per-item patch/steer/retry, `/queued/{client_request_id}/cancel`), `/{id}/approvals/{approval_id}`, `/{id}/fork`, `/{id}/revert`, `/{id}/permissions` (GET/PUT), `/archived`, `/retention/{id}`, `/{id}/restore`, `/bulk-delete`, `/operational-summary`, `/workspace-instructions`, `/memory*` (search, CRUD, preferences, approve, cleanup, retention, evaluation) |
| `/deepspace/library` | `/{conversation_id}/uploads` (chunked: `chunks/{n}`, `complete`, `cancel`), `/files`, `/entries`, `/folders`, file content/preview/export/copy/versions/restore, `visual-artifacts`, `assets/import`, `csv-page`, `dataset-query/aggregate/chart/join`, archive entries |
| `/deepspace/artifacts` | `POST/GET /jobs`, `GET /{artifact_id}/content` |
| `/deepspace/schedules` | `POST ""`, `GET ""`, `PATCH/DELETE /{schedule_id}`, `GET /{schedule_id}/runs` |
| `/deepspace/documents` | `POST /query` |
| `/deepspace/export` | `GET /{conversation_id}` |
| `/deepspace/sandbox` | `POST /execute` |
| `/deepspace/stt` | `POST /ticket`, `WS /stream` |
| `/deepspace/client-storage` | `WS /ws` |
| `/deepspace/codex-runtime` | `POST /ticket`, `WS /ws` |

`api/__init__.py` re-exports all modules except `stt`; `main.py` imports `stt` directly.

## Data models

Defined in `models/` (`__tablename__` values): `conversations`, `messages`,
`message_versions`, `agent_activities`, `agent_memory`,
`agent_memory_preferences`, `agent_todos`, `deepspace_agent_runs`,
`deepspace_agent_steps`, `deepspace_run_events`, `deepspace_artifact_jobs`,
`deepspace_context_epochs`, `deepspace_conversation_context_summaries`,
`deepspace_conversation_retrieval_chunks`, `deepspace_library_uploads`,
`deepspace_media_artifacts`, `deepspace_mission_snapshots`,
`deepspace_queue_controls`, `deepspace_queued_turns`,
`deepspace_request_metrics`, `deepspace_research_runs`,
`deepspace_research_sources`, `deepspace_schedules`, `deepspace_schedule_runs`,
`deepspace_voice_settings`, `deepspace_workspace_files`,
`deepspace_workspace_file_versions`, `deepspace_workspace_folders`.
Registered via `app/infra/database/model_registry.py`.

## Background jobs / workers

Modules are listed in `app/infra/worker/celery_app.py` `include`.

| Task name | Queue (task_routes / decorator) |
|---|---|
| `deepspace.run` | `deepspace` |
| `deepspace.dispatch_turn_queue` | `deepspace_control` |
| `deepspace.index_conversation` | `dataset_indexing` |
| `deepspace.artifact_create` | `deepspace` |
| `deepspace.library_upload_finalize` | `library_uploads` |
| `deepspace.library_file_extract` | `library_extraction` |
| `deepspace.library_dataset_profile` | `dataset_indexing` |
| `deepspace.library_media_derivative` | `media_derivatives` |
| `deepspace.dispatch_schedules` | `deepspace` (beat: every minute) |
| `deepspace.dispatch_briefing_schedules` | no explicit route entry (beat: every minute) |

Beat entries: `deepspace-dispatch-schedules`, `deepspace-dispatch-briefing-schedules`.
Related maintenance task `maintenance.deepspace_context_cleanup` lives outside this package.

## Dependencies

- Imports (by count): itself, `app.core`, `app.system` (cache/storage/quota),
  `app.infra` (database, worker), `app.auth` (auth context, RBAC),
  `app.providers`, plus `app.workspace`, `app.query`, `app.integrations`,
  `app.ingestion`, `app.automations`, `app.browser`, `app.realtime`, `app.documents`.
- Imported by: `app.main`, `query` (conversation/message models, chats),
  `documents`, `realtime`, `system` (capabilities, maintenance, storage lifecycle/quota),
  `integrations` (mcp, connector orchestrator), `platform` (model registry, celery app),
  `auth` (admin user service), `providers`, `voice` (aevora), `workspace`, `automations`.
- External: Redis (STT/Codex tickets, locks, cancellation), PostgreSQL, MinIO
  (binary Library objects), Celery, MCP servers, remote sandbox/browser services.
- Settings in `app.core.config`: `deepspace_research_*`, `deepspace_url_read_*`,
  `deepspace_url_allowed_domains`, `deepspace_sandbox_*`,
  `deepspace_provider_read_timeout_seconds`, `deepspace_provider_prompt_caching_enabled`,
  `deepspace_mcp_*`.

## Security & tenancy notes

- Most HTTP routes use `Depends(require_permissions("queries:run"))`; chats also
  resolve per-conversation permissions via `resolve_permissions`.
- Handlers take `AuthContext` and scope by `auth.tenant_id` / user; chat code
  calls `set_db_tenant_context(db, auth.tenant_id)`. Worker tasks take explicit
  `tenant_id` arguments.
- WebSockets (`stt`, `codex-runtime`) authenticate with short-lived, single-use
  Redis tickets (STT prefix `averqel:deepspace:stt:ticket:`, consumed atomically via Lua GET+DEL).
- Library is conversation-scoped and never touches host paths (see [library_filesystem.md](../../docs/deepspace/library_filesystem.md)).
- URL reading is restricted by `deepspace_url_allowed_domains`; sandbox/browser are off by default.

## Tests

Under `backend/tests`: `unit/test_deepspace_*.py` (runtime, task loop, tool registry,
library, stt, replay, worker routing, ...), `integration/test_deepspace_*.py`
(turn queue, memory API, chat deletion, uploads, prompt edit, temporary assets),
`performance/test_deepspace_latency_benchmark.py`, fixtures in `fixtures/deepspace_replay`.
Run DB-backed tests via `./backend/scripts/test-isolated.sh`.

## Related docs

- [Library filesystem](../../docs/deepspace/library_filesystem.md), [Universal tools](../../docs/deepspace/universal_tools.md)
- [`backend/docs/deepspace/`](../../docs/deepspace/) (`01`-`10`: low latency, agent loop/runtime,
  operations runbook, plan storage, retention, selective retrieval, composer attachments, memory moderation)
- [Roadmap: attachments and conversion](../../docs/roadmap/01-deepspace-document-attachments-and-conversion.md)
- [Isolated test runs](../../docs/security/isolated-test-runs.md)
