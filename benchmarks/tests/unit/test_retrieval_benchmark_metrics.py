from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

BENCHMARKS_ROOT = Path(__file__).resolve().parents[2]
METRICS_SPEC = importlib.util.spec_from_file_location(
    "retrieval_metrics", BENCHMARKS_ROOT / "averqel_benchmarks" / "retrieval_metrics.py"
)
assert METRICS_SPEC is not None and METRICS_SPEC.loader is not None
METRICS = importlib.util.module_from_spec(METRICS_SPEC)
METRICS_SPEC.loader.exec_module(METRICS)
BM25Index = METRICS.BM25Index
percentile = METRICS.percentile
reciprocal_rank_fusion = METRICS.reciprocal_rank_fusion
score_ranking = METRICS.score_ranking
tokenize = METRICS.tokenize

pytestmark = pytest.mark.unit_no_db


def test_ranking_metrics_match_expected_binary_and_graded_values() -> None:
    metrics = score_ranking(
        ["irrelevant", "relevant-a", "relevant-b"],
        {"relevant-a": 2, "relevant-b": 1},
        cutoffs=(1, 2, 3),
    )

    assert metrics["reciprocal_rank"] == 0.5
    assert metrics["average_precision"] == pytest.approx((0.5 + 2 / 3) / 2)
    assert metrics["recall@1"] == 0
    assert metrics["recall@2"] == 0.5
    assert metrics["ndcg@3"] < 1


def test_metrics_handle_empty_judgments_without_claiming_recall() -> None:
    metrics = score_ranking(["doc-a"], {}, cutoffs=(1, 10))
    assert metrics["reciprocal_rank"] == 0
    assert metrics["recall@10"] is None
    assert metrics["ndcg@10"] is None


def test_bm25_tokenizes_unicode_and_ranks_matching_passage() -> None:
    assert "überprüfung" in tokenize("Überprüfung des Dokuments")
    index = BM25Index(["No match here", "Die Überprüfung dauert 30 Tage."])
    scores = index.score("Überprüfung 30 Tage")
    assert scores[1] > scores[0]


def test_rrf_is_deterministic_for_equal_scores_and_rejects_bad_k() -> None:
    ranking = reciprocal_rank_fusion(["b", "a"], ["a", "b"])
    assert ranking == sorted(ranking, key=lambda item: (-item[1], item[0]))
    with pytest.raises(ValueError, match="positive"):
        reciprocal_rank_fusion(["a"], k=0)


def test_percentile_interpolates_and_validates() -> None:
    assert percentile([0, 100], 95) == pytest.approx(95)
    assert percentile([], 95) is None
    with pytest.raises(ValueError, match="between"):
        percentile([1], 101)


SCRIPT = BENCHMARKS_ROOT / "scripts" / "run_query_retrieval_benchmark.py"
SPEC = importlib.util.spec_from_file_location("query_retrieval_benchmark", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
BENCHMARK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BENCHMARK)


def test_benchmark_pack_validation_rejects_qrel_reference_leaks() -> None:
    with pytest.raises(ValueError, match="missing corpus"):
        BENCHMARK._validate_pack(
            {"schema_version": 1},
            [{"id": "doc", "text": "passage"}],
            [{"id": "query", "text": "question"}],
            [{"query_id": "query", "corpus_id": "outside", "relevance": 1}],
        )


def test_benchmark_pack_validation_rejects_duplicate_judgments() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        BENCHMARK._validate_pack(
            {"schema_version": 1},
            [{"id": "doc", "text": "passage"}],
            [{"id": "query", "text": "question"}],
            [
                {"query_id": "query", "corpus_id": "doc", "relevance": 1},
                {"query_id": "query", "corpus_id": "doc", "relevance": 1},
            ],
        )


def test_document_chunk_scores_are_aggregated_without_duplicate_documents() -> None:
    ranked = BENCHMARK._ranked_document_scores(
        ["doc-a::chunk:0", "doc-a::chunk:1", "doc-b::chunk:0"],
        __import__("numpy").asarray([0.3, 0.8, 0.5]),
    )
    assert ranked == [("doc-a", 0.8), ("doc-b", 0.5)]
