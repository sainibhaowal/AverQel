# AverQel Query Retrieval Benchmark

- Run: `2026-12-06T14:25:11.068869+00:00`
- Dataset: `beir-scifact-hf` at pinned revisions
- Source commit(s): `BeIR/scifact=b3b5335604bf5ee3c4447671af975ea25143d4f5, BeIR/scifact-qrels=2938d17dc3b09882fdb8c12bbbe2e2dc0e75a029`
- Dataset license/attribution: CC-BY-SA-4.0; SciFact / BEIR; Hugging Face dataset cards and original authors
- Corpus: 5183 passages; 20 queries
- Positive relevance judgments: 22
- Corpus complete: `True`
- Report track: `public-retrieval-only`
- Language stratum(s): `en`
- CPU: `AMD Ryzen 9 7945HX with Radeon Graphics`; 32 visible cores; limit `2` threads
- ONNX provider: `not used in BM25-only run`

## Chunking and embedding throughput

| Stage | Items | Seconds | Items/second |
|---|---:|---:|---:|
| Chunking | 12359 chunks | 0.172 | 71997.95 |
Chunk text/source character expansion ratio: `1.099` (includes configured overlap).

## Retrieval quality

| Search path | Queries | Recall@10 | MRR | nDCG@10 | Mean latency (ms) |
|---|---:|---:|---:|---:|---:|
| bm25_reference / bm25_reference | 20 | 0.8750 | 0.6514 | 0.7035 | 46.37 |

## Interpretation and limits

- BM25 is a transparent in-process reference implementation and is not PostgreSQL ts_rank_cd.
- Document-level answer quality, production API overhead, citation support, and tenant authorization are separate tracks.
- SciFact is English-only and measures scientific-claim retrieval, not workplace-document QA.
- When corpus_documents is capped, report metrics only as candidate-subset diagnostics.
- Dataset relevance labels do not measure generated answer quality or citation support.
- Unjudged corpus passages are treated as non-relevant by standard ranking metrics; this can undercount relevance.
- Answer correctness, OCR accuracy, citation support, access control, and production API latency require their separate labeled tracks.
