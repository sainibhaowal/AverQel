"""Score reviewed Query evaluation records against a labeled JSONL case set.

Each result line must contain case_id, answer, citations, latency_ms, and may
include prompt_tokens, completion_tokens, and reviewer_citation_support.
The support field is human reviewed (true/false/null); text matching alone is
not treated as proof that a citation supports a claim.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPOSITORY_ROOT / "backend"
BENCHMARKS_ROOT = REPOSITORY_ROOT / "benchmarks"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(BENCHMARKS_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_ROOT))

percentile = importlib.import_module("averqel_benchmarks.retrieval_metrics").percentile


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold()).strip()


def score_cases(
    cases: list[dict[str, Any]],
    results: list[dict[str, Any]],
    *,
    input_cost_per_million: float,
    output_cost_per_million: float,
) -> dict[str, Any]:
    case_ids = [str(item.get("id", "")) for item in cases]
    result_ids = [str(item.get("case_id", "")) for item in results]
    if any(not item_id for item_id in case_ids + result_ids):
        raise ValueError("Every case and result must have a non-empty ID")
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Evaluation case IDs must be unique")
    if len(result_ids) != len(set(result_ids)):
        raise ValueError("Evaluation result case_id values must be unique")
    unknown_result_ids = set(result_ids) - set(case_ids)
    if unknown_result_ids:
        raise ValueError("Evaluation results contain case IDs absent from the case set")
    if input_cost_per_million < 0 or output_cost_per_million < 0:
        raise ValueError("Model token prices cannot be negative")
    by_id = {str(item["case_id"]): item for item in results}
    scored: list[dict[str, Any]] = []
    for case in cases:
        case_id = str(case["id"])
        if not case.get("category") or case.get("expected_access") not in {
            "allow",
            "deny",
        }:
            raise ValueError(
                f"Case {case_id} must have category and expected_access allow|deny"
            )
        facts = case.get("expected_answer_facts", [])
        gold_sources_raw = case.get("gold_sources", [])
        if not isinstance(facts, list) or not isinstance(gold_sources_raw, list):
            raise ValueError(f"Case {case_id} has invalid answer facts or gold_sources")
        result = by_id.get(case_id)
        if result is None:
            scored.append({"case_id": case_id, "status": "missing_result"})
            continue
        if not isinstance(result.get("answer", ""), str):
            raise ValueError(f"Result {case_id} answer must be a string")
        answer = _normalize(str(result.get("answer", "")))
        facts = [str(value) for value in facts]
        hits = [fact for fact in facts if _normalize(fact) in answer]
        citations = result.get("citations", [])
        if not isinstance(citations, list):
            raise ValueError(f"Result {case_id} citations must be a list")
        cited_sources = {
            str(item.get("source_id"))
            for item in citations
            if isinstance(item, dict) and item.get("source_id") is not None
        }
        gold_sources = {str(value) for value in gold_sources_raw}
        prompt_tokens = max(0, int(result.get("prompt_tokens", 0) or 0))
        completion_tokens = max(0, int(result.get("completion_tokens", 0) or 0))
        latency_ms = float(result.get("latency_ms", 0) or 0)
        if latency_ms < 0:
            raise ValueError(f"Result {case_id} latency_ms cannot be negative")
        cost = (
            prompt_tokens * input_cost_per_million
            + completion_tokens * output_cost_per_million
        ) / 1_000_000
        reviewer_support = result.get("reviewer_citation_support")
        reviewer_answer = result.get("reviewer_answer_correct")
        access_reviewed = result.get("reviewer_access_result")
        if access_reviewed not in {None, "allow", "deny"}:
            raise ValueError(
                f"Result {case_id} reviewer_access_result must be allow|deny|null"
            )
        if reviewer_support not in {None, True, False} or reviewer_answer not in {
            None,
            True,
            False,
        }:
            raise ValueError(
                f"Result {case_id} reviewer labels must be true, false, or null"
            )
        cited_relevant_sources = cited_sources & gold_sources
        scored.append(
            {
                "case_id": case_id,
                "category": case["category"],
                "status": "scored",
                "expected_fact_count": len(facts),
                "matched_fact_count": len(hits),
                "fact_recall_proxy": len(hits) / len(facts) if facts else None,
                "answer_fact_check_complete": len(facts) > 0,
                "citation_source_coverage": (
                    len(cited_relevant_sources) / len(gold_sources)
                    if gold_sources
                    else None
                ),
                "citation_precision_proxy": (
                    len(cited_relevant_sources) / len(cited_sources)
                    if cited_sources
                    else None
                ),
                "reviewer_citation_support": reviewer_support,
                "reviewer_answer_correct": reviewer_answer,
                "citation_count": len(citations),
                "cited_source_count": len(cited_sources),
                "access_expectation": case["expected_access"],
                "access_reviewed": access_reviewed,
                "access_review_violation": (
                    access_reviewed != case["expected_access"]
                    if access_reviewed is not None
                    else None
                ),
                "latency_ms": latency_ms,
                "estimated_model_cost_usd": cost,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            }
        )
    completed = [item for item in scored if item.get("status") == "scored"]
    latencies = sorted(float(item["latency_ms"]) for item in completed)
    reviewer_citation_labels = [
        item["reviewer_citation_support"]
        for item in completed
        if item.get("reviewer_citation_support") is not None
    ]
    reviewer_answer_labels = [
        item["reviewer_answer_correct"]
        for item in completed
        if item.get("reviewer_answer_correct") is not None
    ]
    access_reviews = [
        item for item in completed if item.get("access_reviewed") is not None
    ]
    fact_scores = [
        item["fact_recall_proxy"]
        for item in completed
        if item["fact_recall_proxy"] is not None
    ]
    citation_recalls = [
        item["citation_source_coverage"]
        for item in completed
        if item["citation_source_coverage"] is not None
    ]
    citation_precisions = [
        item["citation_precision_proxy"]
        for item in completed
        if item["citation_precision_proxy"] is not None
    ]
    return {
        "case_count": len(cases),
        "scored_count": len(completed),
        "missing_count": len(cases) - len(completed),
        "mean_latency_ms": sum(latencies) / len(latencies) if latencies else None,
        "p95_latency_ms": (percentile(latencies, 95)),
        "estimated_model_cost_usd": sum(
            float(item["estimated_model_cost_usd"]) for item in completed
        ),
        "answer_fact_recall_proxy_macro": (
            sum(float(value) for value in fact_scores) / len(fact_scores)
            if fact_scores
            else None
        ),
        "citation_source_recall_macro": (
            sum(float(value) for value in citation_recalls) / len(citation_recalls)
            if citation_recalls
            else None
        ),
        "citation_precision_proxy_macro": (
            sum(float(value) for value in citation_precisions)
            / len(citation_precisions)
            if citation_precisions
            else None
        ),
        "reviewed_answer_accuracy": (
            sum(bool(value) for value in reviewer_answer_labels)
            / len(reviewer_answer_labels)
            if reviewer_answer_labels
            else None
        ),
        "reviewed_citation_support_rate": (
            sum(bool(value) for value in reviewer_citation_labels)
            / len(reviewer_citation_labels)
            if reviewer_citation_labels
            else None
        ),
        "access_review_count": len(access_reviews),
        "access_review_violations": sum(
            bool(item["access_review_violation"]) for item in access_reviews
        ),
        "access_review_violation_rate": (
            sum(bool(item["access_review_violation"]) for item in access_reviews)
            / len(access_reviews)
            if access_reviews
            else None
        ),
        "items": scored,
        "limitations": [
            "Expected-fact substring matching and citation-source coverage are proxies, not semantic answer validation.",
            "Use reviewer_answer_correct and reviewer_citation_support labels for human-reviewed answer and citation quality.",
            "Citation support and access outcomes require reviewer labels.",
            "Local CPU inference cost is reported as zero only when token pricing is configured as zero; compute cost is not measured.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "results", type=Path, help="JSONL results from a reviewed Query run"
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=BENCHMARKS_ROOT / "fixtures/query/synthetic_cases.jsonl",
    )
    parser.add_argument("--input-cost-per-million", type=float, required=True)
    parser.add_argument("--output-cost-per-million", type=float, required=True)
    args = parser.parse_args()
    cases = [
        json.loads(line) for line in args.cases.read_text().splitlines() if line.strip()
    ]
    results = [
        json.loads(line)
        for line in args.results.read_text().splitlines()
        if line.strip()
    ]
    print(
        json.dumps(
            score_cases(
                cases,
                results,
                input_cost_per_million=args.input_cost_per_million,
                output_cost_per_million=args.output_cost_per_million,
            ),
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
