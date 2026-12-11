# Documents Hub backend engineering guide

This directory is the backend-facing map for the Documents Hub: source upload,
security scanning, extraction, OCR, chunking, embeddings, retrieval-ready
storage, access control, collections, organization, previews, lifecycle events,
recovery, and deletion. It is grounded in the current repository and links to
the longer-standing `backend/docs/library/` contracts instead of moving or
replacing them.

## Documentation tree

```text
backend/docs/documents_hub/
├── README.md                              # System map and navigation
├── 01-architecture-and-ownership.md      # Components, ownership and state flow
├── 02-upload-and-security-gate.md         # Multipart upload, idempotency, scan
├── 03-extraction-ocr-and-quality.md       # Extractors, conversion, OCR, quality
├── 04-indexing-jobs-and-recovery.md       # Chunking, embeddings, checkpoints
├── 05-tenant-access-and-sharing.md        # RLS, visibility, shares and links
├── 06-collections-and-organization.md    # Collections, tags, folders, rules
├── 07-events-streams-and-webhooks.md      # Redis SSE, lifecycle webhooks
├── 08-previews-versions-and-actions.md    # Read, preview, versions, AI, comments
├── 09-storage-deletion-and-retention.md  # Objects, cleanup jobs, purge boundary
├── 10-api-route-and-schema-map.md         # Route inventory and schema map
├── 11-testing-and-operations.md           # Isolation, checks, troubleshooting
└── 12-frontend-workflows.md               # Browser surfaces and API integration
```

## System context

```mermaid
flowchart LR
  UI[Documents Hub web UI] --> API[Authenticated documents API]
  API --> Gate[Validation, quota, idempotency and malware scan]
  Gate --> Store[(Private object storage)]
  Gate --> DB[(Tenant-scoped PostgreSQL)]
  Gate --> Queue[Celery ingestion queue]
  Queue --> Worker[IngestionService workers]
  Worker --> Extract[Parser and extractor registry]
  Extract --> OCR[RapidOCR CPU ONNX / optional vision fallback]
  Extract --> Chunk[Sanitize, quality, chunk]
  Chunk --> Embed[EmbeddingService]
  Embed --> Infer[Configured provider; local ONNX available]
  Worker --> DB
  Worker --> Events[User/tenant document updates]
  Events --> UI
  API --> Read[Authorized read, preview, sharing, organization]
  Read --> Store
  Read --> DB
  Query[Grounded Query] --> DB
  Query --> Store
```

Documents Hub owns original source bytes, document records, security state,
ingestion jobs, extracted chunks, vectors, user/collection access, and source
deletion. Query consumes authorized chunks and may create its own private
table derivative; it does not own or replace the original document pipeline.

## Guide map

| Guide | What it covers |
| --- | --- |
| [01 Architecture and ownership](01-architecture-and-ownership.md) | Runtime components, data ownership, status flow, and system boundaries |
| [02 Upload and security gate](02-upload-and-security-gate.md) | Upload validation, malware gate, idempotency, transaction and queue contract |
| [03 Extraction, OCR and quality](03-extraction-ocr-and-quality.md) | Format routing, native extraction, conversion, OCR, sanitization and quality evidence |
| [04 Indexing jobs and recovery](04-indexing-jobs-and-recovery.md) | Chunk/vector persistence, queues, checkpoints, retries, resume and reprocess |
| [05 Tenant access and sharing](05-tenant-access-and-sharing.md) | Tenant RLS, per-user visibility, collections, direct grants, bearer links |
| [06 Collections and organization](06-collections-and-organization.md) | Collection membership, folders/tags, saved/smart views, rules and schedules |
| [07 Events, streams and webhooks](07-events-streams-and-webhooks.md) | Upload/status notifications, ticketed SSE, signed lifecycle webhook delivery |
| [08 Previews, versions and actions](08-previews-versions-and-actions.md) | Full text, page render, row pages, versions, comments, AI actions and quality |
| [09 Storage, deletion and retention](09-storage-deletion-and-retention.md) | Private object keys, synchronous deletion, cleanup retry, retention boundary |
| [10 API route and schema map](10-api-route-and-schema-map.md) | Documents, collection, security and organization router inventory |
| [11 Testing and operations](11-testing-and-operations.md) | Safe test commands, operational evidence, diagnosis and release checks |
| [12 Frontend workflows](12-frontend-workflows.md) | Inventory, upload, live status, preview, organization and browser API clients |

## Existing detailed documents

- [Documents production contract](../library/05-documents-production.md)
- [OCR runtime contract](../library/06-ingestion-ocr.md)
- [Documents Hub workflows and route map](../library/07-documents-hub-workflows.md)
- [Ingestion recovery, security and observability](../library/08-ingestion-recovery-security-observability.md)
- [User-visible Documents Hub behavior](../library/09-documents-hub-user-guide.md)
- [Heavy-file and table processing](../library/01-heavy-file-processing-architecture.md)
- [Collection chat custody boundary](../library/10-collection-chat-encryption.md)
- [Collection chat contract](../library/11-collection-chat.md)
- [Collection-room workflow](../library/12-collection-rooms.md)

## Code ownership map

| Area | Source paths |
| --- | --- |
| Document routes, previews and lifecycle API | `backend/app/documents/api/documents.py` |
| Collections, access grants and collaborative chat | `backend/app/documents/api/collections.py` |
| Tags, folders, views, classification and schedules | `backend/app/documents/api/organization.py` |
| Collection device, blocking, moderation and push security | `backend/app/documents/api/collection_security.py` |
| Document, chunk and collection models | `backend/app/documents/models/` |
| Access and storage repository queries | `backend/app/documents/repositories/` |
| Upload, extraction, chunk and embedding orchestration | `backend/app/ingestion/services/ingestion_service.py` |
| Extractors, OCR, conversion and malware scan | `backend/app/ingestion/services/` |
| Ingestion workers and tasks | `backend/app/ingestion/workers/tasks.py`, `backend/app/documents/workers/` |
| Object storage and deletion cleanup | `backend/app/system/services/storage_service.py`, `storage_lifecycle.py`, cleanup workers |
| Browser inventory and document detail | `frontend/app/dashboard/documents/`, `frontend/lib/api/documents.ts` |

The API router is mounted from `backend/app/main.py` under
`settings.api_prefix` (normally `/api/v1`). This documentation is not a
deployment status report. Consult the release index for target-specific
migration and runtime evidence.
