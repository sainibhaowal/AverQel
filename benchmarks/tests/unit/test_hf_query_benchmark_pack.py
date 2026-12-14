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
    Path(__file__).resolve().parents[2] / "scripts" / "prepare_hf_query_benchmark.py"
)
SPEC = importlib.util.spec_from_file_location("hf_query_benchmark_pack", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
PACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACK)


def test_pack_export_streams_records_pins_sources_and_checksums(
    tmp_path, monkeypatch
) -> None:
    revisions = {
        repo: ("a" if repo == "BeIR/scifact" else "b") * 40
        for repo in PACK.DATASET_REPOS
    }
    records = {
        ("BeIR/scifact", "queries", "queries"): [
            {"_id": "2", "text": "question two", "title": ""},
            {"_id": "1", "text": "question one", "title": ""},
        ],
        ("BeIR/scifact-qrels", None, "test"): [
            {"query-id": "1", "corpus-id": "d1", "score": 1},
            {"query-id": "2", "corpus-id": "d2", "score": 2},
        ],
        ("BeIR/scifact", "corpus", "corpus"): [
            {"_id": "d1", "title": "One", "text": "A scientific passage."},
            {"_id": "d2", "title": "Two", "text": "Another scientific passage."},
        ],
    }

    def fake_load_dataset(repo, config=None, *, split, streaming, revision):
        assert streaming is True
        assert revision == revisions[repo]
        key = (repo, config, split)
        return iter(records[key])

    class FakeHfApi:
        def dataset_info(self, repo):
            return SimpleNamespace(sha=revisions[repo])

    datasets_module = types.ModuleType("datasets")
    datasets_module.load_dataset = fake_load_dataset
    hub_module = types.ModuleType("huggingface_hub")
    hub_module.HfApi = FakeHfApi
    monkeypatch.setitem(sys.modules, "datasets", datasets_module)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub_module)
    monkeypatch.setattr(PACK.importlib.metadata, "version", lambda name: f"test-{name}")
    output = tmp_path / "pack"
    manifest = PACK.prepare_pack(output, max_queries=1)

    assert manifest["scope"]["queries_retained"] == 1
    assert manifest["scope"]["corpus_documents"] == 2
    assert manifest["source"]["revisions"] == revisions
    query_rows = [
        json.loads(line) for line in (output / "queries.jsonl").read_text().splitlines()
    ]
    qrel_rows = [
        json.loads(line) for line in (output / "qrels.jsonl").read_text().splitlines()
    ]
    assert query_rows == [{"id": "1", "language": "en", "text": "question one"}]
    assert qrel_rows == [{"corpus_id": "d1", "query_id": "1", "relevance": 1}]
    assert len(manifest["checksums_sha256"]["corpus.jsonl"]) == 64


def test_pack_export_refuses_to_overwrite_and_invalid_limits(tmp_path) -> None:
    output = tmp_path / "existing"
    output.mkdir()
    with pytest.raises(FileExistsError, match="overwrite"):
        PACK.prepare_pack(output)
    with pytest.raises(ValueError, match="max_queries"):
        PACK.prepare_pack(tmp_path / "never-created", max_queries=0)
