# ingestion - Document upload validation, extraction, OCR, chunking and embedding pipeline

## Purpose
Turns uploaded documents into searchable content: validates and security-scans uploads, extracts
text/tables (with OCR and vision fallbacks), chunks it, generates embeddings, and tracks progress,
retries, checkpoints and dead-lettering through `IngestionJob` records.

## Layout
```
ingestion/
├── __init__.py
├── models/job.py            IngestionJob model
├── repositories/jobs.py     tenant-scoped job repository
├── services/                See services/README.md
│   ├── conversion/          conversion_service.py, office_writer.py
│   ├── extractors/          base, registry, router, pdf/docx/pptx/xlsx/text extractors,
│   │                        image_ocr, layout_vision, office_fallback, fallback_file
│   ├── parsing/             extraction_quality.py, parser_service.py, table_extractor.py
│   ├── pipeline/            chunking_service.py, embedding_service.py, service.py
│   ├── security/            archive_security.py, malware_scan_service.py
│   └── vision/              ocr_service.py, vision_service.py
└── workers/tasks.py         Celery tasks
```

## Public API / entry points
No HTTP router in this package; it is not registered in `app/main.py`. It is driven by other
packages (e.g. `app/documents/api/documents.py`, `documents/api/collections.py`, `deepspace`).
- `IngestionService` (`services/pipeline/service.py`): `upload_document`, `get_document`, `get_document_status`,
  `list_documents`, `resume_document_from_checkpoint`, `process_ingestion_job`, `compute_retry_delay`.
- `RetryableIngestionError`, `UploadResult`, `DocumentStatusResult`, `make_storage_key(...)`.

## Data models
- `IngestionJob` (`ingestion_jobs`): tenant_id, document_id, status, attempt_count/max_attempts,
  last_error_*, dead_letter_reason/dead_lettered_at, checkpoint_stage/cursor/updated_at, pause_reason,
  resume_count. Registered in `app/infra/database/model_registry.py`.
- Chunks/embeddings live in `app.documents.models` (`document_chunk.py`, `chunk_embedding.py`).

## Background jobs / workers
`workers/tasks.py` (included in `app/infra/worker/celery_app.py`):
- `ingestion.process_job` (`process_ingestion_job(job_id, tenant_id)`), routed to queue `ingestion_heavy`;
  retries on `RetryableIngestionError` using `compute_retry_delay` and `ingestion_max_attempts`.
- `ingestion.ping`, routed to queue `ingestion_light` (the Celery default queue).
- The worker runs `SET ROLE aks_app` and `set_db_tenant_context` before processing.

## Dependencies
- Imports from app packages: `core`, `platform`, `documents`, `providers`, `system`, `auth`, `realtime`.
- Imported by `query`, `documents`, `deepspace`, `auth`, `analytics`,
  `automations`, `integrations`, `platform` (model registry, celery app), `system`.
- Settings (`app.core.config`): `ingestion_max_attempts`, `ingestion_retry_backoff_seconds`,
  `ocr_enabled`, `ocr_engine`, `ocr_model_root`, `ocr_timeout_seconds`, `ocr_max_pages`,
  `ocr_min_confidence`, `ocr_languages`, `ocr_max_image_*`, `malware_scan_enabled`, `malware_scan_required`,
  `malware_scan_host` (default `clamav`), `malware_scan_port`, `malware_scan_timeout_seconds`.
- External: ClamAV (malware scan), RapidOCR ONNX (`rapidocr-onnxruntime`), Celery, embedding/vision providers.

## Security & tenancy notes
- Uploads are validated (`_validate_upload`: extension/MIME compatibility) and scanned
  (`security/malware_scan_service.py`); archives are checked by `security/archive_security.py`.
  Production config validation requires malware scanning enabled and required.
- Repository calls `apply_tenant_scope`; jobs are fetched by `tenant_id` + `job_id`; the worker sets the DB tenant context.

## Tests
Under `backend/tests`: `unit/test_chunking_service.py`, `test_embedding_*.py`, `test_extraction_quality.py`,
`test_extractor*.py`, `test_image_ocr_extractor.py`, `test_malware_scan_service.py`, `test_ocr_service.py`,
`test_pdf_ocr_fallback.py`, `test_table_extractor_and_models.py`, `test_ingestion_service_edges.py`,
`test_ingestion_worker_isolation.py`; `integration/test_ingestion_retries_dead_letter.py`,
`test_ingestion_embedding_cutover.py`, `test_documents_upload_ingestion.py`, `test_forced_ocr_and_vision_fallback.py`.

## Related docs
- [docs/library/06-ingestion-ocr.md](../../docs/library/06-ingestion-ocr.md)
- [docs/library/08-ingestion-recovery-security-observability.md](../../docs/library/08-ingestion-recovery-security-observability.md)
- [docs/documents_hub/03-extraction-ocr-and-quality.md](../../docs/documents_hub/03-extraction-ocr-and-quality.md)
- [docs/documents_hub/04-indexing-jobs-and-recovery.md](../../docs/documents_hub/04-indexing-jobs-and-recovery.md)
