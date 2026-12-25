# ingestion/services - Ingestion pipeline service sub-domains

Index for all service subfolders under `backend/app/ingestion/services/`:

| Subfolder | Modules | Responsibility |
| --- | --- | --- |
| `conversion/` | `conversion_service.py`, `office_writer.py` | Format conversion and Office file writers |
| `extractors/` | (existing) | File-type-specific text/content extractors |
| `parsing/` | `extraction_quality.py`, `parser_service.py`, `table_extractor.py` | Parsing, table extraction, and extraction quality scoring |
| `pipeline/` | `chunking_service.py`, `embedding_service.py`, `service.py` | Core ingestion orchestration, chunking, and embedding |
| `security/` | (existing) | Upload and content security scanners |
| `vision/` | `ocr_service.py`, `vision_service.py` | OCR and vision extraction |

See [ingestion/README.md](../README.md) for data models, Celery workers, dependencies, security,
and tests.
