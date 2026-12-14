"""Stream a bounded MIRACL dev corpus/query subset with native relevance judgments."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import re
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DATASET = "hotchpotch/miracl-hf-unified"
SUPPORTED_LANGUAGES = ("yo", "sw", "bn", "te", "th", "hi", "ko", "ar", "fr", "es", "de")
MAX_QUERY_LIMIT = 500
MAX_CORPUS_LIMIT = 100_000


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> tuple[str, int]:
    hasher = hashlib.sha256()
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            line = json.dumps(
                row, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            stream.write(line + "\n")
            hasher.update((line + "\n").encode("utf-8"))
            count += 1
    return hasher.hexdigest(), count


def _stable_id(value: Any) -> str:
    value = str(value).strip()
    if not value:
        raise ValueError("MIRACL contains an empty record identifier")
    return value


def prepare_miracl_pack(
    output_dir: Path,
    *,
    language: str = "yo",
    split: str = "dev",
    max_queries: int = 100,
    max_corpus_docs: int = 100_000,
) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing benchmark directory: {output_dir}"
        )
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"language must be one of: {', '.join(SUPPORTED_LANGUAGES)}")
    if split not in {"dev", "testA", "testB"}:
        raise ValueError("Use a held-out MIRACL dev or test split")
    if not 1 <= max_queries <= MAX_QUERY_LIMIT:
        raise ValueError(f"max_queries must be between 1 and {MAX_QUERY_LIMIT}")
    if not 1 <= max_corpus_docs <= MAX_CORPUS_LIMIT:
        raise ValueError(f"max_corpus_docs must be between 1 and {MAX_CORPUS_LIMIT}")

    try:
        from datasets import load_dataset
        from huggingface_hub import HfApi
    except ImportError as exc:
        raise RuntimeError(
            "Install benchmarks/requirements.txt to stream Hugging Face datasets"
        ) from exc

    revision = HfApi().dataset_info(DATASET).sha
    if not re.fullmatch(r"[0-9a-f]{40}", str(revision)):
        raise RuntimeError("Hugging Face did not return a pinned MIRACL commit")
    queries_stream = load_dataset(
        DATASET,
        f"{language}_queries",
        split=split,
        streaming=True,
        revision=revision,
    )
    source_queries: list[dict[str, Any]] = []
    for row in queries_stream:
        positives = [int(value) for value in (row.get("positives") or [])]
        if not positives:
            continue
        source_queries.append(
            {
                "id": _stable_id(row["query_id"]),
                "text": str(row["query"]).strip(),
                "language": language,
                "positive_indices": positives,
            }
        )

    corpus_stream = load_dataset(
        DATASET,
        f"{language}_corpus",
        split="train",
        streaming=True,
        revision=revision,
    )
    corpus_rows: list[dict[str, str]] = []
    for row in corpus_stream:
        corpus_rows.append(
            {
                "id": _stable_id(row["docid"]),
                "title": str(row.get("title") or "").strip(),
                "text": str(row["text"]).strip(),
            }
        )
        if len(corpus_rows) >= max_corpus_docs:
            break
    if not corpus_rows:
        raise RuntimeError("The MIRACL corpus stream returned no documents")

    valid_queries = [
        query
        for query in source_queries
        if any(0 <= index < len(corpus_rows) for index in query["positive_indices"])
    ][:max_queries]
    if not valid_queries:
        raise RuntimeError(
            "No positive MIRACL judgments fall inside the streamed corpus prefix; increase max_corpus_docs"
        )
    qrels: list[dict[str, Any]] = []
    for query in valid_queries:
        for index in query["positive_indices"]:
            if 0 <= index < len(corpus_rows):
                qrels.append(
                    {
                        "query_id": query["id"],
                        "corpus_id": corpus_rows[index]["id"],
                        "relevance": 1,
                    }
                )

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temp_dir: Path | None = None
    try:
        temp_dir = Path(
            tempfile.mkdtemp(prefix=f".{output_dir.name}-", dir=output_dir.parent)
        )
        corpus_sha, corpus_count = _write_jsonl(temp_dir / "corpus.jsonl", corpus_rows)
        query_sha, query_count = _write_jsonl(
            temp_dir / "queries.jsonl",
            (
                {key: value for key, value in row.items() if key != "positive_indices"}
                for row in valid_queries
            ),
        )
        qrel_sha, qrel_count = _write_jsonl(temp_dir / "qrels.jsonl", qrels)
        complete = corpus_count < max_corpus_docs
        manifest: dict[str, Any] = {
            "schema_version": 1,
            "benchmark_id": f"miracl-{language}-{split}-hf",
            "created_at_utc": datetime.now(UTC).isoformat(),
            "source": {
                "dataset": DATASET,
                "revision": revision,
                "query_config": f"{language}_queries",
                "query_split": split,
                "corpus_config": f"{language}_corpus",
                "corpus_split": "train",
                "license": "Dataset card: Apache-2.0; Wikipedia passage source attribution required.",
                "attribution": "MIRACL authors; MIRACL Unified maintainer; Wikipedia contributors.",
                "urls": [f"https://huggingface.co/datasets/{DATASET}"],
                "loader_versions": {
                    "datasets": importlib.metadata.version("datasets"),
                    "huggingface_hub": importlib.metadata.version("huggingface_hub"),
                },
            },
            "scope": {
                "corpus_documents": corpus_count,
                "corpus_complete": complete,
                "queries_requested": max_queries,
                "queries_retained": query_count,
                "qrel_count": qrel_count,
                "languages": [language],
                "privacy": "Public native-speaker retrieval benchmark; no AverQel customer data.",
                "limitations": [
                    f"MIRACL {language} {split} only; do not aggregate it with another language or dataset without reporting separate strata.",
                    "MIRACL relevance judgments measure passage retrieval, not generated answer quality or citation support.",
                    "The dataset card attributes passage text to Wikipedia; preserve the cited attribution and license notices when redistributing text.",
                    *(
                        [
                            "A corpus prefix is an incomplete diagnostic and misses relevant documents outside the prefix."
                        ]
                        if not complete
                        else []
                    ),
                ],
            },
            "checksums_sha256": {
                "corpus.jsonl": corpus_sha,
                "queries.jsonl": query_sha,
                "qrels.jsonl": qrel_sha,
            },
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
    parser.add_argument("--language", choices=SUPPORTED_LANGUAGES, default="yo")
    parser.add_argument("--split", choices=("dev", "testA", "testB"), default="dev")
    parser.add_argument("--max-queries", type=int, default=100)
    parser.add_argument("--max-corpus-docs", type=int, default=100_000)
    args = parser.parse_args()
    manifest = prepare_miracl_pack(
        args.output_dir,
        language=args.language,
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
