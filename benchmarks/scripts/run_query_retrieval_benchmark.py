"""Run reproducible CPU BM25, dense, hybrid, and reranker retrieval benchmarks."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import resource
import statistics
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPOSITORY_ROOT / "backend"
BENCHMARKS_ROOT = REPOSITORY_ROOT / "benchmarks"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(BENCHMARKS_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_ROOT))

_retrieval_metrics = importlib.import_module("averqel_benchmarks.retrieval_metrics")
BM25Index = _retrieval_metrics.BM25Index
percentile = _retrieval_metrics.percentile
reciprocal_rank_fusion = _retrieval_metrics.reciprocal_rank_fusion
score_ranking = _retrieval_metrics.score_ranking
ChunkingService = importlib.import_module(
    "app.ingestion.services.chunking_service"
).ChunkingService
LocalInferenceRuntime = importlib.import_module(
    "app.inference.runtime"
).LocalInferenceRuntime


DEFAULT_MODELS = (
    "ibm-granite/granite-embedding-97m-multilingual-r2",
    "Qwen/Qwen3-Embedding-0.6B",
)
RERANKER = "Qwen/Qwen3-Reranker-0.6B"
METRIC_CUTOFFS = (1, 5, 10)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not rows:
        raise ValueError(f"Benchmark input is empty: {path.name}")
    return rows


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _cpu_model() -> str:
    cpu_info = Path("/proc/cpuinfo")
    if cpu_info.is_file():
        for line in cpu_info.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith(("model name", "hardware")) and ":" in line:
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def _model_file(model_root: Path, model_name: str, kind: str) -> Path:
    normalized = model_name.lower()
    if kind == "reranker":
        return model_root / "rerankers" / "Qwen3-Reranker-0.6B" / "model_q4.onnx"
    if "granite" in normalized:
        return (
            model_root
            / "embeddings"
            / "granite-embedding-97m-multilingual-r2"
            / "model.onnx"
        )
    if "qwen3-embedding" in normalized:
        return (
            model_root / "embeddings" / "Qwen3-Embedding-0.6B" / "model_quantized.onnx"
        )
    raise ValueError(f"Unsupported benchmark embedding model: {model_name}")


def _validate_pack(
    manifest: dict[str, Any],
    corpus: list[dict[str, Any]],
    queries: list[dict[str, Any]],
    qrels: list[dict[str, Any]],
) -> None:
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported benchmark manifest schema_version")
    corpus_ids = [str(row["id"]) for row in corpus]
    query_ids = [str(row["id"]) for row in queries]
    if len(corpus_ids) != len(set(corpus_ids)) or len(query_ids) != len(set(query_ids)):
        raise ValueError("Corpus and query identifiers must be unique")
    corpus_id_set, query_id_set = set(corpus_ids), set(query_ids)
    qrel_pairs: set[tuple[str, str]] = set()
    for row in corpus:
        if not str(row.get("text", "")).strip():
            raise ValueError(f"Corpus document {row['id']} has empty text")
    for row in queries:
        if not str(row.get("text", "")).strip():
            raise ValueError(f"Query {row['id']} has empty text")
    for row in qrels:
        query_id, corpus_id = str(row["query_id"]), str(row["corpus_id"])
        if query_id not in query_id_set:
            raise ValueError("qrels references a missing query")
        if corpus_id not in corpus_id_set:
            raise ValueError("qrels references a missing corpus document")
        if int(row["relevance"]) < 0:
            raise ValueError("qrels relevance values must be non-negative")
        if (query_id, corpus_id) in qrel_pairs:
            raise ValueError("qrels contains duplicate query/document judgments")
        qrel_pairs.add((query_id, corpus_id))


def _ranked_document_scores(
    chunk_ids: list[str], scores: np.ndarray
) -> list[tuple[str, float]]:
    best: dict[str, float] = {}
    for chunk_id, score in zip(chunk_ids, scores, strict=True):
        document_id = chunk_id.split("::chunk:", 1)[0]
        best[document_id] = max(best.get(document_id, float("-inf")), float(score))
    return sorted(best.items(), key=lambda item: (-item[1], item[0]))


def _metric_summary(
    rankings: dict[str, list[str]],
    qrels_by_query: dict[str, dict[str, int]],
    queries: list[dict[str, Any]],
    latencies: dict[str, float],
) -> dict[str, Any]:
    per_query: dict[str, dict[str, Any]] = {}
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for query in queries:
        query_id = str(query["id"])
        metrics = score_ranking(
            rankings.get(query_id, []),
            qrels_by_query.get(query_id, {}),
            cutoffs=METRIC_CUTOFFS,
        )
        metrics["latency_ms"] = latencies.get(query_id)
        per_query[query_id] = metrics
        buckets[str(query.get("language") or "und")].append(metrics)

    def average(items: list[dict[str, Any]], key: str) -> float | None:
        values = [float(item[key]) for item in items if item.get(key) is not None]
        return statistics.fmean(values) if values else None

    return {
        "queries": len(queries),
        "metrics_macro": {
            key: average(list(per_query.values()), key)
            for key in (
                "reciprocal_rank",
                "average_precision",
                "recall@1",
                "recall@5",
                "recall@10",
                "precision@5",
                "ndcg@10",
            )
        },
        "latency_ms": {
            "mean": average(list(per_query.values()), "latency_ms"),
            "p50": percentile(
                [float(row["latency_ms"]) for row in per_query.values()], 50
            ),
            "p95": percentile(
                [float(row["latency_ms"]) for row in per_query.values()], 95
            ),
        },
        "by_language": {
            lang: {
                "queries": len(rows),
                "recall@10": average(rows, "recall@10"),
                "mrr": average(rows, "reciprocal_rank"),
                "ndcg@10": average(rows, "ndcg@10"),
                "latency_ms_mean": average(rows, "latency_ms"),
            }
            for lang, rows in sorted(buckets.items())
        },
        "per_query": per_query,
    }


def run_benchmark(
    pack_dir: Path,
    output_dir: Path,
    *,
    models_root: Path,
    embedding_models: list[str],
    run_reranker: bool,
    rerank_top_k: int,
    cpu_threads: int,
    embedding_batch_size: int,
) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(
            f"Refusing to overwrite benchmark report directory: {output_dir}"
        )
    if not 1 <= cpu_threads <= 8:
        raise ValueError("cpu_threads must be between 1 and 8")
    if not 1 <= embedding_batch_size <= 64:
        raise ValueError("embedding_batch_size must be between 1 and 64")
    if rerank_top_k < max(METRIC_CUTOFFS):
        raise ValueError(f"rerank_top_k must be at least {max(METRIC_CUTOFFS)}")
    if run_reranker and not embedding_models:
        raise ValueError(
            "reranking requires at least one embedding model to produce candidates"
        )
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    for filename, expected_checksum in manifest.get("checksums_sha256", {}).items():
        if filename not in {"corpus.jsonl", "queries.jsonl", "qrels.jsonl"}:
            raise ValueError("Benchmark manifest contains an unexpected data file")
        actual_checksum = _sha256(pack_dir / filename)
        if actual_checksum != expected_checksum:
            raise ValueError(
                f"Benchmark file checksum does not match manifest: {filename}"
            )
    corpus = _read_jsonl(pack_dir / "corpus.jsonl")
    queries = _read_jsonl(pack_dir / "queries.jsonl")
    qrels = _read_jsonl(pack_dir / "qrels.jsonl")
    _validate_pack(manifest, corpus, queries, qrels)
    qrels_by_query: dict[str, dict[str, int]] = defaultdict(dict)
    for row in qrels:
        query_id, corpus_id = str(row["query_id"]), str(row["corpus_id"])
        qrels_by_query[query_id][corpus_id] = int(row["relevance"])

    chunker = ChunkingService()
    chunk_started = time.perf_counter()
    chunks: list[dict[str, Any]] = []
    for document in corpus:
        text = str(document["text"])
        pieces = chunker.chunk(text, source_metadata={"corpus_id": str(document["id"])})
        if not pieces:
            pieces = [SimpleNamespace(content=text)]
        for piece_index, piece in enumerate(pieces):
            chunks.append(
                {
                    "id": f"{document['id']}::chunk:{piece_index}",
                    "document_id": str(document["id"]),
                    "text": piece.content,
                }
            )
    chunk_seconds = time.perf_counter() - chunk_started
    chunk_texts = [row["text"] for row in chunks]
    chunk_ids = [row["id"] for row in chunks]
    query_texts = [str(row["text"]) for row in queries]
    corpus_text_by_id = {
        str(row["id"]): f"{row.get('title', '')}\n\n{row['text']}".strip()
        for row in corpus
    }
    query_ids = [str(row["id"]) for row in queries]

    output: dict[str, Any] = {
        "schema_version": 1,
        "benchmark_id": manifest["benchmark_id"],
        "created_at_utc": datetime.now(UTC).isoformat(),
        "dataset": manifest["source"],
        "dataset_scope": manifest["scope"],
        "runtime": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "cpu_model": _cpu_model(),
            "onnxruntime_version": (
                importlib.metadata.version("onnxruntime") if embedding_models else None
            ),
            "onnx_providers": ["CPUExecutionProvider"] if embedding_models else [],
            "cpu_threads_limit": cpu_threads,
            "corpus_complete": bool(manifest["scope"].get("corpus_complete")),
            "publication_track": "public-retrieval-only",
            "limitations": [
                *(
                    [
                        "Dense scoring is exact in-memory cosine, not pgvector ANN or database latency."
                    ]
                    if embedding_models
                    else []
                ),
                "BM25 is a transparent in-process reference implementation and is not PostgreSQL ts_rank_cd.",
                "Document-level answer quality, production API overhead, citation support, and tenant authorization are separate tracks.",
            ],
        },
        "ingestion_preprocessing": {
            "source_documents": len(corpus),
            "chunks": len(chunks),
            "source_characters": sum(len(str(row["text"])) for row in corpus),
            "chunk_characters": sum(len(value) for value in chunk_texts),
            "chunking_seconds": chunk_seconds,
            "documents_per_second": (
                len(corpus) / chunk_seconds if chunk_seconds else None
            ),
            "chunks_per_second": len(chunks) / chunk_seconds if chunk_seconds else None,
            "chars_per_second": (
                sum(len(str(row["text"])) for row in corpus) / chunk_seconds
                if chunk_seconds
                else None
            ),
            "chunk_character_expansion_ratio": sum(len(value) for value in chunk_texts)
            / max(1, sum(len(str(row["text"])) for row in corpus)),
        },
        "indexing": {},
        "search": {},
        "environment": {
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        },
    }

    bm25_index_started = time.perf_counter()
    bm25_index = BM25Index(chunk_texts)
    bm25_index_seconds = time.perf_counter() - bm25_index_started
    bm25_rankings: dict[str, list[str]] = {}
    bm25_latency: dict[str, float] = {}
    for query_id, query_text in zip(query_ids, query_texts, strict=True):
        started = time.perf_counter()
        scores = bm25_index.score(query_text)
        bm25_latency[query_id] = (time.perf_counter() - started) * 1000
        doc_scores = _ranked_document_scores(
            chunk_ids, np.asarray(scores, dtype=np.float32)
        )
        bm25_rankings[query_id] = [item_id for item_id, _ in doc_scores]
    output["indexing"]["bm25_reference"] = {"index_build_seconds": bm25_index_seconds}
    output["search"]["bm25_reference"] = _metric_summary(
        bm25_rankings, qrels_by_query, queries, bm25_latency
    )

    runtime = LocalInferenceRuntime(
        SimpleNamespace(local_models_root=str(models_root)),
        intra_op_num_threads=cpu_threads,
    )
    models: dict[str, Any] = {}
    for model_name in embedding_models:
        model_path = _model_file(models_root, model_name, "embedding")
        if not model_path.is_file():
            raise FileNotFoundError(f"Model is not downloaded: {model_path}")
        warmup_started = time.perf_counter()
        runtime.embed_many(
            model_name=model_name,
            texts=[chunk_texts[0]],
            batch_size=1,
            normalize=True,
            input_type="passage",
        )
        model_warmup_seconds = time.perf_counter() - warmup_started
        index_started = time.perf_counter()
        print(
            f"Embedding {len(chunk_texts)} passage chunks with {model_name} (batch={embedding_batch_size}, CPU threads={cpu_threads})",
            flush=True,
        )
        document_vectors = np.asarray(
            runtime.embed_many(
                model_name=model_name,
                texts=chunk_texts,
                batch_size=embedding_batch_size,
                normalize=True,
                input_type="passage",
            ),
            dtype=np.float32,
        )
        index_seconds = time.perf_counter() - index_started
        if document_vectors.ndim != 2 or document_vectors.shape[0] != len(chunks):
            raise RuntimeError(
                f"Embedding model returned an invalid corpus matrix: {model_name}"
            )
        dense_rankings: dict[str, list[str]] = {}
        hybrid_rankings: dict[str, list[str]] = {}
        reranked_rankings: dict[str, list[str]] = {}
        dense_latency: dict[str, float] = {}
        hybrid_latency: dict[str, float] = {}
        rerank_latency: dict[str, float] = {}
        candidate_documents: dict[str, list[str]] = {}
        query_embedding_latency: dict[str, float] = {}
        for query_id, query_text in zip(query_ids, query_texts, strict=True):
            query_embedding_started = time.perf_counter()
            query_vector = np.asarray(
                runtime.embed_many(
                    model_name=model_name,
                    texts=[query_text],
                    batch_size=1,
                    normalize=True,
                    input_type="query",
                )[0],
                dtype=np.float32,
            )
            query_embedding_latency[query_id] = (
                time.perf_counter() - query_embedding_started
            ) * 1000
            if query_vector.shape[0] != document_vectors.shape[1]:
                raise RuntimeError(
                    f"Query and passage embedding dimensions differ: {model_name}"
                )
            query_started = time.perf_counter()
            scores = document_vectors @ query_vector
            doc_scores = _ranked_document_scores(chunk_ids, scores)
            dense_latency[query_id] = (
                query_embedding_latency[query_id]
                + (time.perf_counter() - query_started) * 1000
            )
            dense_rankings[query_id] = [item_id for item_id, _ in doc_scores]
            sparse_scores = bm25_index.score(query_text)
            sparse_ranking = [
                item_id
                for item_id, _ in _ranked_document_scores(
                    chunk_ids, np.asarray(sparse_scores, dtype=np.float32)
                )
            ]
            rrf_scores = reciprocal_rank_fusion(
                dense_rankings[query_id], sparse_ranking
            )
            hybrid_rankings[query_id] = [item_id for item_id, _ in rrf_scores]
            candidate_documents[query_id] = hybrid_rankings[query_id][:rerank_top_k]
            hybrid_latency[query_id] = dense_latency[query_id] + bm25_latency[query_id]

        model_result: dict[str, Any] = {
            "model": model_name,
            "onnx_model_sha256": _sha256(model_path),
            "embedding_dimension": int(document_vectors.shape[1]),
            "indexing": {
                "model_load_and_warmup_seconds": model_warmup_seconds,
                "embedding_batch_size": embedding_batch_size,
                "document_embedding_seconds": index_seconds,
                "chunks_per_second": (
                    len(chunks) / index_seconds if index_seconds else None
                ),
            },
            "dense_exact": _metric_summary(
                dense_rankings, qrels_by_query, queries, dense_latency
            ),
            "hybrid_rrf": _metric_summary(
                hybrid_rankings, qrels_by_query, queries, hybrid_latency
            ),
        }
        if run_reranker:
            rerank_path = _model_file(models_root, RERANKER, "reranker")
            if not rerank_path.is_file():
                raise FileNotFoundError(f"Reranker is not downloaded: {rerank_path}")
            for query in queries:
                query_id = str(query["id"])
                doc_ids = candidate_documents[query_id]
                candidate_chunks = [corpus_text_by_id[doc_id] for doc_id in doc_ids]
                started = time.perf_counter()
                reranked = runtime.rerank(
                    model_name=RERANKER,
                    query=str(query["text"]),
                    documents=candidate_chunks,
                )
                rerank_latency[query_id] = (
                    time.perf_counter() - started
                ) * 1000 + dense_latency[query_id]
                reranked_rankings[query_id] = [doc_ids[index] for index, _ in reranked]
            model_result["reranker"] = {
                "model": RERANKER,
                "onnx_model_sha256": _sha256(rerank_path),
                "candidate_k": rerank_top_k,
                "metrics": _metric_summary(
                    reranked_rankings, qrels_by_query, queries, rerank_latency
                ),
            }
        models[model_name] = model_result
        output["indexing"][model_name] = model_result["indexing"]
        output["search"][model_name] = {
            "dense_exact": model_result["dense_exact"],
            "hybrid_rrf": model_result["hybrid_rrf"],
            **(
                {"reranker": model_result["reranker"]}
                if "reranker" in model_result
                else {}
            ),
        }

    output["models"] = models
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir()
    report_path = output_dir / "report.json"
    report_path.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown_path = output_dir / "report.md"
    markdown_path.write_text(render_markdown(output), encoding="utf-8")
    return output


def render_markdown(report: dict[str, Any]) -> str:
    source = report["dataset"]
    revision_text = source.get("revision") or ", ".join(
        f"{name}={revision}"
        for name, revision in sorted(source.get("revisions", {}).items())
    )
    lines = [
        "# AverQel Query Retrieval Benchmark",
        "",
        f"- Run: `{report['created_at_utc']}`",
        f"- Dataset: `{report['benchmark_id']}` at pinned revisions",
        f"- Source commit(s): `{revision_text or source.get('revision', 'not recorded')}`",
        f"- Dataset license/attribution: {source.get('license', 'see source dataset card')}; {source.get('attribution', 'see dataset card')}",
        f"- Corpus: {report['dataset_scope']['corpus_documents']} passages; {report['dataset_scope']['queries_retained']} queries",
        f"- Positive relevance judgments: {report['dataset_scope'].get('qrel_count', 'not recorded')}",
        f"- Corpus complete: `{report['dataset_scope']['corpus_complete']}`",
        f"- Report track: `{report['runtime']['publication_track']}`",
        f"- Language stratum(s): `{', '.join(report['dataset_scope'].get('languages', []))}`",
        f"- CPU: `{report['runtime']['cpu_model']}`; {report['runtime']['cpu_count']} visible cores; limit `{report['runtime']['cpu_threads_limit']}` threads",
        f"- ONNX provider: `{', '.join(report['runtime']['onnx_providers']) or 'not used in BM25-only run'}`",
        "",
        "## Chunking and embedding throughput",
        "",
        "| Stage | Items | Seconds | Items/second |",
        "|---|---:|---:|---:|",
        f"| Chunking | {report['ingestion_preprocessing']['chunks']} chunks | {report['ingestion_preprocessing']['chunking_seconds']:.3f} | {report['ingestion_preprocessing']['chunks_per_second']:.2f} |",
    ]
    lines.append(
        f"Chunk text/source character expansion ratio: `{_fmt(report['ingestion_preprocessing']['chunk_character_expansion_ratio'], 3)}` (includes configured overlap)."
    )
    for model, result in report.get("indexing", {}).items():
        if model == "bm25_reference":
            continue
        lines.append(
            f"| Embedding: {model} | {report['ingestion_preprocessing']['chunks']} chunks | {result['document_embedding_seconds']:.3f} | {result['chunks_per_second']:.2f} |"
        )
    lines.extend(
        [
            "",
            "## Retrieval quality",
            "",
            "| Search path | Queries | Recall@10 | MRR | nDCG@10 | Mean latency (ms) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for name, result in report["search"].items():
        paths = {"bm25_reference": result}
        if name != "bm25_reference":
            paths = {
                "dense_exact": result["dense_exact"],
                "hybrid_rrf": result["hybrid_rrf"],
            }
            if "reranker" in result:
                paths["reranker"] = result["reranker"]["metrics"]
        for path_name, metrics in paths.items():
            macro = metrics["metrics_macro"]
            lines.append(
                f"| {name} / {path_name} | {metrics['queries']} | {_fmt(macro['recall@10'])} | {_fmt(macro['reciprocal_rank'])} | {_fmt(macro['ndcg@10'])} | {_fmt(metrics['latency_ms']['mean'], 2)} |"
            )
    if report.get("models"):
        lines.extend(
            [
                "",
                "## Model fingerprints",
                "",
                "| Model | ONNX SHA-256 | Dimensions | Index batch |",
                "|---|---|---:|---:|",
            ]
        )
        for model_name, model in report["models"].items():
            lines.append(
                f"| {model_name} | `{model['onnx_model_sha256']}` | {model['embedding_dimension']} | {model['indexing']['embedding_batch_size']} |"
            )
            if "reranker" in model:
                reranker = model["reranker"]
                lines.append(
                    f"| {reranker['model']} | `{reranker['onnx_model_sha256']}` | n/a | candidate k={reranker['candidate_k']} |"
                )
    lines.extend(["", "## Interpretation and limits", ""])
    lines.extend(f"- {item}" for item in report["runtime"]["limitations"])
    dataset_limits = report["dataset_scope"].get("limitations", [])
    if report["dataset_scope"].get("corpus_complete"):
        dataset_limits = [
            item for item in dataset_limits if "corpus prefix" not in item.lower()
        ]
    lines.extend(f"- {item}" for item in dataset_limits)
    lines.append(
        "- Answer correctness, OCR accuracy, citation support, access control, and production API latency require their separate labeled tracks."
    )
    return "\n".join(lines) + "\n"


def _fmt(value: Any, digits: int = 4) -> str:
    return "n/a" if value is None else f"{float(value):.{digits}f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--models-root", type=Path, default=BACKEND_ROOT / "models")
    parser.add_argument("--embedding-model", action="append", dest="embedding_models")
    parser.add_argument("--no-reranker", action="store_true")
    parser.add_argument(
        "--bm25-only",
        action="store_true",
        help="Run only the sparse reference path; useful for multilingual corpus sizes unsuitable for CPU dense sweeps.",
    )
    parser.add_argument("--rerank-top-k", type=int, default=50)
    parser.add_argument("--cpu-threads", type=int, default=2)
    parser.add_argument("--embedding-batch-size", type=int, default=16)
    args = parser.parse_args()
    if args.rerank_top_k < max(METRIC_CUTOFFS):
        parser.error(f"rerank-top-k must be at least {max(METRIC_CUTOFFS)}")
    if not 1 <= args.cpu_threads <= 8:
        parser.error(
            "cpu-threads must be between 1 and 8 to keep benchmark resource use bounded"
        )
    if not 1 <= args.embedding_batch_size <= 64:
        parser.error("embedding-batch-size must be between 1 and 64")
    with threadpool_limits(limits=args.cpu_threads):
        result = run_benchmark(
            args.pack_dir,
            args.output_dir,
            models_root=args.models_root,
            embedding_models=(
                []
                if args.bm25_only
                else (args.embedding_models or list(DEFAULT_MODELS))
            ),
            run_reranker=not (args.no_reranker or args.bm25_only),
            rerank_top_k=args.rerank_top_k,
            cpu_threads=args.cpu_threads,
            embedding_batch_size=args.embedding_batch_size,
        )
    print(
        json.dumps(
            {
                "report": str(args.output_dir / "report.md"),
                "models": list(result["models"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
