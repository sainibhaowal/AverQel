# Documents Hub indexing jobs and recovery

After the source has passed upload security checks, the ingestion worker turns
it into chunks and model vectors. The job row is durable and carries progress,
retry and checkpoint state. Resume preserves committed embedding batches;
reprocess intentionally starts a clean pass.

## Worker pipeline

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> downloading
  downloading --> parsing
  parsing --> chunking
  chunking --> embedding
  embedding --> indexed
  downloading --> failed
  parsing --> failed
  chunking --> failed
  embedding --> failed
  failed --> queued: retry
  dead_lettered --> queued: authorized retry
  embedding --> embedding: checkpoint resume
  indexed --> [*]
```

```mermaid
flowchart LR
  API[Document/job committed] --> Route[Choose light or heavy queue]
  Route --> Celery[ingestion.process_job]
  Celery --> Ctx[SET ROLE aks_app + tenant context]
  Ctx --> Read[Read source from private storage]
  Read --> Parse[Extract and sanitize]
  Parse --> Chunks[Create ordered chunks and FTS metadata]
  Chunks --> Embed[Embed configured batches]
  Embed --> Commit[Commit batch and checkpoint cursor]
  Commit --> More{Remaining chunks?}
  More -->|Yes| Embed
  More -->|No| Indexed[Set document and job indexed]
```

The task entry point is `ingestion.process_job` in
`backend/app/ingestion/workers/tasks.py`. It validates tenant/job UUIDs, sets
application role and RLS tenant context, invokes `IngestionService`, and
retries `RetryableIngestionError` with configured exponential delay/max
attempts. Logs carry job/document/tenant identifiers, not extracted content.

## Checkpoint contract

`IngestionJob` stores `checkpoint_stage`, `checkpoint_cursor`, checkpoint
timestamp, pause reason, resume count, attempt count, maximum attempts, last
error, and dead-letter metadata. Embedding progress commits by batch. A process
restart can resume only work covered by committed checkpoints; an in-flight
uncommitted batch may be recalculated. Chunk uniqueness and repository writes
must preserve idempotent replacement semantics.

## Recovery operations

| Operation | Meaning | Data effect |
| --- | --- | --- |
| `POST /documents/{id}/resume` | Continue from a saved embedding checkpoint | Preserve committed chunks and vectors; process remaining work |
| `POST /documents/bulk/resume` | Resume eligible set of documents | Same checkpoint-preserving behavior, per-item results |
| `POST /documents/{id}/reingest` | Start a new source processing pass | Clears/replaces index state according to service behavior |
| `POST /documents/bulk/reprocess` | Explicitly reprocess selected documents | Starts over; not a synonym for resume |
| `POST /documents/bulk/retry` | Retry failed/dead-lettered items | Preserves checkpoint where a supported checkpoint exists |

Only authorized callers can request recovery. `GET /documents/{id}/status`
reports `recovery_available`, recovery reason/stage, last checkpoint, remaining
chunk count, resume count, job attempts, and terminal errors. The UI should not
label a job as resumable unless the persisted API says recovery is available.

## Queue and resource isolation

Light/heavy routing is selected from file type/size policy in
`IngestionService._choose_ingestion_queue`; production uses dedicated light and
heavy ingestion worker services. A queue backlog should be diagnosed before
increasing concurrency; heavy OCR/Office workloads consume CPU and memory.
Grounded Query table indexing uses a separate `grounded_query_datasets` queue
and is not part of this source ingestion worker.

## Retry and terminal states

Retryable task exceptions use Celery retries. Service failures persist a
failure code/message and can become `failed` or `dead_lettered` according to
retryability and attempt limits. A stale queued job can be reconciled by the
status path after the configured stale threshold. Preserve operator-visible
failure reasons while redacting sensitive data.

## Source references

- `backend/app/ingestion/workers/tasks.py`
- `backend/app/ingestion/services/ingestion_service.py`
- `backend/app/ingestion/models/ingestion_job.py`
- `backend/app/ingestion/repositories/ingestion_jobs.py`
- `backend/app/documents/api/documents.py`
- [Recovery and observability runbook](../library/08-ingestion-recovery-security-observability.md)
- [Heavy file processing](../library/01-heavy-file-processing-architecture.md)
