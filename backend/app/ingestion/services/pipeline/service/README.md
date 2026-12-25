# service - Ingestion pipeline orchestration service package

Split from monolithic `service.py` while preserving `from app.ingestion.services.pipeline.service import IngestionService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`IngestionService` + all module symbols) |
| `_base.py` | — | `IngestionServiceMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, helpers, types, constants |
| `service.py` | 1 | `IngestionService` composing all mixins |
| `upload.py` | 8 | upload validation and creation |
| `processing.py` | 8 | job processing, extraction, and embedding |
| `status_and_recovery.py` | 7 | status, listing, retries, and recovery |
