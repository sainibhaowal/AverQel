# Built-in ONNX embedding and reranking models

AverQel's built-in server retrieval models run in the `inference` container
through ONNX Runtime's CPU execution provider. External embedding and reranking
providers keep their existing routes and credential handling.
The legacy `sentence-transformers` provider/settings key remains as a stored
API identifier for existing configurations; it no longer imports or installs
the Sentence Transformers library.

## Available built-in models

| Task | Model | Vector/output behavior | Local files |
| --- | --- | --- | --- |
| Embedding (default) | Granite Embedding 97M Multilingual R2 | CLS pooled, L2 normalized, 384 dimensions | `embeddings/granite-embedding-97m-multilingual-r2/` |
| Embedding | Qwen3 Embedding 0.6B | Last-token pooled, truncated to 384 dimensions and normalized | `embeddings/Qwen3-Embedding-0.6B/` |
| Reranking (default) | Qwen3 Reranker 0.6B | ONNX relevance scores | `rerankers/Qwen3-Reranker-0.6B/` |

The 384-dimensional Qwen embedding uses the model's supported Matryoshka
truncation so it matches AverQel's existing pgvector schema. Query embeddings
include Qwen's retrieval instruction; document passages use the passage form.
Switching models does not change the database vector width. Existing chunks
must be re-embedded after a model change to align old and new vectors.

## Prepare model files

Model binaries are not committed to the repository. Run
`python backend/scripts/download_local_onnx_models.py` from the repository root
to populate the pinned files and verify their SHA256 checksums. The script
downloads assets beneath `backend/models`, including OCR assets. Docker mounts
this directory read-only at `/app/models` in the inference and worker
containers. Models load locally without runtime downloads.

Use the FP32 ONNX graph for Granite on CPU and keep `model_fp16.onnx` as the
requested additional artifact. ONNX Runtime's CPU execution provider does not
support FP16 operators. The FP32 graph has the same 97M model weights and
384-dimensional output. Qwen uses the published quantized ONNX artifacts, which
require ONNX Runtime 1.23 or newer.

Official model files:

- Granite CPU model: `onnx-community/granite-embedding-97m-multilingual-r2-ONNX/onnx/model.onnx`
- Granite FP16 artifact: `onnx-community/granite-embedding-97m-multilingual-r2-ONNX/onnx/model_fp16.onnx`
- Granite tokenizer: `onnx-community/granite-embedding-97m-multilingual-r2-ONNX/tokenizer.json`
- Qwen embedding: `Qdrant/Qwen3-Embedding-0.6B-onnx/onnx/model_quantized.onnx`
- Qwen embedding tokenizer: `Qdrant/Qwen3-Embedding-0.6B-onnx/tokenizer.json`
- Qwen reranker: `onnx-community/Qwen3-Reranker-0.6B-ONNX/onnx/model_q4.onnx`
- Qwen reranker tokenizer: `onnx-community/Qwen3-Reranker-0.6B-ONNX/tokenizer.json`

The source repositories and licensing are maintained by IBM Granite, Qdrant,
Qwen, and the ONNX Community. Check their model cards for current license,
artifact, and version details before redistributing models.

The Qwen reranker follows the model's structured instruction prompt, starts
each candidate with an empty KV cache, and scores the final `yes` and `no` token
logits. The inference service opens sessions with `CPUExecutionProvider` only
and rejects a session exposing another provider. Its model warmup is controlled by
`AKS_LOCAL_MODEL_WARMUP_ENABLED`. Missing model or tokenizer files fail with an
inference error; AverQel does not silently substitute a different model.

## Verify the local model assets

`backend/tests/unit/test_inference_runtime.py` checks the reranker's causal-LM
input contract, including its initial KV cache. `backend/tests/unit/test_ocr_service.py`
checks that RapidOCR receives the ONNX Runtime and PP-OCRv5 model settings.
These unit checks do not load model weights. A CPU smoke run should execute one
embedding with each configured model, one rerank, and OCR over a known scanned
sample before a deployment is considered verified. The actual Query ingestion
and retrieval path also requires isolated database integration coverage.
