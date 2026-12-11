# Documents Hub testing and operations

This guide covers safe verification and first-response diagnosis. It is not a
deployment health report. All database-backed tests use disposable isolated
services; never run them against an active Documents Hub environment.

## Validation map

```mermaid
flowchart TD
  Change[Document change] --> Unit[Unit: extraction, OCR, validation, schemas]
  Change --> DB[Isolated DB: routes, models, migrations, access]
  Change --> Worker[Isolated worker/storage: jobs, retries, cleanup]
  Change --> Security[Security: upload, tenant, share, quarantine]
  Change --> Browser[Frontend tests: upload, status, preview, organization]
  DB --> Proof[Inspect exact reports and migration output]
  Worker --> Proof
  Unit --> Proof
  Security --> Proof
  Browser --> Proof
```

## Test areas

| Change | Relevant suites |
| --- | --- |
| Upload validation and malware gate | `backend/tests/unit/test_ocr_service.py`, image extractor tests, upload security/tenancy suites |
| OCR and extraction | `backend/tests/unit/test_ocr_service.py`, `test_image_ocr_extractor.py`, extractor and vision tests |
| Chunking and embedding | ingestion service/chunking/embedding unit tests and isolated worker integration tests |
| Query-facing document permission | `backend/tests/security/test_retrieval_tenant_isolation.py`, `backend/tests/integration/test_query_dataset_index_access.py` |
| Document access and tenant RLS | `backend/tests/security/test_upload_security_tenancy.py`, `test_tenant_isolation_auth.py`, route-specific document tests |
| Collections, share links and collection chat | collection route, moderation, device, encryption and tenant security suites |
| Organization and durable runs | smart collection, classification, schedule and organization integration suites |
| Events and webhooks | delivery signature, retry, ticket, idempotency and event-stream tests |
| UI workflows | `frontend/e2e/documents-hub-workflows.spec.ts` and `frontend/tests/unit/features/documents/` |

Find the current canonical test commands and opt-ins in
[`../platform/03-testing.md`](../platform/03-testing.md) and
[`../security/isolated-test-runs.md`](../security/isolated-test-runs.md).
Database-backed tests must use `./backend/scripts/test-isolated.sh`; database-
free backend tests can run from `backend/` with `pytest -m unit_no_db`.
Frontend browser tests must use the documented disposable browser target.

## Operational triage

1. **Health and dependencies:** check API/worker health, PostgreSQL, Redis,
   object storage, ClamAV policy, and model/inference availability.
2. **Security:** inspect scan result, quarantine flag, and reason before
   retrying or making a document searchable.
3. **Document state:** use `GET /documents/{id}/status` for stage, progress,
   attempts, error code, checkpoint, and extraction/index counts.
4. **Extraction quality:** use `GET /documents/{id}/quality` for method,
   coverage, OCR/vision and warnings; avoid inferring from service settings.
5. **Queues and resource use:** inspect light/heavy queue depth, age, retries,
   processing latency, and worker CPU/memory before scaling concurrency.
6. **Storage cleanup:** inspect `storage_cleanup_jobs` and retry state when
   object deletion is pending.
7. **Events and webhooks:** reconcile browser status from DB; inspect webhook
   delivery history separately from ingestion success.

## Migration and deployment checks

Check the source Alembic graph and the intended target's applied revision
separately. A successful isolated migration proves application in the test
database only. Apply migrations through the reviewed release procedure before
deploying code that requires them; do not reset, stamp, or manually edit the
version table as a shortcut. Keep workers and API on compatible release/config
versions, and verify scheduler/maintenance queues when deploying automation or
cleanup changes.

## Evidence and incident data

Record document ID, job ID, trace ID, stage, attempt count, error code, and
checkpoint time. Do not copy document bytes, extracted text, access tokens,
share-link tokens, provider credentials, or raw prompts into logs or incident
tickets. Distinguish a local passing test from staging/production migration or
deployment evidence.

## Related runbooks

- [Documents Hub workflows](../library/07-documents-hub-workflows.md)
- [Ingestion recovery and observability](../library/08-ingestion-recovery-security-observability.md)
- [Production end-to-end verification](../platform/04-end-to-end-verification.md)
- [VPS deployment process](../release/04-vps-deployment.md)
