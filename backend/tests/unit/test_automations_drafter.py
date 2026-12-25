"""Unit tests for plain-English automation drafting and chat tool safety."""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import MagicMock, patch

import pytest

from app.auth.dependencies import AuthContext
from app.automations.services.drafter import draft_automation_from_text
from app.deepspace.services.tools.tool_registry import (
    _ARGUMENT_MODELS,
    _TOOL_MODES,
)
from app.workspace.agent_tools import (
    WORKSPACE_TOOL_DEFINITIONS,
    WORKSPACE_TOOL_NAMES,
    execute_workspace_tool,
)

pytestmark = pytest.mark.unit_no_db


def test_draft_gmail_event_with_sender_filter_and_catalog_match() -> None:
    catalog = [
        {
            "slug": "GMAIL_NEW_GMAIL_MESSAGE",
            "name": "New Gmail Message",
            "toolkit": {"slug": "gmail", "name": "Gmail"},
        }
    ]
    accounts = [
        {
            "connected_account_id": "acct-gmail-1",
            "toolkit_slug": "gmail",
            "status": "ACTIVE",
        }
    ]
    result = draft_automation_from_text(
        "Every time I get an email from boss@acme.com, summarize it in DeepSpace",
        timezone="Europe/Paris",
        trigger_catalog=catalog,
        connected_accounts=accounts,
    )
    draft = result["draft"]
    assert draft["trigger_kind"] == "event"
    assert draft["trigger_slug"] == "GMAIL_NEW_GMAIL_MESSAGE"
    assert draft["connected_account_id"] == "acct-gmail-1"
    assert draft["target_product"] == "deepspace"
    assert draft["timezone"] == "Europe/Paris"
    assert draft["event_filter"] == {
        "match": "all",
        "rules": [
            {
                "field": "sender",
                "operator": "contains",
                "value": "boss@acme.com",
            }
        ],
    }
    assert result["needs_confirmation"] is True
    assert result["matched_trigger"] == catalog[0]
    assert result["matched_account"] == accounts[0]


def test_draft_github_commit_with_repo_filter() -> None:
    result = draft_automation_from_text(
        "When a new github commit is pushed to repo acme/web, write a changelog summary",
    )
    draft = result["draft"]
    assert draft["trigger_kind"] == "event"
    assert draft["trigger_slug"] == "GITHUB_COMMIT_EVENT"
    assert draft["event_filter"]["rules"] == [
        {"field": "repository", "operator": "contains", "value": "acme/web"}
    ]
    assert result["needs_confirmation"] is True
    assert any("No connected 'github' account" in w for w in result["warnings"])


def test_draft_calendar_change_offline_returns_warnings() -> None:
    result = draft_automation_from_text(
        "Whenever there is a calendar change, brief me in Aevora",
    )
    draft = result["draft"]
    assert draft["trigger_kind"] == "event"
    assert draft["trigger_slug"] == "GOOGLECALENDAR_GOOGLE_CALENDAR_EVENT_CHANGE"
    assert draft["target_product"] == "aevora"
    assert result["needs_confirmation"] is True
    assert len(result["warnings"]) >= 2


def test_draft_time_schedules() -> None:
    daily = draft_automation_from_text("Every day at 8:30 am, check overdue tasks in Query")
    assert daily["draft"]["trigger_kind"] == "time"
    assert daily["draft"]["cadence"] == "daily"
    assert daily["draft"]["run_time"] == "08:30"
    assert daily["draft"]["target_product"] == "query"
    assert daily["needs_confirmation"] is False

    weekly = draft_automation_from_text("Every Monday at 14:00, summarize open PRs")
    assert weekly["draft"]["trigger_kind"] == "time"
    assert weekly["draft"]["cadence"] == "weekly"
    assert weekly["draft"]["weekday"] == 0
    assert weekly["draft"]["run_time"] == "14:00"

    interval = draft_automation_from_text("Every 15 minutes, check status updates")
    assert interval["draft"]["trigger_kind"] == "time"
    assert interval["draft"]["cadence"] == "interval"
    assert interval["draft"]["interval_seconds"] == 900

    hourly = draft_automation_from_text("Hourly digest of recent notes")
    assert hourly["draft"]["trigger_kind"] == "time"
    assert hourly["draft"]["cadence"] == "hourly"


def test_draft_rejects_empty_text() -> None:
    with pytest.raises(ValueError, match="plain English"):
        draft_automation_from_text("   ")


def test_workspace_automations_tool_registered() -> None:
    assert "workspace_automations" in WORKSPACE_TOOL_NAMES
    assert "workspace_automations" in _ARGUMENT_MODELS
    assert _TOOL_MODES["workspace_automations"] == "write"
    definition = next(
        item
        for item in WORKSPACE_TOOL_DEFINITIONS
        if item["function"]["name"] == "workspace_automations"
    )
    ops = definition["function"]["parameters"]["properties"]["operation"]["enum"]
    for required_op in (
        "list",
        "get",
        "draft",
        "create",
        "confirm",
        "pause",
        "resume",
        "delete",
        "runs",
    ):
        assert required_op in ops


def test_workspace_automations_confirm_requires_explicit_user_confirmation() -> None:
    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset({"user"}),
        permissions=frozenset({"user"}),
        token_id="test",
    )
    db = MagicMock()
    with pytest.raises(ValueError, match="user_confirmed=true"):
        asyncio.run(
            execute_workspace_tool(
                db=db,
                auth=auth,
                tool_name="workspace_automations",
                arguments={
                    "operation": "confirm",
                    "automation_id": str(uuid.uuid4()),
                    "user_confirmed": False,
                },
            )
        )


def test_workspace_automations_draft_uses_shared_drafter_without_creating() -> None:
    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset({"user"}),
        permissions=frozenset({"user"}),
        token_id="test",
    )
    db = MagicMock()
    fake_svc = MagicMock()
    fake_svc.composio.list_trigger_types.return_value = {"items": []}
    fake_svc.composio.list_connected_accounts.return_value = {"items": []}

    with patch("app.automations.services.service.AutomationService", return_value=fake_svc):
        result = asyncio.run(
            execute_workspace_tool(
                db=db,
                auth=auth,
                tool_name="workspace_automations",
                arguments={
                    "operation": "draft",
                    "natural_language": "When I get a new email from ceo@example.com, summarize it in DeepSpace",
                },
            )
        )

    assert result["needs_confirmation"] is True
    assert result["draft"]["trigger_kind"] == "event"
    assert result["draft"]["event_filter"]["rules"][0]["value"] == "ceo@example.com"
    fake_svc.create_automation.assert_not_called()
    fake_svc.confirm_automation.assert_not_called()
