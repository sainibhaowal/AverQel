# Query testing and evaluation

Use the test layer that matches the behavior. Database-backed Query tests must
run only through the isolated test runner; never aim them at the active app
database.

## Test map

```mermaid
flowchart TD
  Change[Query change] --> Unit[Unit: schemas, classifier, cache, parser, plans]
  Change --> DB[Isolated DB: retrieval, migrations, scope and provider selection]
  Change --> Sec[Security: tenant and user isolation]
  Change --> UI[Frontend: reducer, SSE parser, composer and stream hook]
  Change --> Eval[Reviewed evaluation cases]
  Unit --> Gate[Review pass/fail and expected coverage]
  DB --> Gate
  Sec --> Gate
  UI --> Gate
  Eval --> Gate
```

## Focused backend suites

| Area | Representative tests |
| --- | --- |
| Request scope and attachment behavior | `backend/tests/unit/test_query_attachment_scope.py`, `backend/tests/integration/test_query_dataset_index_access.py` |
| Retrieval and reranking | `backend/tests/unit/test_retrieval_reranking.py`, `backend/tests/integration/test_query_provider_selection.py`, `test_query_provider_cutover.py` |
| Tenant/user isolation | `backend/tests/security/test_retrieval_tenant_isolation.py` |
| Keyword language configuration, concurrent index migration and batched backfill | `backend/tests/unit/test_query_multilingual_search.py`, `backend/tests/integration/test_multilingual_search.py` |
| Authenticated Query API, answer persistence, cache and SSE contract | `backend/tests/integration/test_queries_endpoint.py` |
| Table operation planning | `backend/tests/unit/test_query_dataset_indexing.py`, `backend/tests/integration/test_structured_query_pipeline.py` |
| Citation response | `backend/tests/e2e/test_week3_query_citations_e2e.py` |
| CPU OCR/model retrieval path | `backend/tests/integration/test_cpu_model_query_e2e.py` (opt-in; uses downloaded local weights) |

Use the documented runner from the repository root:

```bash
./backend/scripts/test-isolated.sh -q tests/integration/test_multilingual_search.py
./backend/scripts/test-isolated.sh -q tests/security/test_retrieval_tenant_isolation.py
AKS_RUN_CPU_MODEL_E2E=1 ./backend/scripts/test-isolated.sh -q \
  tests/integration/test_cpu_model_query_e2e.py
```

Database-free unit tests can run from `backend/` with `pytest -m unit_no_db`.
Review `backend/docs/platform/03-testing.md` and
`backend/docs/security/isolated-test-runs.md` before adding database or browser
E2E coverage.

## Browser stream tests

Relevant Query UI tests are under `frontend/tests/unit/features/query/`,
including `query-stream-protocol.test.ts`, `query-thread-reducer.test.ts`,
`query-page-streaming.test.tsx`, `query-stream-hook.test.tsx`, and stream phase
UX coverage. Use the repository's isolated frontend/browser instructions for
browser tests; do not point them at a running user's workspace.

## Evaluation set

`benchmarks/fixtures/query/synthetic_cases.jsonl` is deliberately synthetic.
It covers fact retrieval, multi-source synthesis, conflicting
versions, exact tables, German OCR text, and denied access. It does not
establish accuracy on real user documents. The evaluator
`benchmarks/scripts/evaluate_query_answers.py` scores saved result JSONL against
reviewed cases; it does not call Query. Literal fact match and citation-source
overlap are proxies, while citation support and access outcomes need human
review. See the repository-level [`benchmarks/` guide](../../../benchmarks/README.md).

For a real baseline, use permission-approved anonymized cases with expected
facts and pseudonymous source IDs. Run the same cases against the current path,
save answer, citations, latency, token usage, and reviewer labels, then compare
reports. Keep the real set separate from synthetic fixtures and never commit
customer identifiers or source text into a repository without explicit review.

## Rollout and migration checks

Multilingual keyword search depends on the additive FTS migration
`20261206_0001_multilingual_query_fts`. The API keeps its legacy English search
path while the new vector is backfilled. Run the backfill check/apply command
from [the rollout guide](11-multilingual-search-rollout.md) and require zero
missing rows before calling the migration complete. An isolated test run proves
the migration can apply in its test schema, not that a development, staging, or
production database has been migrated.

## Evidence limits

Report command, test count, skipped tests, environment, and failure details.
A synthetic test, a local model smoke test, or a passing isolated migration
does not prove production correctness, answer quality on tenant content, or
live deployment health.
