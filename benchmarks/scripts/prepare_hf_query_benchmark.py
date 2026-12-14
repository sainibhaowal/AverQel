"""Stream a bounded, reproducible public Query benchmark pack from Hugging Face."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import re
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DATASET_REPOS = ("BeIR/scifact", "BeIR/scifact-qrels")
MAX_QUERY_LIMIT = 300
MAX_CORPUS_LIMIT = 20_000


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            line = json.dumps(
                row, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            stream.write(line + "\n")
            digest.update((line + "\n").encode("utf-8"))
    return digest.hexdigest()


def _stable_id(value: Any) -> str:
    normalized = str(value).strip()
    if not normalized:
        raise ValueError("Hugging Face record has an empty identifier")
    return normalized


def _dataset_sha(repo: str) -> str:
    from huggingface_hub import HfApi

    sha = HfApi().dataset_info(repo).sha
    if not re.fullmatch(r"[0-9a-f]{40}", str(sha)):
        raise RuntimeError(f"Hugging Face did not return a pinned commit for {repo}")
    return str(sha)


def prepare_pack(
    output_dir: Path,
    *,
    split: str = "test",
    max_queries: int = 100,
    max_corpus_docs: int = 0,
) -> dict[str, Any]:
    """Export complete corpus plus a deterministic, qrel-backed query subset."""
    if output_dir.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing benchmark directory: {output_dir}"
        )
    if not 1 <= max_queries <= MAX_QUERY_LIMIT:
        raise ValueError(f"max_queries must be between 1 and {MAX_QUERY_LIMIT}")
    if not 0 <= max_corpus_docs <= MAX_CORPUS_LIMIT:
        raise ValueError(f"max_corpus_docs must be between 0 and {MAX_CORPUS_LIMIT}")
    if split not in {"train", "test"}:
        raise ValueError("split must be 'train' or 'test'")

    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "Install benchmarks/requirements.txt to stream Hugging Face datasets"
        ) from exc

    revisions = {repo: _dataset_sha(repo) for repo in DATASET_REPOS}
    source = DATASET_REPOS[0]
    qrels_source = DATASET_REPOS[1]
    query_rows = load_dataset(
        source, "queries", split="queries", streaming=True, revision=revisions[source]
    )
    qrel_rows = load_dataset(
        qrels_source, split=split, streaming=True, revision=revisions[qrels_source]
    )
    qrels_by_query: dict[str, dict[str, int]] = defaultdict(dict)
    for row in qrel_rows:
        query_id = _stable_id(row["query-id"])
        corpus_id = _stable_id(row["corpus-id"])
        relevance = int(row["score"])
        if relevance > 0:
            qrels_by_query[query_id][corpus_id] = relevance

    available_queries: list[dict[str, str]] = []
    for row in query_rows:
        query_id = _stable_id(row["_id"])
        if query_id not in qrels_by_query:
            continue
        available_queries.append(
            {"id": query_id, "text": str(row["text"]).strip(), "language": "en"}
        )
    available_queries.sort(
        key=lambda row: (0, int(row["id"])) if row["id"].isdigit() else (1, row["id"])
    )
    if not available_queries:
        raise RuntimeError(f"No qrel-backed queries found in the '{split}' split")

    corpus_stream = load_dataset(
        source, "corpus", split="corpus", streaming=True, revision=revisions[source]
    )
    corpus_rows: list[dict[str, str]] = []
    for row in corpus_stream:
        corpus_rows.append(
            {
                "id": _stable_id(row["_id"]),
                "title": str(row.get("title") or "").strip(),
                "text": str(row["text"]).strip(),
            }
        )
        if max_corpus_docs and len(corpus_rows) >= max_corpus_docs:
            break
    if not corpus_rows:
        raise RuntimeError("The Hugging Face corpus stream returned no documents")
    corpus_ids = {row["id"] for row in corpus_rows}

    qrels: list[dict[str, Any]] = []
    retained_queries: list[dict[str, str]] = []
    valid_queries: list[dict[str, str]] = []
    for query in available_queries:
        judgments = qrels_by_query[query["id"]]
        retained = [doc_id for doc_id in judgments if doc_id in corpus_ids]
        if retained:
            valid_queries.append(query)
    retained_queries = valid_queries[:max_queries]
    for query in retained_queries:
        judgments = qrels_by_query[query["id"]]
        qrels.extend(
            {
                "query_id": query["id"],
                "corpus_id": doc_id,
                "relevance": judgments[doc_id],
            }
            for doc_id in judgments
            if doc_id in corpus_ids
        )
    if not retained_queries:
        raise RuntimeError(
            "No selected queries have relevant documents in this corpus subset; increase max_corpus_docs"
        )

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temp_dir: Path | None = None
    try:
        temp_dir = Path(
            tempfile.mkdtemp(prefix=f".{output_dir.name}-", dir=output_dir.parent)
        )
        checksums = {
            "corpus.jsonl": _write_jsonl(temp_dir / "corpus.jsonl", corpus_rows),
            "queries.jsonl": _write_jsonl(temp_dir / "queries.jsonl", retained_queries),
            "qrels.jsonl": _write_jsonl(temp_dir / "qrels.jsonl", qrels),
        }
        manifest: dict[str, Any] = {
            "schema_version": 1,
            "benchmark_id": "beir-scifact-hf",
            "created_at_utc": datetime.now(UTC).isoformat(),
            "source": {
                "dataset": source,
                "qrels_dataset": qrels_source,
                "revisions": revisions,
                "query_split": split,
                "license": "CC-BY-SA-4.0",
                "attribution": "SciFact / BEIR; Hugging Face dataset cards and original authors",
                "urls": [
                    f"https://huggingface.co/datasets/{source}",
                    f"https://huggingface.co/datasets/{qrels_source}",
                ],
                "loader_versions": {
                    "datasets": importlib.metadata.version("datasets"),
                    "huggingface_hub": importlib.metadata.version("huggingface_hub"),
                },
            },
            "scope": {
                "corpus_documents": len(corpus_rows),
                "corpus_complete": not bool(max_corpus_docs),
                "queries_requested": max_queries,
                "queries_retained": len(retained_queries),
                "qrel_count": len(qrels),
                "languages": sorted({row["language"] for row in retained_queries}),
                "privacy": "Public research benchmark; contains no AverQel customer data.",
                "limitations": [
                    "SciFact is English-only and measures scientific-claim retrieval, not workplace-document QA.",
                    "When corpus_documents is capped, report metrics only as candidate-subset diagnostics.",
                    "Dataset relevance labels do not measure generated answer quality or citation support.",
                    "Unjudged corpus passages are treated as non-relevant by standard ranking metrics; this can undercount relevance.",
                ],
            },
            "checksums_sha256": checksums,
        }
        (temp_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        temp_dir.rename(output_dir)
        temp_dir = None
        return manifest
    finally:
        if temp_dir is not None:
            for child in temp_dir.iterdir():
                child.unlink()
            temp_dir.rmdir()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "test"), default="test")
    parser.add_argument("--max-queries", type=int, default=100)
    parser.add_argument(
        "--max-corpus-docs",
        type=int,
        default=0,
        help="Optional streaming prefix cap; 0 exports the complete (about 5.2K passage) SciFact corpus.",
    )
    args = parser.parse_args()
    manifest = prepare_pack(
        args.output_dir,
        split=args.split,
        max_queries=args.max_queries,
        max_corpus_docs=args.max_corpus_docs,
    )
    print(
        json.dumps(
            {"output_dir": str(args.output_dir), "scope": manifest["scope"]}, indent=2
        )
    )


if __name__ == "__main__":
    main()
