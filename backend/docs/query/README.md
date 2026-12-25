# Query backend engineering guide

This guide documents the current AverQel Query backend: authenticated query
execution, retrieval, model selection, streaming, persistence, exact table
operations, and evaluation. It describes the retrieval-first Query product;
Query does not expose DeepSpace's agent tool registry or run a general tool
loop.

## Reading map

```text
backend/docs/query/
├── README.md
├── 01-architecture-and-boundaries.md
├── 02-api-and-access-contract.md
├── 03-streaming-lifecycle.md
├── 04-retrieval-and-evidence.md
├── 05-attachments-and-exact-tables.md
├── 06-conversations-and-persistence.md
├── 07-providers-and-failure-behavior.md
├── 08-testing-and-evaluation.md
├── 09-evaluation-and-retrieval-notes.md # evaluation data and FTS rollout notes
├── 10-frontend-integration.md          # browser submit, SSE, reducer and rendering
└── 11-multilingual-search-rollout.md   # migration, backfill, verification and recovery
```

| Document | Scope |
| --- | --- |
| [01 Architecture and boundaries](01-architecture-and-boundaries.md) | Runtime components, request boundaries, data flow, and ownership |
| [02 API and access contract](02-api-and-access-contract.md) | Routes, inputs, validation, authentication, and authorization |
| [03 Streaming lifecycle](03-streaming-lifecycle.md) | `/queries/stream` SSE from browser fetch through persisted answer |
| [04 Retrieval and evidence](04-retrieval-and-evidence.md) | Accessible scope, adaptive depth, vector/keyword search, fusion, reranking, citations |
| [05 Attachments and exact tables](05-attachments-and-exact-tables.md) | Document reuse, CSV/TSV indexing, bounded calculations, row citations |
| [06 Conversations and persistence](06-conversations-and-persistence.md) | Chat storage, versions, feedback, cache identity, and transaction boundaries |
| [07 Providers and failure behavior](07-providers-and-failure-behavior.md) | Embedding, reranking, answer providers, fallback behavior, and timeouts |
| [08 Testing and evaluation](08-testing-and-evaluation.md) | Test map, safe test commands, evaluation format, operational checks |
| [Query evaluation and retrieval notes](09-evaluation-and-retrieval-notes.md) | Current retrieval evaluation and multilingual FTS rollout evidence |
| [10 Frontend integration](10-frontend-integration.md) | Browser request lifecycle, stream parser, state reducer, rendering and client-only queue |
| [11 Multilingual search rollout](11-multilingual-search-rollout.md) | Safe online schema change, bounded backfill, database target, verification and recovery |

Benchmark tooling, fixtures, run reports, and execution instructions live in
the repository-level [`benchmarks/`](../../../benchmarks/README.md) folder.

## End-to-end map

```mermaid
flowchart TD
  Client[Query UI or API client] --> Auth[API auth, permission, tenant scope]
  Auth --> Validate[Validate request, filters, top_k]
  Validate --> Scope[Resolve accessible document and collection scope]
  Scope --> Attach[Validate attached document IDs]
  Attach --> Table{Exact table operation needed?}
  Table -->|Yes| Dataset[Read prepared private Parquet derivative]
  Table -->|No| Retrieve[RetrievalService]
  Dataset --> Retrieve
  Retrieve --> Mode{Search mode}
  Mode -->|Semantic or hybrid| Embed[Query embedding provider]
  Mode -->|Keyword or hybrid| FTS[PostgreSQL full-text search]
  Embed --> Fuse[Rank/fuse and score evidence]
  FTS --> Fuse
  Fuse --> Rerank[Optional selected reranker]
  Rerank --> Expand[Neighbor expansion and evidence assembly]
  Expand --> Answer[Answer provider with grounded context]
  Dataset --> Answer
  Answer --> Persist[Persist message, query, citation, trace]
  Answer --> Response[JSON response or SSE events]
  Persist --> Response
```

## Source map

| Concern | Implementation |
| --- | --- |
| HTTP routes and request validation | `backend/app/query/api/queries.py`, `chats.py`, `intelligence.py` |
| Public request and stream schemas | `backend/app/query/schemas/queries.py`, `stream_events.py`, `batch.py` |
| Orchestration and persistence | `backend/app/query/services/orchestration/service.py` |
| Evidence retrieval | `backend/app/query/services/retrieval/retrieval_service.py` |
| Search SQL and document scope | `backend/app/documents/repositories/chunks.py`, `documents.py` |
| Embedding and reranking | `backend/app/ingestion/services/pipeline/embedding_service.py`, `backend/app/query/services/retrieval/reranker_service.py` |
| Answer generation and SSE encoding | `backend/app/query/services/generation/answer_service.py` |
| Conversation and query rows | `backend/app/query/repositories/chat.py`, `queries.py` |
| Browser stream parser and reducer | `frontend/app/dashboard/query/_hooks/useQueryStream.ts`, `_lib/stream-protocol.ts`, `_lib/thread-reducer.ts` |

The public API prefix is configured by `settings.api_prefix`; the deployed
default is `/api/v1`. Route paths below are shown relative to that prefix.
Documents Hub remains the system of record for source files and access grants.

## Non-goals and compatibility

- Query is not the document upload or ingestion service. It references
  Documents Hub document IDs and uses its access checks.
- Query's answer model is distinct from embedding and reranking providers.
- The streaming and non-streaming routes share Query orchestration, but expose
  different response transports.
- A table operation is a constrained calculation over the entire validated
  table, not a general Python/SQL execution tool.
- These guides describe repository behavior. They do not prove that a deployed
  database has a particular migration head or that a deployment is healthy.

## Related documentation

- [Documents Hub backend guide](../documents_hub/README.md)
- [Built-in local ONNX providers](../providers/01-local-onnx-models.md)
- [Documents Hub production contract](../library/05-documents-production.md)
- [Backend testing and isolation](../platform/03-testing.md)
- [Existing Query UI surface contract](../../../frontend/app/dashboard/query/README.md)
