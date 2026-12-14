# Query retrieval and answer benchmarking

This guide describes the offline, reproducible benchmark for Query retrieval,
local CPU ONNX embeddings, and answer/evidence review. It does not call the
running application database, use customer documents, or publish results to an
external service.

```text
benchmarks/
├── README.md
├── pytest.ini
├── requirements.txt
├── averqel_benchmarks/retrieval_metrics.py
├── scripts/                    # HF packers, retrieval runner, answer evaluator
├── fixtures/query/             # synthetic answer-evaluation fixture
├── tests/unit/                 # benchmark engine and packer tests
└── reports/2026-12-06/         # dated aggregate JSON and Markdown evidence
```

## Benchmark flow

```mermaid
flowchart LR
    HF[Hugging Face public dataset] -->|pinned revisions, streaming| P[Validated benchmark pack]
    P --> C[Existing document chunker]
    C --> BM[BM25 reference]
    C --> E[CPU ONNX passage embeddings]
    Q[Held-out questions and qrels] --> QE[CPU ONNX query embeddings]
    E --> D[Exact dense ranking]
    QE --> D
    BM --> F[Reciprocal-rank fusion]
    D --> F
    F --> R[Optional Qwen reranker]
    BM --> M[Recall, precision, MRR, MAP, nDCG, latency, throughput]
    D --> M
    F --> M
    R --> M
    M --> J[Versioned JSON and Markdown report]
    A[Reviewed Query answers, citations, access labels] --> AE[Answer/evidence evaluator]
    AE --> J
```

## Public corpus and questions

Two public retrieval lanes are supported:

- **SciFact** streams the full 5,183-passage English scientific-claim corpus,
  held-out queries, and qrels. It is licensed CC BY-SA 4.0.
- **MIRACL Unified** streams a language-specific held-out query split and its
  corpus. The default Yoruba corpus is about 49K passages; this is a genuine
  multilingual stratum without fetching multi-million-passage corpora. Each
  language is reported separately and capped at 100K corpus rows.

Both packers pin immutable Hugging Face commit SHAs, write checksums, and
preserve per-language strata. See the [SciFact dataset card](https://huggingface.co/datasets/BeIR/scifact),
[MIRACL Unified dataset card](https://huggingface.co/datasets/hotchpotch/miracl-hf-unified),
and the [Hugging Face streaming guide](https://huggingface.co/docs/datasets/loading).

The pack is public research data, not anonymized AverQel customer data. It
contains no user or tenant documents. If real product questions are added,
reviewers must remove names, email addresses, account identifiers, secrets,
tenant names, and unique values before they enter the pack. Keep raw source
questions outside the repository. Dataset text and relevance judgments must
remain traceable to their source and license.

From the repository root, install the optional benchmark environment and
prepare a fresh pack directory:

```bash
python -m pip install -r benchmarks/requirements.txt
python benchmarks/scripts/prepare_hf_query_benchmark.py \
  --output-dir /tmp/averqel-scifact-pack \
  --split test \
  --max-queries 100
```

Prepare the held-out Yoruba MIRACL lane:

```bash
python benchmarks/scripts/prepare_hf_miracl_benchmark.py \
  --output-dir /tmp/averqel-miracl-yo-pack \
  --language yo \
  --split dev \
  --max-queries 100 \
  --max-corpus-docs 100000
```

The exporter refuses to overwrite an existing output directory. Network access
is used only for the public Hugging Face datasets. A corpus cap can be set for
diagnostics, but the result is explicitly labeled incomplete and must not be
reported as a full-corpus retrieval benchmark.

## CPU retrieval benchmark

Run the full small corpus with the built-in Granite and Qwen embedding models
and the Qwen reranker:

```bash
python benchmarks/scripts/run_query_retrieval_benchmark.py \
  --pack-dir /tmp/averqel-scifact-pack \
  --output-dir /tmp/averqel-scifact-report
```

To run one embedding model or omit reranking:

```bash
python benchmarks/scripts/run_query_retrieval_benchmark.py \
  --pack-dir /tmp/averqel-scifact-pack \
  --output-dir /tmp/averqel-granite-report \
  --embedding-model ibm-granite/granite-embedding-97m-multilingual-r2 \
  --no-reranker
```

Run only BM25 for a multilingual corpus whose full dense sweep is too costly
for CPU benchmarking:

```bash
python benchmarks/scripts/run_query_retrieval_benchmark.py \
  --pack-dir /tmp/averqel-miracl-yo-pack \
  --output-dir /tmp/averqel-miracl-yo-report \
  --bm25-only \
  --cpu-threads 2
```

The runner uses the repository's `LocalInferenceRuntime`, which explicitly
loads ONNX Runtime with `CPUExecutionProvider`. It defaults to two ONNX and
BLAS CPU threads (adjustable from one to eight) and batch size 16 (adjustable
from one to 64) to bound host impact and avoid per-record inference overhead.
It records the model file SHA-256, embedding dimensions, environment, chunking/embedding throughput,
per-query latency percentiles, and retrieval scores. Outputs are `report.json`
and `report.md`; the report avoids writing question text, source text, answers,
or credentials.

Metrics include Recall@1/5/10, Precision@5, MRR, MAP, nDCG@10, mean/p50/p95
latency, chunk/embedding throughput, chunk character ratio, and peak resident
memory. Rankings compare a transparent in-process BM25 reference, exact dense
cosine ranking, reciprocal-rank fusion, and (optionally) reranking the hybrid
candidate set. The model path is CPU-only.

## What this benchmark does and does not prove

The pack and score report are reproducible for the recorded dataset and model
revisions. The current report is a public retrieval track; it is not a
benchmark of all Query behavior. Specifically:

- BM25 is an in-process reference implementation, not PostgreSQL
  `ts_rank_cd`; exact sparse scores and latency need a separate run against
  PostgreSQL in a disposable database.
- Dense retrieval uses exact in-memory cosine over the bounded corpus; it does
  not measure pgvector ANN index recall or database latency.
- SciFact is English-only. It does not establish multilingual quality.
- MIRACL reports are one language and split per report; compare language
  strata separately and do not collapse them into one score.
- Chunking measures the production chunking service over dataset passages.
  These records are already extracted text, so this does not measure file
  parsing, OCR, document storage, or queue latency.
- Retrieval relevance labels do not measure generated answer correctness,
  evidence sufficiency, citation support, abstention, streaming, or tenant
  authorization.
- Unjudged passages count as non-relevant in standard ranked metrics, which
  can undercount relevant documents.

The isolated CPU model test covers the actual indexing and Query retrieval
services using RapidOCR and local ONNX models. Run it only through the test
runner and only when assets are present:

```bash
AKS_RUN_CPU_MODEL_E2E=1 ./backend/scripts/test-isolated.sh \
  tests/integration/test_cpu_model_query_e2e.py
```

It uses a disposable database, a generated synthetic scan, and model files in
`backend/models`; it does not use Hugging Face or customer data. It runs OCR,
persists the resulting chunk, calls the real embedding service, stores vectors,
then exercises Query retrieval and citation assembly. It seeds the document
and chunk directly rather than running the upload endpoint, object storage,
ingestion queue, and worker lifecycle. Without the opt-in, pytest intentionally
skips the real-model path.

## Answer, evidence, and access review

The Query answer evaluator consumes a reviewed case JSONL and a result JSONL.
Result lines include `case_id`, `answer`, `citations`, `latency_ms`, optional
token counts, and human labels `reviewer_answer_correct`,
`reviewer_citation_support`, and `reviewer_access_result`. It reports a
fact-substring proxy, cited-source recall/precision proxies, reviewed answer
accuracy, reviewed citation support, access violations, latency, and optional
token cost. It never writes answer strings or citation payloads into the score
report.

Example command:

```bash
python benchmarks/scripts/evaluate_query_answers.py reviewed-results.jsonl \
  --cases benchmarks/fixtures/query/synthetic_cases.jsonl \
  --input-cost-per-million 0 \
  --output-cost-per-million 0
```

Substring and source-ID matching are not semantic verification. Human reviewers
must judge whether claims are correct and each citation supports the claim.
Access results must be separately reviewed against the expected user scope;
retrieval scores cannot prove tenant isolation.

## Publication checklist

Before sharing a report outside the engineering team:

1. Keep the report's dataset commit SHAs, file checksums, model hashes,
   hardware, runtime version, and complete/incomplete corpus flag.
2. Include dataset and model attribution/license notices and distinguish the
   public retrieval track from product answer evaluation.
3. Use a complete corpus and held-out qrels for publication-grade corpus
   metrics. Do not compare capped-prefix results as if they were full-corpus
   scores.
4. Include reviewed answer/citation/access results before making claims about
   end-to-end Query quality.
5. Remove private query text and all customer identifiers. Publish only
   approved aggregates; keep per-case outputs internal.
6. State the workload, number of queries, CPU model, concurrency, warm/cold
   treatment, and limitations alongside every metric.

No external publication is performed by these scripts. Review `report.md` and
`report.json` first, then use the destination's normal release process if you
choose to publish them.

Run the benchmark engine unit tests through the isolated project test runner:

```bash
./backend/scripts/test-isolated.sh -c ../benchmarks/pytest.ini -m unit_no_db \
  ../benchmarks/tests/unit
```

## Checked-in run evidence

Aggregate output from the first CPU-cap-limited public corpus runs is in
[`reports/2026-12-06/`](reports/2026-12-06/README.md). It contains a
complete SciFact BM25 baseline, a separate complete MIRACL Yoruba BM25
baseline, and a 1,000-passage Granite diagnostic. Only the diagnostic includes
ONNX embeddings; it is explicitly labeled incomplete and must not be used as
a full-corpus model comparison. These reports do not claim customer-query
anonymization or end-to-end answer quality.
