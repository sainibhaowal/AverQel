# AverQel Query Retrieval Benchmark

- Run: `2026-12-06T14:25:18.242798+00:00`
- Dataset: `miracl-yo-dev-hf` at pinned revisions
- Source commit(s): `21ad00eb467639e927b5badb7c49f4947c6c24ca`
- Dataset license/attribution: Dataset card: Apache-2.0; Wikipedia passage source attribution required.; MIRACL authors; MIRACL Unified maintainer; Wikipedia contributors.
- Corpus: 49043 passages; 100 queries
- Positive relevance judgments: 119
- Corpus complete: `True`
- Report track: `public-retrieval-only`
- Language stratum(s): `yo`
- CPU: `AMD Ryzen 9 7945HX with Radeon Graphics`; 32 visible cores; limit `2` threads
- ONNX provider: `not used in BM25-only run`

## Chunking and embedding throughput

| Stage | Items | Seconds | Items/second |
|---|---:|---:|---:|
| Chunking | 50376 chunks | 0.407 | 123809.30 |
Chunk text/source character expansion ratio: `1.019` (includes configured overlap).

## Retrieval quality

| Search path | Queries | Recall@10 | MRR | nDCG@10 | Mean latency (ms) |
|---|---:|---:|---:|---:|---:|
| bm25_reference / bm25_reference | 100 | 0.6017 | 0.4145 | 0.4426 | 101.44 |

## Interpretation and limits

- BM25 is a transparent in-process reference implementation and is not PostgreSQL ts_rank_cd.
- Document-level answer quality, production API overhead, citation support, and tenant authorization are separate tracks.
- MIRACL yo dev only; do not aggregate it with another language or dataset without reporting separate strata.
- MIRACL relevance judgments measure passage retrieval, not generated answer quality or citation support.
- The dataset card attributes passage text to Wikipedia; preserve the cited attribution and license notices when redistributing text.
- Answer correctness, OCR accuracy, citation support, access control, and production API latency require their separate labeled tracks.
