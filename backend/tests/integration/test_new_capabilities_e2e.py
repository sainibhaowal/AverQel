"""End-to-end isolated integration tests for Quiet Hours, Agent Skills, System Workflows, and Desktop Bridge."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.dependencies import AuthContext, create_access_token
from app.automations.models.automation import Automation
from app.automations.services.system_workflows import provision_system_workflows_for_server
from app.core.config import get_settings
from app.desktop_bridge.services.hub import bridge_hub
from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.notifications.models.user_notification import UserNotification
from app.skills.parser import parse_skill_markdown


def _login_headers(
    client: TestClient, email: str, password: str = "StrongPass123!"
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code in {200, 201}, reg.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_quiet_hours_preferences_persist_and_validate(client: TestClient) -> None:
    headers = _login_headers(client, f"quiet-{uuid.uuid4().hex[:8]}@example.com")

    initial = client.get("/api/v1/notifications/preferences", headers=headers)
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert body["quiet_hours_enabled"] is True
    assert body["quiet_hours_start"] == 22
    assert body["quiet_hours_end"] == 8
    assert body["quiet_hours_urgent_breakthrough"] is True
    assert "quiet_hours_status" in body

    updated = client.put(
        "/api/v1/notifications/preferences",
        headers=headers,
        json={
            "timezone": "Europe/Berlin",
            "quiet_hours_start": 23,
            "quiet_hours_end": 7,
            "quiet_hours_urgent_breakthrough": False,
        },
    )
    assert updated.status_code == 200, updated.text
    saved = updated.json()
    assert saved["timezone"] == "Europe/Berlin"
    assert saved["quiet_hours_start"] == 23
    assert saved["quiet_hours_end"] == 7
    assert saved["quiet_hours_urgent_breakthrough"] is False

    invalid = client.put(
        "/api/v1/notifications/preferences",
        headers=headers,
        json={"quiet_hours_start": 7},
    )
    assert invalid.status_code == 422


def test_agent_skills_full_lifecycle_and_github_install(client: TestClient) -> None:
    headers = _login_headers(client, f"skills-{uuid.uuid4().hex[:8]}@example.com")

    listing = client.get("/api/v1/skills", headers=headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 8
    assert listing.json()["enabled_count"] == 8

    # Disable built-in skill
    toggled = client.patch("/api/v1/skills/create-pdf", headers=headers, json={"enabled": False})
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["enabled"] is False

    # Built-in cannot be deleted
    blocked_delete = client.delete("/api/v1/skills/create-pdf", headers=headers)
    assert blocked_delete.status_code == 400

    # Create custom skill
    created = client.post(
        "/api/v1/skills",
        headers=headers,
        json={
            "name": "Daily Standup Note",
            "description": "Format yesterday, today, and blockers.",
            "category": "productivity",
            "body": "# Daily Standup\n\n- Yesterday\n- Today\n- Blockers\n",
        },
    )
    assert created.status_code == 201, created.text
    custom_slug = created.json()["slug"]
    assert custom_slug == "daily-standup-note"

    # Install GitHub skill (mocked network fetch inside isolated container)
    remote_skill = parse_skill_markdown(
        "---\nname: Release Checklist\ndescription: Verify release readiness.\ncategory: engineering\n---\n\n# Release Checklist\n\n1. Run tests.\n",
        fallback_slug="release-checklist",
    )
    with patch(
        "app.skills.api.router.fetch_and_parse_github_skill",
        new=AsyncMock(
            return_value=(
                "https://raw.githubusercontent.com/averqel/skills/main/release-checklist/SKILL.md",
                remote_skill,
            )
        ),
    ):
        installed = client.post(
            "/api/v1/skills/install-github",
            headers=headers,
            json={"url": "https://github.com/averqel/skills/blob/main/release-checklist/SKILL.md"},
        )
    assert installed.status_code == 201, installed.text
    assert installed.json()["source"] == "github"
    assert installed.json()["slug"] == "release-checklist"

    # Delete custom & GitHub skills cleanly
    assert client.delete(f"/api/v1/skills/{custom_slug}", headers=headers).status_code == 204
    assert client.delete("/api/v1/skills/release-checklist", headers=headers).status_code == 204


def test_system_workflows_provision_idempotently_in_postgres(
    client: TestClient,
    db_session,
) -> None:
    headers = _login_headers(client, f"wf-{uuid.uuid4().hex[:8]}@example.com")
    me = client.get("/api/v1/auth/profile", headers=headers)
    assert me.status_code == 200, me.text
    user_id = uuid.UUID(me.json()["user_id"])
    tenant_id = uuid.UUID(me.json()["tenant_id"])

    created_mail = provision_system_workflows_for_server(
        db_session,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_slug="composio_gmail",
        server_name="Gmail",
    )
    assert created_mail == ["inbox_triage_morning"]

    created_cal = provision_system_workflows_for_server(
        db_session,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_slug="composio_googlecalendar",
        server_name="Google Calendar",
    )
    assert created_cal == ["meeting_briefing_morning"]

    # Reconnecting Gmail must NOT recreate existing workflow
    again = provision_system_workflows_for_server(
        db_session,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_slug="composio_gmail",
        server_name="Gmail",
    )
    assert again == []

    set_db_tenant_context(db_session, tenant_id)
    set_db_user_context(db_session, user_id)
    automations = (
        db_session.execute(
            select(Automation).where(
                Automation.tenant_id == tenant_id,
                Automation.user_id == user_id,
            )
        )
        .scalars()
        .all()
    )
    assert len(automations) == 2

    # Soft-deleting must prevent resurrection on reconnect
    for row in automations:
        if row.metadata_json.get("system_workflow_key") == "inbox_triage_morning":
            row.status = "deleted"
    db_session.commit()

    after_delete = provision_system_workflows_for_server(
        db_session,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_slug="composio_gmail",
        server_name="Gmail",
    )
    assert after_delete == []

    set_db_tenant_context(db_session, tenant_id)
    set_db_user_context(db_session, user_id)
    notifs = (
        db_session.execute(
            select(UserNotification).where(
                UserNotification.tenant_id == tenant_id,
                UserNotification.recipient_user_id == user_id,
                UserNotification.event_type == "system_workflow_provisioned",
            )
        )
        .scalars()
        .all()
    )
    assert len(notifs) == 2


def test_desktop_bridge_websocket_auth_and_status(client: TestClient) -> None:
    headers = _login_headers(client, f"bridge-{uuid.uuid4().hex[:8]}@example.com")
    me = client.get("/api/v1/auth/profile", headers=headers)
    assert me.status_code == 200, me.text
    token = headers["Authorization"].split(" ", 1)[1]

    # Initially offline
    offline = client.get("/api/v1/desktop-bridge/status", headers=headers)
    assert offline.status_code == 200, offline.text
    assert offline.json()["connected"] is False

    # Invalid token closes with 4401
    with client.websocket_connect("/api/v1/desktop-bridge/ws") as bad_ws:
        bad_ws.send_json({"type": "bridge.hello", "token": "not-a-valid-token"})
        msg = bad_ws.receive()
        assert msg["type"] == "websocket.close"
        assert msg["code"] == 4401

    # Valid authenticated handshake registers device and cleans up on disconnect
    with client.websocket_connect("/api/v1/desktop-bridge/ws") as ws:
        ws.send_json(
            {
                "type": "bridge.hello",
                "token": token,
                "capabilities": {"fs_read": True, "clipboard": False},
            }
        )
        ready = ws.receive_json()
        assert ready["type"] == "bridge.ready"
        assert ready["connection_id"]

        online = client.get("/api/v1/desktop-bridge/status", headers=headers)
        assert online.status_code == 200
        assert online.json()["connected"] is True
        assert online.json()["capabilities"]["fs_read"] is True

    after_close = client.get("/api/v1/desktop-bridge/status", headers=headers)
    assert after_close.status_code == 200
    assert after_close.json()["connected"] is False

    # Keep unused imports referenced for explicit sanity checks if needed
    assert callable(AuthContext) and callable(create_access_token) and get_settings() and bridge_hub
