# Documents Hub storage, deletion and retention

Original document bytes are stored in private object storage. PostgreSQL
records tenant ownership, object identity, status, and index metadata. Object
storage URLs/keys are not authorization tokens; application routes must
authorize before calling storage services.

## Source lifecycle and cleanup

```mermaid
flowchart TD
  Upload[Scanned and accepted source] --> Key[Generated private tenant/document object key]
  Key --> Original[(Original source object)]
  Upload --> DB[(Document and ingestion records)]
  DB --> Index[Chunks, vectors, FTS and derivative records]
  Delete[Authorized delete request] --> Access[Revalidate tenant and document access]
  Access --> Tombstone[Remove active searchable state / mark deleted]
  Tombstone --> Derivatives[Queue derivative and artifact cleanup]
  Tombstone --> ObjectDelete[Delete original source object]
  ObjectDelete --> Result{Storage delete succeeded?}
  Result -->|Yes| Complete[Persist deletion result]
  Result -->|Temporary failure| CleanupJob[Durable storage_cleanup_jobs retry]
  CleanupJob --> Retry[Maintenance cleanup worker]
  Retry -->|Success| Complete
  Retry -->|Still failing| CleanupJob
```

The delete API validates current document access and ownership/permissions,
then removes searchable data and active access immediately. If object storage
is temporarily unavailable, it records a durable cleanup retry rather than
reporting that the bytes are already physically removed. Derivative cleanup
includes Grounded Query table files and other document-owned artifacts as
implemented by lifecycle adapters.

## Object identity and private access

Document rows contain `storage_bucket` and `storage_object_key` plus source
hash, size, content type, uploader and tenant. The storage service mediates
reads/writes; route code validates access before downloads, full-text preview,
page render, exports, share-link resolution, and restore. Never expose raw
bucket/object credentials or construct public object URLs for private content.

## Cleanup and retry state

`storage_cleanup_jobs` tracks cleanup requests for object deletion that cannot
finish synchronously. Inspect job state, attempt, error class, resource kind,
and tenant/document identity during operations. Retrying cleanup is distinct
from reingesting a document. A cleanup retry must be idempotent and must not
recreate a document or its embeddings.

## Retention and deletion boundaries

Document deletion, tenant/account erasure, storage archive, and permanent
purge are different lifecycle operations. Current retention policies in the
repository are archive-first and permanent purge is disabled. Do not infer
physical erasure from a UI disappearance or soft-delete flag. Use the approved
retention/erasure runbooks for cross-domain cleanup, backup expiry, and external
storage reconciliation.

## Recovery and compatibility

- Keep database state and object cleanup durable across restarts.
- Preserve cleanup job rows until success or an explicit audited terminal
  decision.
- Do not delete the source object before document ownership/access and required
  deletion records have been committed.
- Ensure reingest/restore paths cannot silently attach old chunks or vectors to
  new source bytes.
- Run migration and cleanup behavior against the isolated test database and
  disposable object storage before release.

## Source references

- `backend/app/system/services/storage_service.py`
- `backend/app/system/services/storage_lifecycle.py`
- `backend/app/system/services/storage_lifecycle_adapters.py`
- `backend/app/system/models/storage_cleanup.py`
- `backend/app/documents/api/documents.py`
- `backend/app/documents/services/deletion_service.py`
- [Backup and disaster recovery](../storage/01-storage-backup-and-disaster-recovery.md)
- [Storage retention production guide](../storage/02-storage-retention-production-guide.md)
