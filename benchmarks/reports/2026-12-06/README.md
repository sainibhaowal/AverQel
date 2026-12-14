# Query benchmark evidence — 2026-12-06

This folder keeps reproducible aggregate output from the first public-corpus
benchmark runs. Raw datasets and query text remain outside the repository in
temporary directories. JSON files contain aggregate metrics and per-query
scores keyed by public benchmark IDs; they do not contain question or passage
text.

## Results

| Run | Scope | Retrieval result | Use |
|---|---|---|---|
| [SciFact BM25](scifact-bm25.md) | Complete English corpus: 5,183 passages, 20 held-out queries, 22 positive judgments | Recall@10 0.8750, MRR 0.6514, nDCG@10 0.7035; mean query latency 46.37 ms | Public English retrieval baseline |
| [MIRACL Yoruba BM25](miracl-yoruba-bm25.md) | Complete Yoruba corpus: 49,043 passages, 100 held-out queries, 119 positive judgments | Recall@10 0.6017, MRR 0.4145, nDCG@10 0.4426; mean query latency 101.44 ms | Public multilingual retrieval baseline; report separately from English |
| [SciFact Granite prefix diagnostic](scifact-granite-prefix-diagnostic.md) | First 1,000 passages, 10 queries, 10 judgments; incomplete corpus | Granite dense Recall@10 0.9000, MRR 0.8583, nDCG@10 0.8631; hybrid Recall@10 1.0000, MRR 0.8458, nDCG@10 0.8815 | Diagnostic only; not a full-corpus or publication-grade model comparison |

The Granite diagnostic used `ibm-granite/granite-embedding-97m-multilingual-r2`
through ONNX Runtime `CPUExecutionProvider`, a two-thread cap, and batch size
64. Its model SHA-256 is recorded in the JSON report. It does not evaluate
Qwen embeddings or the Qwen reranker. The real-model isolated test below
exercises Qwen embeddings and reranking but does not produce a corpus-level
quality score for them. A separate 64-passage Qwen embedding/reranker CPU sweep
was stopped after sustained two-core inference and produced no report; do not
interpret it as a pass or as a scored result. The full-corpus BM25 reports are
reference runs, not PostgreSQL `ts_rank_cd` or pgvector measurements.

## Data provenance

- SciFact corpus revision: `BeIR/scifact`
  `b3b5335604bf5ee3c4447671af975ea25143d4f5`.
- SciFact qrels revision: `BeIR/scifact-qrels`
  `2938d17dc3b09882fdb8c12bbbe2e2dc0e75a029`.
- MIRACL Unified Yoruba revision:
  `hotchpotch/miracl-hf-unified`
  `21ad00eb467639e927b5badb7c49f4947c6c24ca`.
- The SciFact dataset card identifies CC BY-SA 4.0. MIRACL Unified identifies
  Apache-2.0 for the dataset and attributes passages to Wikipedia contributors.
  Preserve each source's attribution and license terms when redistributing
  source data.

The questions are real held-out public benchmark queries, not anonymized
AverQel customer questions. Their expected retrieval targets are the source
benchmark's relevance judgments (qrels), not answer-key prose. The existing
answer evaluator's checked-in cases are synthetic fixtures. Do not describe
these retrieval runs as measured answer correctness, citation support, OCR
quality, authorization safety, or Query API end-to-end quality.

## Isolated application-path verification

`AKS_RUN_CPU_MODEL_E2E=1 ./backend/scripts/test-isolated.sh -s
tests/integration/test_cpu_model_query_e2e.py` passed on this date: 1 test
passed in 42.84 seconds, with two upstream WebSockets deprecation warnings. It
ran RapidOCR PP-OCRv5, Granite and Qwen ONNX embedding calls, Qwen reranking,
and Query retrieval/citation construction against disposable PostgreSQL and a
local inference server. The test directly seeds its document chunk after OCR;
it does not exercise a user upload through Documents Hub storage and the
background ingestion worker. See
[`benchmarks/README.md`](../../README.md) for the exact boundary.

## Reproduction

Install the optional evaluation dependencies as documented in
[`benchmarks/README.md`](../../README.md), stream the pinned
corpus packs with `prepare_hf_query_benchmark.py` and
`prepare_hf_miracl_benchmark.py`, then run:

```bash
python benchmarks/scripts/run_query_retrieval_benchmark.py \
  --pack-dir /tmp/averqel-scifact-pack \
  --output-dir /tmp/averqel-scifact-report \
  --bm25-only --cpu-threads 2

python benchmarks/scripts/run_query_retrieval_benchmark.py \
  --pack-dir /tmp/averqel-miracl-yo-pack \
  --output-dir /tmp/averqel-miracl-report \
  --bm25-only --cpu-threads 2
```

For repeatable model comparisons, include model files and hashes, ONNX Runtime
version, CPU model/thread cap, batch size, warm-up policy, corpus completeness,
and the complete held-out qrel set. These are aggregate offline reports; no
external benchmark site or publication target was written.
