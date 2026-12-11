# Query retrieval and evidence assembly

`RetrievalService` retrieves only chunks belonging to documents accessible to
the authenticated user. It adapts retrieval depth to question type, search
mode, and accessible corpus width. This is a fixed pipeline, not an LLM-selected
tool registry.

## Retrieval map

```mermaid
flowchart TD
  Q[Normalized question] --> A[Resolve accessible document IDs]
  A --> S{Explicit scope?}
  S -->|Yes| I[Intersect requested IDs with accessible IDs]
  S -->|No| All[Use accessible document set]
  I --> D[Adaptive depth plan]
  All --> D
  D --> H{Structural section match?}
  H -->|Yes| Direct[Return bounded section hits]
  H -->|No| Mode{Search mode}
  Mode -->|Semantic or hybrid| E[Embed query]
  Mode -->|Keyword or hybrid| K[PostgreSQL FTS]
  E --> V[Vector top-k and quality boost]
  K --> B[Keyword ranked chunks]
  V --> F[Hybrid reciprocal-rank fusion]
  B --> F
  V -->|semantic only| R[Optional rerank]
  F --> R
  R --> N[Cluster hits and expand neighbor chunks]
  Direct --> C[Trace and citations]
  N --> C
```

## Scope enforcement

`DocumentsRepository.get_accessible_document_ids_global` produces the
principal's accessible document set under the active database tenant context.
This includes the applicable ownership, collection, and direct-share rules;
quarantined or deleted files are excluded according to repository policy. When
the request supplies `document_ids`, retrieval intersects them with that set.
An empty intersection returns no evidence. Retrieval does not trust a
client-provided list as proof of access.

An explicitly attached document is validated earlier by QueryService: it must
be accessible, indexed, and not quarantined. Attachments are additive to an
explicit collection/document scope only after authorization; they do not grant
membership or change source permissions.

## Search modes and rank processing

| Mode | Query embedding | PostgreSQL keyword | Fusion | Reranking |
| --- | --- | --- | --- | --- |
| `semantic` | Yes | No | No | Optional |
| `keyword` | No | Yes | No | Current code path applies its configured depth plan; inspect `retrieve` before changing semantics |
| `hybrid` | Yes | Yes | Reciprocal-rank fusion | Optional |

Semantic search embeds the normalized question with `input_type="query"` and
queries stored chunk vectors. Keyword search uses the chunk full-text vector;
the language-neutral `simple` vector and the legacy English vector are both
queried during rollout. The `simple` configuration preserves tokens across
languages but does not stem inflected terms; the English vector preserves
existing English morphology. Hybrid combines ranked lists using
reciprocal-rank fusion (`RRF_K=60`) before optional reranking. Quality metadata
can boost vector candidate order. The exact SQL filters include document IDs,
time range, source types, and extraction-coverage bounds.

Migration `20261206_0001` adds the second vector and maintains it with the
existing chunk trigger. Its GIN index is built concurrently. Existing rows are
filled later by `scripts/backfill_query_search_vectors.py` in bounded,
committed batches; the old English vector remains the compatibility path until
the backfill is complete. Follow [the rollout guide](11-multilingual-search-rollout.md)
before applying this change to a target database.

Retrieval depth is selected from query classification, requested `top_k`,
accessible document count, and search mode, then clamped to configured limits.
Structural section references may take a direct-match path and bypass ordinary
vector/keyword reranking. Neighbor expansion groups nearby hits from a single
document to return enough context without changing the source chunk ID used for
the citation.

## Reranking and fallback

When enabled and a reranker candidate is configured, `RerankerService` scores
candidate chunk text against the query and returns top results. If no provider
is available or reranking raises an error, the service preserves first-stage
retrieval order and records a trace reason; retrieval remains bounded. A
reranker failure is not evidence that the retrieval is complete or that the
answer is correct.

## Evidence and citation contract

Retrieved chunks carry document/chunk IDs, filename, content, score, source
type, section and page metadata. Query clusters and merges neighbor text for
answer context while retaining the best-hit chunk identity. Citation builders
produce source snippet, score, page/section, and table row fields where
available. Opening a citation goes through Documents Hub APIs which re-check
current access. A cached answer's citations must not be used to bypass a new
permission scope.

## Trace fields

`TraceCollector` records trace ID, search strategy, searched/evaluated/selected/
rejected chunk counts, rejection reasons, per-stage timing, and metadata such as
retrieval-depth profile and reranking outcome. Trace payloads are diagnostic;
they do not expose hidden chain-of-thought. Avoid putting prompts, full document
text, credentials, or high-cardinality personal identifiers into metrics.

## Verification

- `backend/tests/security/test_retrieval_tenant_isolation.py` checks cross-user
  and cross-tenant leakage boundaries.
- `backend/tests/integration/test_multilingual_search.py` verifies German
  keyword retrieval, English compatibility fallback, and resumable backfill
  against a disposable PostgreSQL schema.
- `backend/tests/unit/test_retrieval_reranking.py` exercises ranking and
  fallback behavior.
- Run DB-backed tests with `./backend/scripts/test-isolated.sh` only.
