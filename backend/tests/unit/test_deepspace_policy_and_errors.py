"""Regression tests for DeepSpace workspace allowlist and non-canned MCP policy errors."""

from __future__ import annotations

import pathlib

import pytest

from app.deepspace.services.runtime.runtime_policy import DeepSpaceToolPolicy

pytestmark = pytest.mark.unit_no_db

BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[2]

_EXPECTED_WORKSPACE_TOOLS = (
    "workspace_todos",
    "workspace_briefing",
    "workspace_memory",
    "workspace_inbox_calendar",
    "workspace_personas",
    "workspace_pins",
    "workspace_automations",
)


@pytest.mark.parametrize("tool_name", _EXPECTED_WORKSPACE_TOOLS)
def test_deepspace_tool_policy_allows_all_workspace_tools(tool_name: str) -> None:
    policy = DeepSpaceToolPolicy()
    decision = policy.decide(tool_name, {"operation": "list"})
    assert decision.allowed is True, f"{tool_name} must be allowed in DeepSpaceToolPolicy"
    assert decision.mode == "write"


def test_chat_service_has_no_hardcoded_mcp_policy_stop_message() -> None:
    chat_service_dir = BACKEND_ROOT / "app" / "deepspace" / "services" / "chat" / "chat_service"
    src = "\n".join(p.read_text() for p in sorted(chat_service_dir.glob("*.py")))
    assert "DeepSpace stopped because the connected action was blocked by the " not in src


def test_looks_like_clarification_request_ignores_full_structured_answers() -> None:
    from app.deepspace.services.chat.chat_service import DeepSpaceChatService

    full_answer = (
        "I can help you with a range of work and productivity tasks. Here's what I can do:\n\n"
        "**Drafting & communication**\n"
        "- Write team messages, emails, announcements, and updates\n"
        "- Draft replies and prepare messages for your review before sending\n\n"
        "What would you like to start with?"
    )
    assert DeepSpaceChatService._looks_like_clarification_request(full_answer) is False

    short_clarification = "Could you clarify which project folder you want me to inspect?"
    assert DeepSpaceChatService._looks_like_clarification_request(short_clarification) is True
