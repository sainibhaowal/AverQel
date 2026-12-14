from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit_no_db

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "prepare_hf_miracl_benchmark.py"
)
SPEC = importlib.util.spec_from_file_location("hf_miracl_benchmark_pack", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
PACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACK)


def test_miracl_dev_pack_maps_positive_row_indices_to_corpus_ids(
    tmp_path, monkeypatch
) -> None:
    revision = "a" * 40
    records = {
        ("yo_queries", "dev"): [
            {
                "query_id": "q-1",
                "query": "question one",
                "positives": [0, 2],
                "negatives": [1],
            },
            {
                "query_id": "q-2",
                "query": "question two",
                "positives": [10],
                "negatives": [],
            },
        ],
        ("yo_corpus", "train"): [
            {"docid": "doc-0", "title": "Title 0", "text": "Passage zero."},
            {"docid": "doc-1", "title": "Title 1", "text": "Passage one."},
            {"docid": "doc-2", "title": "Title 2", "text": "Passage two."},
        ],
    }

    class FakeHfApi:
        def dataset_info(self, _repo):
            return SimpleNamespace(sha=revision)

    datasets_module = types.ModuleType("datasets")
    datasets_module.load_dataset = (
        lambda _repo, config, *, split, streaming, revision: iter(
            records[(config, split)]
        )
    )
    hub_module = types.ModuleType("huggingface_hub")
    hub_module.HfApi = FakeHfApi
    monkeypatch.setitem(sys.modules, "datasets", datasets_module)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub_module)
    monkeypatch.setattr(PACK.importlib.metadata, "version", lambda name: f"test-{name}")

    output = tmp_path / "miracl-pack"
    manifest = PACK.prepare_miracl_pack(
        output,
        language="yo",
        split="dev",
        max_queries=5,
        max_corpus_docs=10,
    )

    queries = [
        json.loads(line) for line in (output / "queries.jsonl").read_text().splitlines()
    ]
    qrels = [
        json.loads(line) for line in (output / "qrels.jsonl").read_text().splitlines()
    ]
    assert queries == [{"id": "q-1", "language": "yo", "text": "question one"}]
    assert qrels == [
        {"corpus_id": "doc-0", "query_id": "q-1", "relevance": 1},
        {"corpus_id": "doc-2", "query_id": "q-1", "relevance": 1},
    ]
    assert manifest["scope"]["corpus_complete"] is True
    assert manifest["scope"]["languages"] == ["yo"]


def test_miracl_pack_rejects_unsupported_language_and_overwrite(tmp_path) -> None:
    with pytest.raises(ValueError, match="language"):
        PACK.prepare_miracl_pack(tmp_path / "unused", language="xx")
    existing = tmp_path / "existing"
    existing.mkdir()
    with pytest.raises(FileExistsError, match="overwrite"):
        PACK.prepare_miracl_pack(existing)
