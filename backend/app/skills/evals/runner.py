"""Offline evaluation runner for skill retrieval, loop guard, timings, and budget caps."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.deepspace.services.runtime.cost_budget import CostBudgetPolicy, evaluate_budget
from app.deepspace.services.runtime.loop_guard import ToolLoopGuard
from app.deepspace.services.runtime.turn_timings import TurnTimer
from app.skills.builtin import load_builtin_skills
from app.skills.evals.cases import SKILL_RETRIEVAL_CASES, SkillEvalCase
from app.skills.services.retriever import retrieve_relevant_skills


@dataclass(frozen=True)
class EvalResult:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class EvalReport:
    results: tuple[EvalResult, ...]
    total_ms: float

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def total_count(self) -> int:
        return len(self.results)

    @property
    def pass_rate(self) -> float:
        return self.passed_count / self.total_count if self.total_count else 1.0


def run_all_evals(
    skill_cases: Sequence[SkillEvalCase] = SKILL_RETRIEVAL_CASES,
) -> EvalReport:
    """Execute deterministic zero-cost agent eval checks in memory."""
    timer = TurnTimer()
    results: list[EvalResult] = []
    builtins = load_builtin_skills()

    with timer.phase("skill_retrieval"):
        for case in skill_cases:
            matches = retrieve_relevant_skills(builtins, case.query, top_k=3)
            actual = matches[0].skill.slug if matches else None
            ok = actual == case.expected_top_slug
            results.append(
                EvalResult(
                    name=f"skill:{case.name}",
                    passed=ok,
                    detail=f"expected={case.expected_top_slug} actual={actual}",
                )
            )

    with timer.phase("loop_guard"):
        guard = ToolLoopGuard()
        for _ in range(3):
            guard.record_result(
                "web_search",
                {"q": "x"},
                None,
                is_read_only=True,
                failed=True,
            )
        decision = guard.check_before_call("web_search", {"q": "x"}, is_read_only=True)
        results.append(
            EvalResult(
                name="loop_guard:blocks_after_3_identical_failures",
                passed=decision.action == "block",
                detail=f"action={decision.action}",
            )
        )

    with timer.phase("cost_budget"):
        policy = CostBudgetPolicy(max_usd=1.0, warning_ratio=0.8)
        warn = evaluate_budget(0.85, policy)
        over = evaluate_budget(1.05, policy)
        results.append(
            EvalResult(
                name="cost_budget:warning_and_exceeded",
                passed=warn.status == "warning" and over.status == "exceeded",
                detail=f"warn={warn.status} over={over.status}",
            )
        )

    return EvalReport(results=tuple(results), total_ms=timer.total_ms())
