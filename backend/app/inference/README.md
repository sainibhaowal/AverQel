# inference - Standalone local ONNX embedding and rerank service

## Purpose
Separate FastAPI microservice that loads AverQel's built-in CPU-only ONNX embedding and reranker
models and exposes HTTP endpoints for batch embeddings and passage reranking. Deployed as its own
`inference` container rather than mounted inside `app/main.py`.

## Layout
```
inference/
├── __init__.py            Package docstring marking standalone service boundary
├── main.py                Standalone FastAPI app (lifespan warmup, concurrency semaphores, routes)
├── runtime.py             LocalInferenceRuntime (thread-safe ONNX Runtime + tokenizer loader/runner)
└── schemas/
    ├── __init__.py        Re-exports all request/response schemas
    └── inference.py       EmbedRequest, EmbedResponse, RerankRequestPayload, RerankItem, RerankResponsePayload
```

## Public API / entry points
NOT registered in `app/main.py`. Started separately via `backend/scripts/start_inference.sh`
(`uvicorn app.inference.main:app --host 0.0.0.0 --port 1011`) and deployed as the `inference`
service in `.github/workflows/deploy-vps.yml`.

Routes on `app` (`title="AverQel Local Inference"`, `version="0.1.0"`):
- `GET /health/live` -> `{"status": "ok"}`
- `POST /embed` -> `EmbedResponse` (batched embeddings gated by `embedding_semaphore`)
- `POST /rerank` -> `RerankResponsePayload` (query/document scoring gated by `rerank_semaphore`, sliced to `top_n`)

Key class: `LocalInferenceRuntime` in `runtime.py`.

## Data models
None (stateless inference service; caches loaded ONNX sessions and tokenizers in process memory).

## Background jobs / workers
None.

## Dependencies
- Imports: `app.core.config` (`Settings`, `get_settings`),
  `app.providers.services.adapters.builtin_local_models` (`get_builtin_embedding_path`, `get_builtin_reranker_path`).
- Imported by: `backend/scripts/start_inference.sh`, `backend/scripts/smoke_local_onnx.py`,
  `benchmarks/scripts/run_query_retrieval_benchmark.py`, and inference tests.
- External: `fastapi`, `numpy`, `onnxruntime`, `tokenizers` (loaded dynamically in `_runtime_modules()`).
- Settings: `local_inference_embedding_concurrency`, `local_inference_rerank_concurrency`,
  `local_model_warmup_enabled`.

## Security & tenancy notes
- Internal service without per-request auth or tenant filtering; intended to run on the private
  service network behind the main API/workers.
- Concurrency is bounded with `asyncio.Semaphore` for embeddings and reranking.

## Tests
- `backend/tests/unit/test_inference_runtime.py`
- `backend/tests/integration/test_inference_service.py`
- `backend/tests/integration/test_cpu_model_query_e2e.py`

## Related docs
- [docs/providers/01-local-onnx-models.md](../../docs/providers/01-local-onnx-models.md)
- [docs/query/07-providers-and-failure-behavior.md](../../docs/query/07-providers-and-failure-behavior.md)
- [docs/release/04-vps-deployment.md](../../docs/release/04-vps-deployment.md)
