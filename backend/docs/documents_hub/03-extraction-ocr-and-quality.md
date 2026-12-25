# Documents Hub extraction, OCR and quality

Extraction converts a scanned original into sanitized text and structured
metadata. The extractor router selects format-specific handlers; OCR is used
for images and when a supported document page lacks sufficient native text.
Extraction warnings and quality metadata remain attached to the document.

## Extraction path

```mermaid
flowchart TD
  Source[Private original object] --> Detect[Resolve supported format and content type]
  Detect --> Native{Native text extractor available?}
  Native -->|Yes| Extract[PDF, DOCX, PPTX, XLSX, text/code parser]
  Native -->|No or sparse page| Convert[Office-to-PDF or image render fallback]
  Convert --> OCR[RapidOCR / ONNX Runtime CPU / PP-OCRv5]
  Extract --> Sanitize[Normalize and sanitize extracted text]
  OCR --> Sanitize
  Sanitize --> Metadata[Method, coverage, language, warnings and OCR flags]
  Metadata --> Quality[Page/chunk quality and information yield]
  Quality --> Chunk[Chunking and downstream embedding]
```

## Format routing

`ExtractorRouter` and its registry are the source of truth for supported
formats. Current routes include native PDF text, TXT/Markdown/code text,
DOCX/PPTX/XLSX extractors, images through OCR, and legacy Office conversion
fallbacks. CSV/TSV is extracted as a document and later can receive a separate
Grounded Query derivative. Some Apple iWork/WPS formats are retained as
download-only or safe-text fallback where full semantic parsing is not
available; inspect warnings and the supported-format endpoint rather than
assuming every accepted format produces searchable text.

## OCR behavior

RapidOCR with ONNX Runtime's CPU execution provider and PP-OCRv5 mobile assets
handles image files and rendered scanned PDF pages. Born-digital PDF text is
kept on the native extraction path where adequate. Sparse image-heavy Office
documents can be rendered through LibreOffice before OCR. OCR assets are local
worker assets; startup does not fetch models. OCR result text, confidence,
warnings, and errors use `OcrResult`; errors include `OCR_UNAVAILABLE`,
`OCR_TIMEOUT`, and `OCR_FAILED`.

Built-in model layout and download/checksum command are documented in
[`../providers/01-local-onnx-models.md`](../providers/01-local-onnx-models.md)
and [OCR deployment notes](../library/06-ingestion-ocr.md).

## Sanitization and chunk quality

Extracted content is untrusted. `ParserService` sanitizes and normalizes text
before it is chunked or included in prompts. Chunk metadata records source
offset/page/section information where available. Extraction quality records
method, coverage, OCR/vision use, warnings, detected language, page coverage,
and derived confidence bands. These fields are observed ingestion results;
they must not be filled from provider configuration or guessed from the file
extension.

## Diagnostics

`GET /api/v1/documents/{document_id}/quality` reports persisted extraction
quality evidence. `GET /api/v1/documents/{document_id}/status` includes document
status, active stage, job error/checkpoint, extraction/OCR metadata, chunk and
embedding counts, and recovery data. Missing values should be shown as
“Not recorded” or “Not measured”; an empty value is not proof that OCR was not
attempted.

## Failure and partial results

Extractor fallback may retain a source that is downloadable but not fully
searchable. A low coverage score or warning should remain visible after
indexing. A parser/OCR failure should enter the persisted failure/retry path;
it must not silently produce a clean `indexed` state with zero evidence.
Quality indicators are diagnostic signals and do not guarantee semantic
accuracy.

## Source references

- `backend/app/ingestion/services/extractors/router.py`
- `backend/app/ingestion/services/extractors/registry.py`
- `backend/app/ingestion/services/extractors/pdf_extractor.py`
- `backend/app/ingestion/services/extractors/image_ocr_extractor.py`
- `backend/app/ingestion/services/vision/ocr_service.py`
- `backend/app/ingestion/services/parsing/parser_service.py`
- `backend/app/ingestion/services/parsing/extraction_quality.py`
- [OCR guide](../library/06-ingestion-ocr.md)
