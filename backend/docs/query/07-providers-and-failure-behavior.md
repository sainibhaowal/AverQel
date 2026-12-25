# Query providers and failure behavior

Query resolves separate provider candidates for embeddings, reranking, and
answer generation. The chosen provider can differ by capability assignment and
user/workspace scope. A chat provider is not used to embed query or document
text.

## Provider map

```mermaid
flowchart LR
  Scope[Authenticated tenant, user, workspace] --> Select[ProviderSelectionService]
  Select --> EmbedC[Embedding candidate]
  Select --> RankC[Reranking candidate]
  Select --> ChatC[Chat candidate list]
  EmbedC --> EmbedCall[EmbeddingService]
  RankC --> RankCall[RerankerService]
  ChatC --> Answer[AnswerService]
  EmbedCall --> CPU[Local ONNX Runtime CPU or configured provider]
  RankCall --> CPU
  Answer --> ChatProvider[Configured chat provider]
  EmbedCall --> Fallback[Configured deterministic fallback/error policy]
  RankCall --> KeepOrder[Preserve first-stage retrieval order on failure]
  Answer --> AnswerFallback[AnswerService fallback/error policy]
```

## Embeddings

Indexing uses passage embeddings and Query uses query embeddings. The selected
embedding model and dimension must match the vectors stored for the searched
chunks. Built-in local model implementation and asset layout are in
[`../providers/01-local-onnx-models.md`](../providers/01-local-onnx-models.md).
Changing a document embedding model is an indexing concern: existing vectors
must be re-created consistently before retrieval should rely on the new model.

## Reranking

Reranking is optional and applied after first-stage retrieval. Provider
selection receives the authenticated tenant/user scope. On failure, current
code logs a bounded failure and retains the candidate order from first-stage
retrieval. Trace metadata records whether reranking was applied and the selected
provider/model where available.

## Answer generation

`AnswerService` receives evidence and citation objects from QueryService and
uses the selected chat provider. It supports streamed and buffered synthesis,
structured result events, optional thinking events when enabled/supported, and
fallback behavior for unavailable/circuit-open provider states. The text
answer should not be treated as proof; citations and source permissions remain
separate. Provider credentials stay in the provider subsystem and must never
be placed in API payloads, trace metadata, or logs.

## Failure matrix

| Stage | Current behavior to expect |
| --- | --- |
| No authorized documents | Retrieval returns no source evidence; AnswerService uses the configured no-result/fallback behavior |
| Embedding provider unavailable | EmbeddingService applies its configured fallback or raises a structured API error; verify the active setting before interpreting results |
| No reranker selected | First-stage order is returned without reranking and trace records why |
| Reranker request fails | First-stage retrieval order is retained; the query can continue |
| Chat provider unavailable or circuit open | AnswerService may return its configured fallback response or an error event, depending on failure path |
| Stream disconnect | API stops yielding after detecting disconnect; this is not a replayable Query SSE session |
| Persistence failure after generation | Error is logged; client should reload conversation history to establish persisted state |

## Operational diagnostics

Use the trace ID from the Query response/stream metadata to correlate the query
run. Inspect retrieval timing, searched/evaluated/selected counts, fallback
metadata, provider health, and worker/API logs. Never log query text, document
body, secrets, or chain-of-thought to improve provider diagnostics. Keep CPU
inference health and chat provider health as separate operational signals.

## Source references

- `backend/app/providers/services/management/selection_service.py`
- `backend/app/providers/services/core/registry.py`
- `backend/app/ingestion/services/pipeline/embedding_service.py`
- `backend/app/query/services/retrieval/reranker_service.py`
- `backend/app/query/services/generation/answer_service.py`
- `backend/app/inference/runtime.py`
- [Local ONNX model guide](../providers/01-local-onnx-models.md)
