"""Unit tests for DeepSpace ToolLoopGuard, stall detection, and read-only caching."""

from __future__ import annotations

import pytest

from app.deepspace.services.runtime import (
    DeepSpaceToolPolicy,
    ToolLoopGuard,
    ToolLoopGuardRegistry,
    is_tool_failure,
    tool_call_key,
)

pytestmark = pytest.mark.unit_no_db


def test_tool_call_key_is_order_independent() -> None:
    k1 = tool_call_key("web_search", {"q": "averqel", "limit": 5})
    k2 = tool_call_key("web_search", {"limit": 5, "q": "averqel"})
    assert k1 == k2
    assert k1 != tool_call_key("web_search", {"q": "other", "limit": 5})


def test_is_tool_failure_detects_error_shapes() -> None:
    assert is_tool_failure({"ok": False}) is True
    assert is_tool_failure({"error": "timeout"}) is True
    assert is_tool_failure({"status": "failed"}) is True
    assert is_tool_failure({"status_code": 502}) is True
    assert is_tool_failure({"status": "ok", "items": []}) is False
    assert is_tool_failure({"error": ""}) is False


def test_identical_failures_warn_then_block() -> None:
    guard = ToolLoopGuard(warn_identical_failures=2, stop_identical_failures=3)
    args = {"url": "https://example.com/missing"}

    assert guard.check_before_call("url_read", args).action == "allow"
    guard.record_result("url_read", args, {"error": "404"})
    guard.record_result("url_read", args, {"error": "404"})

    warn = guard.check_before_call("url_read", args)
    assert warn.action == "warn"
    assert warn.stall_signal == "identical_failure"

    guard.record_result("url_read", args, {"error": "404"})
    block = guard.check_before_call("url_read", args)
    assert block.blocked is True
    assert block.stall_signal == "identical_failure"


def test_same_tool_failure_streak_blocks_and_resets_on_success() -> None:
    guard = ToolLoopGuard(
        warn_identical_failures=10,
        stop_identical_failures=10,
        warn_same_tool_failures=2,
        stop_same_tool_failures=3,
    )

    guard.record_result("web_search", {"q": "a"}, {"status": "error"})
    guard.record_result("web_search", {"q": "b"}, {"status": "error"})
    warn = guard.check_before_call("web_search", {"q": "c"})
    assert warn.action == "warn"
    assert warn.stall_signal == "same_tool_failure"

    guard.record_result("web_search", {"q": "c"}, {"status": "error"})
    block = guard.check_before_call("web_search", {"q": "d"})
    assert block.blocked is True
    assert block.stall_signal == "same_tool_failure"

    # A single success clears the failure streak.
    guard.record_result("web_search", {"q": "ok"}, {"status": "ok", "results": []})
    assert guard.check_before_call("web_search", {"q": "next"}).action == "allow"


def test_repeated_read_only_call_returns_deep_copied_cache() -> None:
    guard = ToolLoopGuard()
    args = {"query": "quarterly revenue"}
    original = {"status": "ok", "rows": [1, 2, 3]}

    guard.record_result("find", args, original, is_read_only=True)
    decision = guard.check_before_call("find", args, is_read_only=True)
    assert decision.reused_cache is True
    assert decision.stall_signal == "cached_read"
    assert decision.cached_result is not None
    assert decision.cached_result["rows"] == [1, 2, 3]
    # Mutating returned cache must not corrupt stored entry.
    decision.cached_result["rows"].append(99)
    second = guard.check_before_call("find", args, is_read_only=True)
    assert second.cached_result is not None
    assert second.cached_result["rows"] == [1, 2, 3]


def test_repeated_write_call_warns_then_blocks() -> None:
    guard = ToolLoopGuard(warn_repeats=2, stop_repeats=3)
    args = {"target": "notes", "content": "hello"}

    guard.record_result("write", args, {"ok": True}, is_read_only=False)
    guard.record_result("write", args, {"ok": True}, is_read_only=False)
    assert guard.check_before_call("write", args, is_read_only=False).action == "warn"

    guard.record_result("write", args, {"ok": True}, is_read_only=False)
    block = guard.check_before_call("write", args, is_read_only=False)
    assert block.blocked is True
    assert block.stall_signal == "repeated_call"


def test_policy_is_read_only_handles_todo_write_operations() -> None:
    policy = DeepSpaceToolPolicy()
    assert policy.is_read_only("web_search") is True
    assert policy.is_read_only("find") is True
    assert policy.is_read_only("todo_write", {"operation": "read"}) is True
    assert policy.is_read_only("todo_write", {"operation": "write"}) is False
    assert policy.is_read_only("write") is False


def test_registry_evicts_oldest_run_beyond_lru_cap() -> None:
    registry = ToolLoopGuardRegistry(max_runs=2)
    g1 = registry.get("t1:u1:r1")
    registry.get("t1:u1:r2")
    assert len(registry) == 2
    registry.get("t1:u1:r3")
    assert len(registry) == 2
    # r1 was evicted, so fetching it returns a fresh instance.
    assert registry.get("t1:u1:r1") is not g1
