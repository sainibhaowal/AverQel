# Query conversations and persistence

Query persists conversational turns and query evidence in separate records.
The Query model imports for conversations, messages, and message versions are
compatibility imports of canonical DeepSpace model classes; they do not create
duplicate ORM tables.

## Persistence map

```mermaid
erDiagram
  TENANT ||--o{ QUERY : scopes
  USER ||--o{ QUERY : asks
  QUERY ||--o{ QUERY_CITATION : cites
  DOCUMENT ||--o{ QUERY_CITATION : source
  DOCUMENT_CHUNK ||--o{ QUERY_CITATION : evidence
  TENANT ||--o{ CONVERSATION : scopes
  USER ||--o{ CONVERSATION : owns
  CONVERSATION ||--o{ MESSAGE : contains
  MESSAGE ||--o{ MESSAGE_VERSION : versions
  CONVERSATION ||--o{ MESSAGE : query_turns
```

`queries` stores normalized/original question, filters, `top_k`, answer,
confidence, `cache_hit`, trace ID, tenant/user, and timestamp. `query_citations`
stores tenant, query, document and chunk IDs, snippet, similarity score, rank,
feedback score, and timestamp. Conversation/message storage uses canonical
tables mapped by `app.deepspace.models`; Query conversations use `kind="query"`
and are accessed through `ChatRepository` with tenant and owner constraints.

## Turn lifecycle

```mermaid
sequenceDiagram
  participant API as Query API
  participant QS as QueryService
  participant Chat as ChatRepository
  participant Query as QueriesRepository
  participant Cit as QueryCitation rows
  API->>QS: AuthContext + query + filters
  QS->>Chat: Resolve or create owned query conversation
  QS->>Chat: Persist user message
  QS->>QS: Build prior context and execute retrieval/answer
  QS->>Chat: Persist assistant message and answer metadata
  QS->>Query: Persist query record and cache state
  QS->>Cit: Persist ranked citations
  QS-->>API: QueryExecutionResult
```

Streaming and synchronous execution have different yield timing, but both
persist conversation messages and query evidence through QueryService and its
repositories. Follow-up turns load a bounded previous-message window. History
is tenant, conversation, kind, and owner scoped. Regeneration is constrained
to the latest turn pair; edit-and-regenerate creates an immutable version of
the user message before generating a replacement assistant turn.

## Cache safety

The synchronous `execute` path only builds a cache key for a standalone turn
with no previous conversation messages and no exact table result. Its key
includes tenant, user, the accessible document-set version, normalized query,
filters, `top_k`, embedding provider/model, chat provider/model, and search
mode. The document-set version hashes accessible IDs and each document's
`updated_at`, so changed permissions or indexed content selects a new key.
Entries expire by configured TTL; old entries are not synchronously deleted.

Streamed turns do not use that synchronous answer-cache path. Follow-up turns
bypass it so the model sees the conversation context. Never remove user,
tenant, access-version, or model identity from the cache key without a
permission-safety review.

## Feedback and versions

Citation feedback is attached to the authenticated user's query citation after
the API verifies the query/citation relationship and ownership. Chat message
versions retain prior content and allow a specific version to be activated;
edits should create versions instead of rewriting history in place. Conversation
deletion uses repository behavior and its configured retention/cascade rules;
it must not be documented as deleting original Documents Hub sources.

## Transaction and partial-failure notes

QueryService controls commits through its persistence helpers, while the API
session dependency manages request cleanup. Streaming writes the user message
before retrieval and the assistant result near the end. Therefore a failed or
aborted stream can leave an incomplete conversation turn. Clients should reload
history and use the explicit retry/regenerate flow rather than assume that a
network disconnect rolled back the user message. Query deletion and document
deletion are separate workflows.

## Source references

- `backend/app/query/models/query.py`
- `backend/app/query/models/citation.py`
- `backend/app/deepspace/models/chat/conversation.py`
- `backend/app/deepspace/models/chat/message.py`
- `backend/app/deepspace/models/chat/message_version.py`
- `backend/app/query/repositories/chat.py`
- `backend/app/query/repositories/queries.py`
- `backend/app/query/services/orchestration/service.py`
- `backend/app/query/api/chats.py`
