# Documents Hub architecture and ownership

**Audience:** backend engineers, frontend engineers, and operators. This page
describes the source-document lifecycle and the boundary between Documents Hub
and connected features.

## Component flow

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser / Documents Hub
  participant API as FastAPI documents router
  participant ING as IngestionService
  participant AV as Antivirus scanner
  participant OBJ as Private object storage
  participant DB as PostgreSQL
  participant Q as Celery queue
  participant W as Ingestion worker
  participant EV as Redis user event channel
  B->>API: Authenticated multipart upload + idempotency key
  API->>ING: Validate and upload document
  ING->>AV: Scan original bytes
  AV-->>ING: Clean, rejected, or unavailable
  ING->>OBJ: Write private source object after scan passes
  ING->>DB: Commit document and queued ingestion job
  API-->>B: document_id, queued status, job_id
  API->>EV: Publish document.uploaded
  ING->>Q: Enqueue light/heavy ingestion task
  Q->>W: Process job with tenant context
  W->>OBJ: Read original object
  W->>DB: Persist extraction, chunks and embedding batches
  W->>EV: Publish stage/status progress
  EV-->>B: User-scoped document update
  B->>API: Reconcile status/read after events
```

## Ownership boundaries

| Subsystem | Owns | Does not own |
| --- | --- | --- |
| Documents Hub | Source file, document metadata/status, access, preview, comments, organization, versions and deletion | Chat model answer quality or Query cache |
| Ingestion | Scan, extract, OCR, sanitize, chunk, embed, persist index and recover jobs | Per-query retrieval strategy |
| Query | Search authorized chunks; persist query, citations and conversation turns | Upload bytes, document grants or source deletion |
| Grounded Query table worker | Private complete Parquet derivative for exact attached-table operations | Original CSV/TSV source object |
| Object storage service | Private object reads/writes and cleanup support | Authorization decisions; callers must authorize before access |
| Provider service | Provider configuration and encrypted credentials | Document visibility and tenant access grants |

## Persistent entities

| Entity/table | Main responsibility |
| --- | --- |
| `documents` | Tenant/user ownership, content type, size/hash, security result, status, extraction metadata, version and storage object identity |
| `ingestion_jobs` | Attempt counters, terminal failure, checkpoint stage/cursor, pause reason and resume count |
| `document_chunks` | Sanitized extracted text, order, offsets, metadata, quality, English and language-neutral FTS vectors |
| `chunk_embeddings` | Tenant/document/chunk and provider/model vector records |
| Collection/access tables | Collection membership and access grants used by repository authorization |
| `document_*` organization tables | Tags, folders, saved views, smart collections, rules, runs, shares and other control-plane features |
| `storage_cleanup_jobs` | Durable retry for source/derivative object cleanup when storage is unavailable |

The database model files are under `backend/app/documents/models/` and
`backend/app/ingestion/models/`; migrations define the deployed schema and are
the authority for rollout order.

## Document states

The UI-visible document status and job state progress through `queued`,
`downloading`, `parsing`, `chunking`, `embedding`, and `indexed`, or enter
`failed`/`dead_lettered`. Some formats can finish as download-only/fallback
states with extraction warnings. The persisted `DocumentStatusResult` also
contains active stage, stage progress, security scan result, extraction method,
OCR/vision flags, chunk/embedding counts, checkpoint state, and recovery
availability. Treat those fields as recorded evidence, not inferred provider
configuration.

## Cross-feature flows

- A Query citation refers back to a document/chunk; its preview uses the same
  Documents Hub access routes.
- Collections and document sharing feed repository accessibility checks.
- Document lifecycle webhooks are best-effort delivery; they do not control or
  roll back ingestion.
- Collection chat is a separate collaboration feature with its own roles,
  encryption mode, moderation, and retention. It is not Query chat.
- Deleting a document removes searchable data/access immediately and schedules
  retryable object cleanup when needed.

## Frontend integration points

`frontend/app/dashboard/documents/page.tsx` owns the inventory view;
`[id]/DocumentDetailClient.tsx` owns status/detail/preview actions;
`frontend/lib/api/documents.ts` owns typed API calls. The browser's display is
not a security boundary: every endpoint validates the authenticated caller.

## Source references

- `backend/app/main.py`
- `backend/app/documents/api/documents.py`
- `backend/app/ingestion/services/ingestion_service.py`
- `backend/app/ingestion/workers/tasks.py`
- `backend/app/documents/repositories/documents.py`
- `backend/docs/library/05-documents-production.md`
