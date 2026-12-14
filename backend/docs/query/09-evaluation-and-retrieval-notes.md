# Query retrieval and evaluation

## Current answer path

Query applies the authenticated user and tenant document scope, retrieves
semantic and/or PostgreSQL full-text results, optionally reranks and expands
nearby chunks, prepares citations, then asks the selected provider for one
grounded answer. Explicitly attached CSV/TSV questions have a separate
allowlisted full-table calculation path. This file describes existing behavior;
it does not claim that Query currently runs a general agent loop.

```mermaid
flowchart LR
  Auth[Authenticated query] --> Scope[Resolve tenant and accessible documents]
  Scope --> Route{Request type}
  Route -->|Document question| Search[Semantic and/or keyword retrieval]
  Route -->|Attached table| Exact[Bounded full-table operation]
  Search --> Rank[Fuse, optionally rerank and expand]
  Rank --> Evidence[Evidence and citations]
  Exact --> Evidence
  Evidence --> Answer[One grounded answer pass]
  Answer --> Store[Persist turn and return JSON or SSE]
```

Keyword retrieval now has an additive language-neutral PostgreSQL `simple`
tsvector alongside the legacy English vector. Migration
`20261206_0001_multilingual_query_fts` updates the chunk trigger and builds a
concurrent GIN index. A separate bounded-batch command fills existing rows;
Query searches both vectors while that runs. See the
[multilingual search rollout guide](11-multilingual-search-rollout.md) for
preflight, command, completion checks, and recovery. The isolated test runner
applies the schema migration to disposable PostgreSQL; it does not migrate a
development, staging, or production database by itself.

## Synthetic evaluation set

`benchmarks/fixtures/query/synthetic_cases.jsonl` has one example each
for a direct fact, two-source synthesis, conflicting document versions, exact
table calculation, German scanned text, and denied document scope. The corpus
is synthetic; it is not evidence about accuracy on customer documents.

## CPU model and retrieval verification

The opt-in integration test
`backend/tests/integration/test_cpu_model_query_e2e.py` uses a generated German
scan and the installed local ONNX assets. It runs RapidOCR, embeds and indexes
the extracted chunk with Granite 97M and Qwen3 0.6B in turn, then exercises
hybrid Query retrieval, Qwen3 reranking, and citation construction against the
isolated test database. Run it from the repository root with:

```bash
AKS_RUN_CPU_MODEL_E2E=1 ./backend/scripts/test-isolated.sh -q \
  tests/integration/test_cpu_model_query_e2e.py
```

This verifies the OCR-to-retrieval path and provider wiring with real local
weights. It does not submit an authenticated HTTP query, call an answer
generation model, or measure answer quality on real tenant documents. The
normal API and answer-generation code are unchanged.

Run the unit-level evaluator with a JSONL file of reviewed results:

```bash
python benchmarks/scripts/evaluate_query_answers.py /path/to/reviewed-results.jsonl \
  --input-cost-per-million 0.075 --output-cost-per-million 0.30
```

Each result line contains `case_id`, `answer`, `citations`, and `latency_ms`.
It may include `prompt_tokens`, `completion_tokens`, `reviewer_citation_support`
(`true`, `false`, or `null`), and `reviewer_access_result`. Pass provider token
prices with `--input-cost-per-million` and `--output-cost-per-million`. Local
CPU model cost is not metered by this evaluator; report its latency and system
resource use separately.

The evaluator reports literal expected-fact match as a proxy and overlap with
gold source IDs as citation source coverage. These are not semantic answer or
citation-support judgments. Reviewers must label citation support and access
outcomes. For a useful baseline, run the same real, permission-approved
questions against the current and candidate paths, store each run's answers,
citations, timings, token use, and reviewer labels, and compare the resulting
reports. Include OCR and table questions only where the expected source content
and exact result are known.

To make a real evaluation set, use questions already approved for evaluation
and redact names, account numbers, addresses, and other identifying details.
Keep the expected facts and source IDs accurate after redaction; use stable
pseudonymous source IDs such as `doc-001`, not filenames or customer IDs. Each
case should include `id`, `category`, `language`, `question`,
`expected_answer_facts`, `gold_sources`, `evidence`, and `expected_access`.
Store this set separately from `synthetic_cases.jsonl`; do not infer real
questions or expected answers from the synthetic examples. The current
evaluator scores saved, reviewed result JSONL; it does not itself call Query.
