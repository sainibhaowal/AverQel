# Query attachments and exact table operations

Query attachments always reference a Documents Hub document. The upload and
malware scan remain in Documents Hub; Grounded Query adds a separate Parquet
derivative for exact CSV/TSV operations.

## Attachment and table flow

```mermaid
flowchart TD
  File[User selects file] --> Hash[Browser computes SHA-256]
  Hash --> Resolve[POST /queries/attachments/resolve]
  Resolve -->|Accessible indexed duplicate| Attach[Attach existing document ID]
  Resolve -->|Not found or inaccessible| Upload[Documents Hub upload and scan]
  Upload --> Ingest[Extract, chunk, embed, index]
  Ingest --> Pick[Query attachment selection]
  Attach --> Validate[Server verifies owner access, status and quarantine]
  Pick --> Validate
  Validate --> Table{CSV or TSV?}
  Table -->|Yes| Prepare[Queue queries.index_dataset]
  Prepare --> Worker[Validate full source and build private Parquet]
  Worker --> Ready[Ready status and bounded row preview]
  Table -->|No| RAG[Ordinary authorized retrieval]
  Ready --> Plan[Model proposes constrained operation plan]
  Plan --> Check[Validate allowlist, identifiers, filters and bounds]
  Check --> Run[Execute against complete derivative]
  Run --> Ground[Add exact result and table citations to grounded context]
  RAG --> Ground
  Ground --> Answer[AnswerService synthesizes cited answer]
```

## Reuse and upload

Before transferring bytes, the frontend can call
`POST /queries/attachments/resolve` with a SHA-256 fingerprint. The repository
returns a match only when the document is accessible to the caller in the
current tenant and is eligible for reuse. `GET /queries/attachments` searches
accessible indexed candidates. If no eligible match exists, the regular
Documents Hub upload path owns upload validation, malware scanning, object
storage, ingestion, and document status.

`filters.attached_document_ids` is limited to 10 IDs. Query validates each ID
before it begins a streamed response; an inaccessible ID returns a generic
not-found error, while an accessible document that is not indexed returns a
conflict. Attachment does not add the document to a collection or grant access.

## Derivative preparation and lifecycle

After the source is indexed in Documents Hub, the browser may call
`POST /queries/datasets/{document_id}/prepare`. The route accepts a document ID
and retry flag, not table bytes. The worker task
`queries.index_dataset` runs on `grounded_query_datasets`, reads the already
stored source object, and writes a private tenant-scoped Parquet derivative.
The status endpoint returns `queued`, `processing`, `ready`, or `failed`, with
stage/progress metadata. A stale processing state is reconciled by the status
path; failed preparation can be retried.

## Validation and calculation limits

Current constants in `dataset_indexing.py`:

| Limit | Value |
| --- | ---: |
| CSV/TSV source size | 25 MiB |
| Data rows | 1,000,000 |
| Columns | 256 |
| Returned query rows | 100 |
| Result rows cited as examples | 20 |
| Filter clauses | 10 |
| Group-by columns | 3 |
| Row preview API | up to 200 rows per request |

The entire file is validated before publishing the derivative. Invalid UTF-8,
malformed quoting, empty or case-insensitive duplicate headers, inconsistent
row width, reserved source-row columns, and limit overflows fail rather than
silently dropping data. The derivative tracks source row numbers (header is row
1). The browser only fetches bounded row windows.

For table operations, the model supplies a typed operation plan against schema
metadata. Application validation constrains operations to the allowlisted
filters, sort, count, sum, average, min/max, and grouping forms implemented in
`execute_dataset_plan`. The plan is evaluated against the complete derivative;
the raw table is not sent to the planner. Unsupported or malformed plans fail
closed. The result can be combined with ordinary RAG evidence before answer
synthesis.

## Access and deletion

The derivative is addressed by tenant and document, stored privately, and
served only after the source document access check. Query preview responses are
private/no-store and bounded. Source deletion enqueues derivative cleanup along
with other document-owned artifacts. The source remains the authority for
sharing, quarantine, and lifecycle state.

## API and implementation map

| Path | Implementation |
| --- | --- |
| Attachment resolve/list and dataset prepare/status/rows | `backend/app/query/api/queries.py` |
| Request/response types | `backend/app/query/schemas/queries.py` |
| CSV/TSV validation, derivative, plan validation and execution | `backend/app/query/services/dataset_indexing.py` |
| Background indexing task | `backend/app/query/workers/dataset_indexing.py` |
| Source authorization and storage | `backend/app/documents/repositories/documents.py`, `backend/app/system/services/storage_service.py` |
| Query composer and dataset preview | `frontend/app/dashboard/query/_lib/query-uploads.ts`, `_components/QueryDatasetPreview.tsx`, `QueryComposer.tsx` |

See [Documents Hub upload and processing](../documents_hub/02-upload-and-security-gate.md)
for the original-source upload contract and
[`library/05-documents-production.md`](../library/05-documents-production.md)
for existing detailed table limits and citations.
