# Query API and access contract

Routes in this guide are relative to the configured API prefix (normally
`/api/v1`). JSON schemas are defined in `backend/app/query/schemas/`; FastAPI
response models and decorators are authoritative if this summary differs.

## Route inventory

All `/queries` endpoints below require `queries:run` and authenticated user
context. `/intelligence` endpoints use authenticated context plus explicit
request-tenant matching. `/chats` uses `queries:run` and conversation ownership.

| Method and path | Purpose |
| --- | --- |
| `POST /queries` | Execute one grounded query; JSON answer and citations |
| `POST /queries/stream` | Execute a query and stream status, metadata, answer, outputs, and completion events |
| `GET /queries/capabilities/chat` | Return selected chat provider capability summary without live model discovery |
| `POST /queries/attachments/resolve` | Reuse an accessible document by SHA-256; no upload bytes accepted |
| `GET /queries/attachments` | Paginated search of the user's accessible indexed attachment candidates |
| `POST /queries/datasets/{document_id}/prepare` | Queue table derivative indexing for an accessible CSV/TSV source |
| `GET /queries/datasets/{document_id}/status` | Read or reconcile table indexing state |
| `GET /queries/datasets/{document_id}/rows` | Read a bounded row window from an authorized prepared table |
| `POST /queries/{query_id}/citations/{chunk_id}/feedback` | Record feedback for an owned citation |
| `POST /intelligence/query` | Non-streaming Query service entry point |
| `POST /intelligence/batch` | Sequential batch of non-streaming Query requests |
| `GET /chats` | List the authenticated user's conversations |
| `GET /chats/{conversation_id}/messages` | Read paginated message history |
| `PATCH /chats/{conversation_id}` | Update conversation metadata |
| `DELETE /chats/{conversation_id}` | Delete one owned conversation |
| `POST /chats/bulk-delete` | Delete requested owned conversations in a batch |
| `DELETE /chats/{conversation_id}/messages/{message_id}` | Delete a message under its owned conversation |
| `PATCH /chats/{conversation_id}/messages/{message_id}` | Edit the latest user turn |
| `PATCH /chats/{conversation_id}/messages/{message_id}/versions/{version_id}/activate` | Activate an existing message version |
| `POST /chats/{conversation_id}/messages/{message_id}/regenerate/stream` | Regenerate the latest assistant turn as SSE |
| `POST /chats/{conversation_id}/messages/{message_id}/edit-and-regenerate/stream` | Edit the latest user message and stream a regenerated answer |

The legacy and current endpoints should be documented separately when their
guards, response models, or rate limits differ. See the route modules for the
complete decorators: `queries.py`, `intelligence.py`, and `chats.py`.

## Request contract

`QueryRequest` accepts:

| Field | Constraints and behavior |
| --- | --- |
| `query` | Required non-empty text; whitespace is normalized; maximum 4,000 characters |
| `top_k` | Required integer, then bounded by configured Query minimum/maximum |
| `conversation_id` | Optional existing conversation ID; ownership is verified by Query repositories |
| `conversation_kind` | Literal `query` for this API model |
| `search_mode` | `hybrid`, `semantic`, or `keyword`; default `hybrid` |
| `thinking_enabled` | Boolean request to include provider reasoning events where supported |
| `filters.document_ids` | Optional document allowlist; every ID still needs caller access |
| `filters.attached_document_ids` | At most 10 accessible, indexed, non-quarantined documents |
| `filters.collection_id` | Optional collection scope; membership/access is resolved server-side |
| `filters.created_at_from`, `created_at_to` | Optional date range; validator rejects reversed ranges |
| `filters.source_types` | Optional bounded source-type filters |
| `filters.min_extraction_coverage`, `max_extraction_coverage` | Optional values from 0 to 1; reversed bounds are rejected |

The API rejects unknown filter keys. Do not pass an arbitrary query plan,
tenant ID, provider credential, SQL expression, or raw table operation as a
filter.

## Authorization sequence

```mermaid
sequenceDiagram
  participant C as Client
  participant A as FastAPI dependency
  participant Q as Query API
  participant D as DocumentsRepository
  participant R as RetrievalService
  C->>A: Bearer-authenticated request
  A->>A: Build AuthContext and enforce queries:run
  A->>Q: Request body + request tenant context
  Q->>Q: Compare request tenant with AuthContext tenant
  Q->>D: Resolve accessible collection/document scope
  D->>D: Apply tenant RLS and per-user grants
  D-->>Q: Authorized document IDs only
  Q->>R: Execute with authorized scope
  R->>D: Recheck accessible document IDs before search
  R-->>Q: Evidence rows inside authorized scope
```

Exact route-specific dependencies remain in the route code. The tenant
comparison is not a replacement for database RLS or per-document access checks.

## Responses and errors

Non-streaming query responses contain `answer`, `confidence`, `citations`,
`trace_id`, `cached`, and optional `conversation_id`. Citation items carry
document/chunk IDs, filename, snippet, similarity score, source type, and
optional section/page/table-row metadata.

The shared error handler returns structured API errors. Relevant validation or
scope outcomes include `QUERY_VALIDATION_ERROR`, `INVALID_FILTER_FIELD`,
`TOP_K_OUT_OF_RANGE`, `TENANT_SCOPE_MISMATCH`, generic `DOCUMENT_NOT_FOUND`,
`DOCUMENT_NOT_INDEXED`, and provider availability errors. Error bodies must not
disclose whether an inaccessible foreign document ID exists.

## Rate limits and input bounds

`POST /queries` and `/queries/stream` invoke the per-user Query rate limit in
`RateLimitService`. They validate top-k limits before calling `QueryService`.
Dataset rows are bounded by `start_row` and `limit`; source access and private
no-store behavior are enforced at that endpoint. Batch size limits and route
specific bounds should be verified from the current Pydantic schema before
client-side validation is changed.

## API evolution rules

- Add request fields through Pydantic schemas with explicit validation.
- Keep old filter meanings and response fields compatible unless the API is
  deliberately versioned.
- Add tests for both allowed and denied scope when changing access behavior.
- Update the frontend stream union and backend event schema together when an
  SSE payload changes.
- Update this route map and the in-app Query guide for user-visible changes.

## Source references

- `backend/app/query/api/queries.py`
- `backend/app/query/api/intelligence.py`
- `backend/app/query/api/chats.py`
- `backend/app/query/schemas/queries.py`
- `backend/app/query/schemas/chats.py`
- `backend/app/auth/rbac.py`
- `backend/app/auth/tenancy.py`
