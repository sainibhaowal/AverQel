# AverQel Query Retrieval Benchmark

- Run: `2026-12-06T14:11:43.678066+00:00`
- Dataset: `beir-scifact-hf` at pinned revisions
- Source commit(s): `BeIR/scifact=b3b5335604bf5ee3c4447671af975ea25143d4f5, BeIR/scifact-qrels=2938d17dc3b09882fdb8c12bbbe2e2dc0e75a029`
- Dataset license/attribution: CC-BY-SA-4.0; SciFact / BEIR; Hugging Face dataset cards and original authors
- Corpus: 1000 passages; 10 queries
- Corpus complete: `False`
- Language stratum(s): `en`
- CPU: `x86_64`; 32 visible cores; limit `2` threads
- ONNX provider: `CPUExecutionProvider`

## Chunking and embedding throughput

| Stage | Items | Seconds | Items/second |
|---|---:|---:|---:|
| Chunking | 2370 chunks | 0.033 | 71938.26 |
Chunk text/source character expansion ratio: `1.098` (includes configured overlap).
| Embedding: ibm-granite/granite-embedding-97m-multilingual-r2 | 2370 chunks | 332.613 | 7.13 |

## Retrieval quality

| Search path | Queries | Recall@10 | MRR | nDCG@10 | Mean latency (ms) |
|---|---:|---:|---:|---:|---:|
| bm25_reference / bm25_reference | 10 | 0.9000 | 0.7702 | 0.7964 | 6.61 |
| ibm-granite/granite-embedding-97m-multilingual-r2 / dense_exact | 10 | 0.9000 | 0.8583 | 0.8631 | 19.81 |
| ibm-granite/granite-embedding-97m-multilingual-r2 / hybrid_rrf | 10 | 1.0000 | 0.8458 | 0.8815 | 26.41 |

## Model fingerprints

| Model | ONNX SHA-256 | Dimensions | Index batch |
|---|---|---:|---:|
| ibm-granite/granite-embedding-97m-multilingual-r2 | `68e592b160673d30250824c1116bc6ab33f70efb22b97c9e1d7ce1e69c1c9d70` | 384 | 64 |

## Interpretation and limits

- Dense scoring is exact in-memory cosine, not pgvector ANN or database latency.
- BM25 is a transparent in-process reference implementation and is not PostgreSQL ts_rank_cd.
- Document-level answer quality, production API overhead, citation support, and tenant authorization are separate tracks.
- SciFact is English-only and measures scientific-claim retrieval, not workplace-document QA.
- When corpus_documents is capped, report metrics only as candidate-subset diagnostics.
- Dataset relevance labels do not measure generated answer quality or citation support.
- Unjudged corpus passages are treated as non-relevant by standard ranking metrics; this can undercount relevance.
- Answer correctness, OCR accuracy, citation support, access control, and production API latency require their separate labeled tracks.
