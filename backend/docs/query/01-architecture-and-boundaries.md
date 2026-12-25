# Query architecture and boundaries

**Audience:** backend engineers, API integrators, and operators. This page
describes the request path and which subsystem owns each responsibility.

## Component map

```mermaid
flowchart LR
  Browser[Query page and stream hook] --> API[FastAPI queries router]
  API --> Auth[AuthContext, permission and tenant checks]
  API --> Service[QueryService]
  Service --> Selection[ProviderSelectionService]
  Service --> Retrieval[RetrievalService]
  Retrieval --> Docs[DocumentsRepository access scope]
  Retrieval --> Chunks[ChunksRepository vector and FTS SQL]
  Retrieval --> Embed[EmbeddingService]
  Retrieval --> Rank[RerankerService]
  Service --> Answer[AnswerService]
  Answer --> ChatProvider[Selected chat provider]
  Service --> Persist[Query and chat repositories]
  Persist --> DB[(Tenant-scoped PostgreSQL)]
  Retrieval --> DB
  Embed --> Inference[Local ONNX or configured embedding provider]
  Rank --> Inference
  Answer --> Redis[(Permission-scoped query cache)]
  Service --> SSE[JSON response or SSE]
  SSE --> Browser
```

## Request stages

1. `queries.router` authenticates the request and enforces `queries:run` for
   Query endpoints. The request tenant is compared with `AuthContext.tenant_id`.
2. The API validates the body through `QueryRequest`, validates filter names,
   and bounds `top_k` using the active settings.
3. `QueryService` applies quota checks, resolves the collection/document scope,
   and validates explicitly attached documents. Attached IDs must refer to
   indexed, non-quarantined documents accessible to the authenticated user.
4. `RetrievalService` independently resolves accessible document IDs before it
   searches. An explicit requested document set is intersected with that
   accessible set.
5. Evidence is retrieved, optionally reranked, expanded to nearby chunks, and
   converted into citation payloads. Attached table calculations can add
   bounded, exact result chunks.
6. `AnswerService` receives the query, permitted conversation context, retrieved
   evidence, citations, selected chat provider candidates, and thinking option.
7. Query persists the user and assistant messages, query/citation records, and
   trace metadata. The caller receives a JSON result or an SSE event stream.

The API and ingestion layers own separate work. Query does not upload source
bytes, bypass the malware scan, create embeddings for document chunks, or
change document sharing. See the [Documents Hub guide](../documents_hub/README.md)
for source lifecycle and indexing.

## Data ownership

| Data | Owner | Query behavior |
| --- | --- | --- |
| Original file and document status | Documents Hub | Read through authorized document repositories |
| Extracted chunks and embeddings | Ingestion / Documents Hub | Search; Query does not rewrite them |
| Collection and direct-share grants | Documents Hub | Used to constrain accessible source IDs |
| Conversation, messages, versions | Query chat repositories | User and tenant scoped |
| Query run and citations | Query repositories | Persisted with trace and source IDs |
| Table derivative | Grounded Query dataset worker | Read only after source access and readiness checks |
| Provider credentials | Provider subsystem | Selected through provider selection; credentials are not copied into citations |

## Synchronous and streaming routes

`POST /queries` executes the synchronous service using a worker thread for the
blocking SQLAlchemy and retrieval path, then returns one `QueryResponse`.
`POST /queries/stream` returns `text/event-stream`; it yields Query status,
evidence metadata, and answer events as they are generated. Both routes enforce
the same Query permission, tenant match, top-k limits, filter validation, and
document scope rules.

The `/intelligence/query` and `/intelligence/batch` endpoints are alternate
non-streaming service entry points. They do not use the `/queries` rate-limit
wrapper in `queries.py`; their exact current guards are in
[`api/intelligence.py`](../../app/query/api/intelligence.py). Do not assume API
routes are interchangeable solely because they call `QueryService`.

## Security invariants

- Tenant identity comes from the authenticated context, not a caller-selected
  database filter alone.
- Document IDs supplied by clients are intersected with repository-enforced
  accessibility before retrieval.
- Database work executes under the configured application role and tenant RLS
  context through the normal session dependencies.
- Citation and preview links identify sources; they do not grant access. The
  linked Documents Hub route performs its own authorization.
- Query does not expose DeepSpace's broad tool registry. There is no general
  agent loop in this path.

## Failure boundaries

Request validation and denied scope fail before answer generation. Provider
selection, embedding, reranking, SQL retrieval, answer generation, and message
storage can fail at different stages. Streaming may already have emitted
events when a later stage fails; clients must treat `error` as a failed turn
and `done` as the stream terminator, not infer completion from an open socket.

## Source references

- `backend/app/query/api/queries.py`
- `backend/app/query/services/orchestration/service.py`
- `backend/app/query/services/retrieval/retrieval_service.py`
- `backend/app/documents/repositories/documents.py`
- `backend/app/query/repositories/chat.py`
