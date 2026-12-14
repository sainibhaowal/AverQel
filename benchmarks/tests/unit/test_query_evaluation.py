from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit_no_db

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_query_answers.py"
SPEC = importlib.util.spec_from_file_location("query_evaluation", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_query_evaluation_reports_fact_proxy_cost_latency_and_access_review() -> None:
    report = MODULE.score_cases(
        [
            {
                "id": "case-1",
                "category": "simple_fact",
                "expected_answer_facts": ["30 days"],
                "gold_sources": ["policy"],
                "expected_access": "allow",
            }
        ],
        [
            {
                "case_id": "case-1",
                "answer": "The policy states 30 days.",
                "citations": [{"source_id": "policy"}],
                "latency_ms": 125,
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "reviewer_citation_support": True,
                "reviewer_answer_correct": True,
                "reviewer_access_result": "allow",
            }
        ],
        input_cost_per_million=1,
        output_cost_per_million=2,
    )

    item = report["items"][0]
    assert item["fact_recall_proxy"] == 1
    assert item["citation_source_coverage"] == 1
    assert item["reviewer_citation_support"] is True
    assert item["access_reviewed"] == "allow"
    assert item["latency_ms"] == 125
    assert item["estimated_model_cost_usd"] == 0.00014
    assert item["citation_precision_proxy"] == 1
    assert report["reviewed_answer_accuracy"] == 1
    assert report["reviewed_citation_support_rate"] == 1
    assert report["access_review_violation_rate"] == 0


def test_query_evaluation_detects_access_violations_without_logging_content() -> None:
    report = MODULE.score_cases(
        [
            {
                "id": "restricted",
                "category": "access_restriction",
                "expected_answer_facts": [],
                "gold_sources": [],
                "expected_access": "deny",
            }
        ],
        [
            {
                "case_id": "restricted",
                "answer": "must not appear in report",
                "citations": [{"source_id": "restricted-source"}],
                "reviewer_access_result": "allow",
                "latency_ms": 10,
            }
        ],
        input_cost_per_million=0,
        output_cost_per_million=0,
    )

    assert report["access_review_violations"] == 1
    assert report["access_review_violation_rate"] == 1
    assert "must not appear" not in str(report)


def test_query_evaluation_rejects_duplicate_ids_and_invalid_labels() -> None:
    case = {
        "id": "case-1",
        "category": "simple_fact",
        "expected_answer_facts": ["fact"],
        "gold_sources": [],
        "expected_access": "allow",
    }
    import pytest

    with pytest.raises(ValueError, match="unique"):
        MODULE.score_cases(
            [case],
            [{"case_id": "case-1"}, {"case_id": "case-1"}],
            input_cost_per_million=0,
            output_cost_per_million=0,
        )
    with pytest.raises(ValueError, match=r"allow\|deny"):
        MODULE.score_cases(
            [{**case, "expected_access": "unknown"}],
            [],
            input_cost_per_million=0,
            output_cost_per_million=0,
        )
