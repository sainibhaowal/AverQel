"""OpenCode-aligned granular tool permission rules (allow / ask / deny)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from fnmatch import fnmatch
from typing import Literal, cast

PermissionAction = Literal["allow", "ask", "deny"]


def evaluate_tool_permission(
    tool_name: str,
    target: str | None,
    rules: Iterable[Mapping[str, str]] | None,
    *,
    default_action: PermissionAction = "ask",
) -> PermissionAction:
    """Evaluate pattern-based permission rules (last matching rule wins, like OpenCode)."""
    if not rules:
        return default_action

    normalized_tool = (tool_name or "").strip().lower()
    normalized_target = (target or "").strip()
    decision: PermissionAction = default_action

    for rule in rules:
        rule_tool = str(rule.get("tool") or "*").strip().lower()
        rule_pattern = str(rule.get("pattern") or "*").strip()
        action = str(rule.get("action") or "").strip().lower()
        if action not in {"allow", "ask", "deny"}:
            continue
        if not fnmatch(normalized_tool, rule_tool):
            continue
        if rule_pattern != "*" and not fnmatch(normalized_target, rule_pattern):
            continue
        decision = cast(PermissionAction, action)
    return decision
