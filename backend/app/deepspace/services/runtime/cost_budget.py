"""Lightweight LLM token/cost budget guard with soft-warning and hard-stop states."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

BudgetStatus = Literal["ok", "warning", "exceeded"]


@dataclass(frozen=True)
class CostBudgetPolicy:
    max_usd: float
    warning_ratio: float = 0.80


@dataclass(frozen=True)
class BudgetEvaluation:
    status: BudgetStatus
    spent_usd: float
    max_usd: float
    utilization: float
    remaining_usd: float
    message: str | None = None


def estimate_token_cost_usd(
    *,
    input_tokens: int,
    output_tokens: int,
    input_price_per_1m_usd: float = 2.50,
    output_price_per_1m_usd: float = 10.00,
) -> float:
    """Estimate USD cost for a turn given token counts and per-1M pricing."""
    inp = max(0, input_tokens)
    out = max(0, output_tokens)
    cost = (inp / 1_000_000.0) * max(0.0, input_price_per_1m_usd) + (out / 1_000_000.0) * max(
        0.0, output_price_per_1m_usd
    )
    return round(cost, 6)


def evaluate_budget(spent_usd: float, policy: CostBudgetPolicy) -> BudgetEvaluation:
    """Classify current spend against the configured budget cap."""
    cap = max(0.0, policy.max_usd)
    spent = max(0.0, spent_usd)
    if cap <= 0.0:
        return BudgetEvaluation(
            status="ok",
            spent_usd=round(spent, 6),
            max_usd=0.0,
            utilization=0.0,
            remaining_usd=0.0,
        )
    utilization = spent / cap
    remaining = max(0.0, cap - spent)
    if utilization >= 1.0:
        return BudgetEvaluation(
            status="exceeded",
            spent_usd=round(spent, 6),
            max_usd=round(cap, 6),
            utilization=round(utilization, 4),
            remaining_usd=0.0,
            message=f"Usage budget reached (${spent:.4f} / ${cap:.4f}).",
        )
    if utilization >= policy.warning_ratio:
        pct = int(round(utilization * 100))
        return BudgetEvaluation(
            status="warning",
            spent_usd=round(spent, 6),
            max_usd=round(cap, 6),
            utilization=round(utilization, 4),
            remaining_usd=round(remaining, 6),
            message=f"Heads up: {pct}% of budget used (${spent:.4f} / ${cap:.4f}).",
        )
    return BudgetEvaluation(
        status="ok",
        spent_usd=round(spent, 6),
        max_usd=round(cap, 6),
        utilization=round(utilization, 4),
        remaining_usd=round(remaining, 6),
    )
