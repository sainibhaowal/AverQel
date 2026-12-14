# 06. AverQel OCR

AverQel uses RapidOCR with ONNX Runtime's CPU execution provider and PP-OCRv5
mobile models for image OCR and scanned PDF pages.

## Scope

```text
image or scanned PDF page -> RapidOCR / ONNX Runtime CPU / PP-OCRv5 -> extracted text
```

Native PDF text extraction, Office parsers, malware scanning, storage, tenant
isolation, ingestion jobs, chunking, embeddings, and RAG indexing are unchanged.
Normal text PDFs are not sent through OCR because direct extraction preserves
text and symbols more accurately. OCR is used when a PDF page has insufficient
native text and is rendered as an image.

## Runtime requirements

The worker installs `rapidocr` and the CPU `onnxruntime` package. It does not
install PaddlePaddle, PyTorch, CUDA, or a GPU execution provider for OCR. The
PP-OCRv5 mobile detector and language-specific recognizer are configured for
ONNX Runtime. OCR model initialization is lazy and reused within a worker.
The assets are stored under `backend/models/ocr/rapidocr-ppocrv5` and mounted at
`/app/models/ocr/rapidocr-ppocrv5`; `AKS_OCR_MODEL_ROOT` points there. Download
and checksum model files with `python backend/scripts/download_local_onnx_models.py`.
The worker loads these local files and does not fetch models during startup.

The existing `OcrResult` text, confidence, warning, and error contracts remain
unchanged. Model initialization is excluded from the per-image OCR timeout.
OCR errors continue to use `OCR_UNAVAILABLE`, `OCR_TIMEOUT`, and `OCR_FAILED`.

## Validation before deployment

Check clean and noisy scans, scanned and born-digital PDFs, supported languages,
large and dimension-limited images, and failed, timed-out, and empty results.
The OCR adapter returns the same result contract, so downstream extraction,
chunking, embeddings, and RAG behavior do not change.
