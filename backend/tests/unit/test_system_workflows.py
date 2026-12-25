"""Unit tests for zero-config system workflow provisioning on tool connect."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.automations.services.system_workflows import (
    SYSTEM_WORKFLOW_TEMPLATES,
    matching_system_templates,
    provision_system_workflows_for_server,
    safe_provision_for_server,
)

pytestmark = pytest.mark.unit_no_db


def test_matching_templates_for_mail_calendar_and_unrelated_tools() -> None:
    gmail = matching_system_templates(server_name="Gmail", provider_slug="composio_gmail")
    assert [t.key for t in gmail] == ["inbox_triage_morning"]

    gcal = matching_system_templates(
        server_name="Google Calendar",
        provider_slug="composio_googlecalendar",
    )
    assert [t.key for t in gcal] == ["meeting_briefing_morning"]

    combo = matching_system_templates(
        server_name="Outlook Mail & Calendar",
        provider_slug="composio_outlook",
    )
    assert {t.key for t in combo} == {"inbox_triage_morning", "meeting_briefing_morning"}

    github = matching_system_templates(server_name="GitHub", provider_slug="composio_github")
    assert github == []


def test_templates_are_read_or_draft_only_time_automations() -> None:
    assert len(SYSTEM_WORKFLOW_TEMPLATES) >= 2
    for template in SYSTEM_WORKFLOW_TEMPLATES:
        assert template.cadence == "daily"
        assert template.target_product == "deepspace"
        assert "never" in template.target_prompt.lower()


def test_provision_creates_missing_system_workflow_in_user_timezone() -> None:
    db = MagicMock()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    added: list[object] = []
    db.add.side_effect = added.append
    now = datetime(2026, 6, 1, 5, 0, tzinfo=UTC)  # 07:00 CEST in Europe/Berlin

    with (
        patch(
            "app.automations.services.system_workflows.provisioner.set_db_tenant_context",
        ),
        patch(
            "app.automations.services.system_workflows.provisioner.set_db_user_context",
        ),
        patch(
            "app.automations.services.system_workflows.provisioner._existing_system_workflow_keys",
            return_value=set(),
        ),
        patch(
            "app.automations.services.system_workflows.provisioner._resolve_user_timezone",
            return_value="Europe/Berlin",
        ),
        patch(
            "app.automations.services.system_workflows.provisioner.add_user_notification",
        ) as mock_notify,
    ):
        created = provision_system_workflows_for_server(
            db,
            tenant_id=tenant_id,
            user_id=user_id,
            provider_slug="composio_gmail",
            server_name="Gmail",
            settings=MagicMock(),
            now=now,
        )

    assert created == ["inbox_triage_morning"]
    assert len(added) == 1
    row = added[0]
    assert row.name == "Morning Inbox Triage"  # type: ignore[attr-defined]
    assert row.timezone == "Europe/Berlin"  # type: ignore[attr-defined]
    assert row.run_time == "08:00"  # type: ignore[attr-defined]
    # 08:00 CEST on 2026-06-01 == 06:00 UTC
    assert row.next_run_at == datetime(2026, 6, 1, 6, 0, tzinfo=UTC)  # type: ignore[attr-defined]
    assert row.metadata_json["system_workflow"] is True  # type: ignore[attr-defined]
    assert row.metadata_json["system_workflow_key"] == "inbox_triage_morning"  # type: ignore[attr-defined]
    mock_notify.assert_called_once()
    db.commit.assert_called_once()


def test_provision_skips_when_already_exists_even_if_paused_or_deleted() -> None:
    db = MagicMock()
    with (
        patch("app.automations.services.system_workflows.provisioner.set_db_tenant_context"),
        patch("app.automations.services.system_workflows.provisioner.set_db_user_context"),
        patch(
            "app.automations.services.system_workflows.provisioner._existing_system_workflow_keys",
            return_value={"inbox_triage_morning"},
        ),
        patch(
            "app.automations.services.system_workflows.provisioner.add_user_notification",
        ) as mock_notify,
    ):
        created = provision_system_workflows_for_server(
            db,
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            provider_slug="composio_gmail",
            server_name="Gmail",
        )

    assert created == []
    db.add.assert_not_called()
    mock_notify.assert_not_called()


def test_safe_provision_never_raises_on_db_error_or_bad_server() -> None:
    db = MagicMock()
    assert safe_provision_for_server(db, SimpleNamespace(tenant_id="bad", user_id="bad")) == []

    server = SimpleNamespace(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        provider_slug="composio_gmail",
        name="Gmail",
    )
    with patch(
        "app.automations.services.system_workflows.provisioner.set_db_tenant_context",
        side_effect=RuntimeError("db hiccup"),
    ):
        result = safe_provision_for_server(db, server)
    assert result == []
    db.rollback.assert_called_once()
