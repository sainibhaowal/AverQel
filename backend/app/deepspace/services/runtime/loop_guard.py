"""Per-run tool-loop guardrail and stall detector for DeepSpace agent turns.

Protects agent runs from burning tokens, latency, or external rate limits by:
1. Tracking **identical failing tool calls** (warn, then block).
2. Tracking **same-tool failure streaks** across varied arguments (warn, then block).
3. Tracking **repeated identical calls**:
   - Read-only calls are answered from the run's own in-memory cache instead of
     re-executing or failing.
   - Mutating/interactive calls warn and then block to avoid duplicate side effects.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Literal

LoopGuardAction = Literal["allow", "warn", "reuse_cache", "block"]
StallSignal = Literal[
    "none",
    "identical_failure",
    "same_tool_failure",
    "repeated_call",
    "cached_read",
]

DEFAULT_WARN_IDENTICAL_FAILURES = 2
DEFAULT_STOP_IDENTICAL_FAILURES = 3
DEFAULT_WARN_SAME_TOOL_FAILURES = 3
DEFAULT_STOP_SAME_TOOL_FAILURES = 5
DEFAULT_WARN_REPEATS = 2
DEFAULT_STOP_REPEATS = 3
DEFAULT_MAX_CACHED_RESULTS = 64
DEFAULT_MAX_TRACKED_RUNS = 256

_FAILURE_STATUSES = frozenset({"error", "failed", "timeout", "denied", "blocked"})


@dataclass(frozen=True, slots=True)
class LoopGuardDecision:
    """Decision returned before executing a tool call."""

    action: LoopGuardAction
    stall_signal: StallSignal = "none"
    note: str | None = None
    cached_result: dict[str, Any] | None = None

    @property
    def blocked(self) -> bool:
        return self.action == "block"

    @property
    def reused_cache(self) -> bool:
        return self.action == "reuse_cache"


def tool_call_key(tool_name: str, arguments: dict[str, Any] | None) -> str:
    """Return a deterministic fingerprint for a tool name and JSON arguments."""
    canonical_args = json.dumps(
        arguments or {},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(f"{tool_name}:{canonical_args}".encode()).hexdigest()[:24]
    return f"{tool_name}:{digest}"


def is_tool_failure(result: dict[str, Any] | None) -> bool:
    """Classify whether a tool result dict represents a failure."""
    if not isinstance(result, dict):
        return False
    if result.get("ok") is False:
        return True
    error_val = result.get("error")
    if isinstance(error_val, str) and error_val.strip():
        return True
    if error_val is not None and error_val is not False and error_val != "":
        return True
    status_val = str(result.get("status") or "").strip().lower()
    if status_val in _FAILURE_STATUSES:
        return True
    status_code = result.get("status_code")
    if isinstance(status_code, int) and status_code >= 400:
        return True
    return False


class ToolLoopGuard:
    """Tracks tool call repeats, failures, and read-only caches for one agent run."""

    def __init__(
        self,
        *,
        warn_identical_failures: int = DEFAULT_WARN_IDENTICAL_FAILURES,
        stop_identical_failures: int = DEFAULT_STOP_IDENTICAL_FAILURES,
        warn_same_tool_failures: int = DEFAULT_WARN_SAME_TOOL_FAILURES,
        stop_same_tool_failures: int = DEFAULT_STOP_SAME_TOOL_FAILURES,
        warn_repeats: int = DEFAULT_WARN_REPEATS,
        stop_repeats: int = DEFAULT_STOP_REPEATS,
        max_cached_results: int = DEFAULT_MAX_CACHED_RESULTS,
    ) -> None:
        self.warn_identical_failures = warn_identical_failures
        self.stop_identical_failures = stop_identical_failures
        self.warn_same_tool_failures = warn_same_tool_failures
        self.stop_same_tool_failures = stop_same_tool_failures
        self.warn_repeats = warn_repeats
        self.stop_repeats = stop_repeats
        self.max_cached_results = max_cached_results

        self._call_counts: dict[str, int] = {}
        self._identical_failures: dict[str, int] = {}
        self._tool_failure_streaks: dict[str, int] = {}
        self._read_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def check_before_call(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None,
        *,
        is_read_only: bool = False,
    ) -> LoopGuardDecision:
        """Evaluate whether a tool call should proceed, warn, reuse cache, or be blocked."""
        key = tool_call_key(tool_name, arguments)
        identical_failures = self._identical_failures.get(key, 0)
        tool_failures = self._tool_failure_streaks.get(tool_name, 0)
        prior_calls = self._call_counts.get(key, 0)

        # 1) Block repeated identical failures before hitting external tools again.
        if identical_failures >= self.stop_identical_failures:
            return LoopGuardDecision(
                action="block",
                stall_signal="identical_failure",
                note=(
                    f"Blocked '{tool_name}': this exact call already failed "
                    f"{identical_failures} times in this run. Try different arguments or approach."
                ),
            )

        # 2) Block a runaway failure streak on the same tool even with tweaked args.
        if tool_failures >= self.stop_same_tool_failures:
            return LoopGuardDecision(
                action="block",
                stall_signal="same_tool_failure",
                note=(
                    f"Blocked '{tool_name}': it failed {tool_failures} consecutive times "
                    "in this run. Switch strategies or report the blocker."
                ),
            )

        # 3) Answer repeated identical read-only calls from this run's own cache.
        if is_read_only and key in self._read_cache:
            self._read_cache.move_to_end(key)
            cached = copy.deepcopy(self._read_cache[key])
            cached["_loop_guard_reused_cache"] = True
            return LoopGuardDecision(
                action="reuse_cache",
                stall_signal="cached_read",
                note=f"Returned cached result for repeated read-only call '{tool_name}'.",
                cached_result=cached,
            )

        # 4) Block repeated identical non-read calls past the stop threshold.
        if not is_read_only and prior_calls >= self.stop_repeats:
            return LoopGuardDecision(
                action="block",
                stall_signal="repeated_call",
                note=(
                    f"Blocked '{tool_name}': this exact call was already executed "
                    f"{prior_calls} times in this run."
                ),
            )

        # 5) Emit advisory warnings when approaching any threshold.
        if identical_failures >= self.warn_identical_failures:
            return LoopGuardDecision(
                action="warn",
                stall_signal="identical_failure",
                note=(
                    f"Warning: this exact '{tool_name}' call failed "
                    f"{identical_failures} times already."
                ),
            )
        if tool_failures >= self.warn_same_tool_failures:
            return LoopGuardDecision(
                action="warn",
                stall_signal="same_tool_failure",
                note=(
                    f"Warning: '{tool_name}' failed {tool_failures} consecutive times "
                    "in this run."
                ),
            )
        if not is_read_only and prior_calls >= self.warn_repeats:
            return LoopGuardDecision(
                action="warn",
                stall_signal="repeated_call",
                note=(
                    f"Warning: repeating identical '{tool_name}' call "
                    f"(already called {prior_calls} times)."
                ),
            )

        return LoopGuardDecision(action="allow")

    def record_result(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None,
        result: dict[str, Any] | None,
        *,
        is_read_only: bool = False,
        failed: bool | None = None,
    ) -> None:
        """Update counters and read-only cache after a tool execution completes."""
        key = tool_call_key(tool_name, arguments)
        self._call_counts[key] = self._call_counts.get(key, 0) + 1
        did_fail = is_tool_failure(result) if failed is None else bool(failed)

        if did_fail:
            self._identical_failures[key] = self._identical_failures.get(key, 0) + 1
            self._tool_failure_streaks[tool_name] = self._tool_failure_streaks.get(tool_name, 0) + 1
            return

        # Successful execution resets failure streaks for this tool and caches read-only output.
        self._tool_failure_streaks[tool_name] = 0
        self._identical_failures.pop(key, None)
        if is_read_only and isinstance(result, dict):
            self._read_cache[key] = copy.deepcopy(result)
            self._read_cache.move_to_end(key)
            while len(self._read_cache) > self.max_cached_results:
                self._read_cache.popitem(last=False)

    def snapshot(self) -> dict[str, Any]:
        """Return lightweight telemetry counts for logging or replay traces."""
        return {
            "tracked_calls": len(self._call_counts),
            "total_invocations": sum(self._call_counts.values()),
            "cached_reads": len(self._read_cache),
            "failing_tools": {
                name: count for name, count in self._tool_failure_streaks.items() if count > 0
            },
        }


class ToolLoopGuardRegistry:
    """Bounded LRU registry of per-run ``ToolLoopGuard`` instances keyed by tenant/user/run."""

    def __init__(self, *, max_runs: int = DEFAULT_MAX_TRACKED_RUNS) -> None:
        self._max_runs = max(1, max_runs)
        self._runs: OrderedDict[str, ToolLoopGuard] = OrderedDict()

    def get(self, run_key: str) -> ToolLoopGuard:
        guard = self._runs.get(run_key)
        if guard is None:
            guard = ToolLoopGuard()
            self._runs[run_key] = guard
        else:
            self._runs.move_to_end(run_key)
        while len(self._runs) > self._max_runs:
            self._runs.popitem(last=False)
        return guard

    def clear(self, run_key: str) -> None:
        self._runs.pop(run_key, None)

    def __len__(self) -> int:
        return len(self._runs)
