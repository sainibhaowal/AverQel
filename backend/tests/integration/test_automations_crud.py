"""Integration tests for global automations CRUD and run lifecycle.

These run against a disposable database via ./backend/scripts/test-isolated.sh.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from tests.conftest import SeededUser


def _login(
    client: TestClient,
    *,
    tenant_id: str,
    email: str,
    password: str,
) -> str:
    response = client.post(
        "/api/v1/auth/login",
        headers={"X-Tenant-Id": tenant_id},
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


def _auth_headers(token: str, tenant_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def test_time_automation_crud_and_run_lifecycle(
    client: TestClient,
    settings: Settings,
    seed_user,
) -> None:
    seeded: SeededUser = seed_user(
        "tenant-automation",
        "automation-user@example.com",
        "StrongPass!1234",
        ("user",),
    )
    token = _login(
        client,
        tenant_id=str(seeded.tenant_id),
        email=seeded.email,
        password=seeded.password,
    )
    headers = _auth_headers(token, str(seeded.tenant_id))

    # Create a daily time automation targeting Query.
    create_response = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Daily summary",
            "trigger_kind": "time",
            "cadence": "daily",
            "timezone": "UTC",
            "run_time": "08:00",
            "target_product": "query",
            "target_prompt": "Summarize yesterday's activity.",
        },
    )
    assert create_response.status_code == 201, create_response.text
    automation = create_response.json()
    assert automation["name"] == "Daily summary"
    assert automation["trigger_kind"] == "time"
    assert automation["status"] == "active"
    assert automation["confirmation_state"] == "none"
    assert automation["next_run_at"] is not None
    automation_id = automation["id"]

    # List automations.
    list_response = client.get("/api/v1/automations", headers=headers)
    assert list_response.status_code == 200, list_response.text
    items = list_response.json()["items"]
    assert any(item["id"] == automation_id for item in items)

    # Get the automation.
    get_response = client.get(f"/api/v1/automations/{automation_id}", headers=headers)
    assert get_response.status_code == 200, get_response.text

    # Pause it.
    pause_response = client.post(f"/api/v1/automations/{automation_id}/pause", headers=headers)
    assert pause_response.status_code == 200, pause_response.text
    assert pause_response.json()["status"] == "paused"
    assert pause_response.json()["next_run_at"] is None

    # Resume it.
    resume_response = client.post(f"/api/v1/automations/{automation_id}/resume", headers=headers)
    assert resume_response.status_code == 200, resume_response.text
    assert resume_response.json()["status"] == "active"
    assert resume_response.json()["next_run_at"] is not None

    # Manual run-now (queues a worker task).
    run_response = client.post(
        f"/api/v1/automations/{automation_id}/run",
        headers=headers,
        json={"trigger_source": "manual"},
    )
    assert run_response.status_code == 202, run_response.text
    run = run_response.json()
    assert run["status"] == "queued"
    assert run["trigger_source"] == "manual"
    run_id = run["id"]

    # Get the run.
    get_run_response = client.get(f"/api/v1/automations/runs/{run_id}", headers=headers)
    assert get_run_response.status_code == 200, get_run_response.text
    assert get_run_response.json()["id"] == run_id

    # List runs for the automation.
    runs_response = client.get(f"/api/v1/automations/{automation_id}/runs", headers=headers)
    assert runs_response.status_code == 200, runs_response.text
    assert any(item["id"] == run_id for item in runs_response.json()["items"])


def test_event_automation_starts_pending_confirmation(
    client: TestClient,
    settings: Settings,
    seed_user,
) -> None:
    seeded: SeededUser = seed_user(
        "tenant-automation-event",
        "event-user@example.com",
        "StrongPass!1234",
        ("user",),
    )
    token = _login(
        client,
        tenant_id=str(seeded.tenant_id),
        email=seeded.email,
        password=seeded.password,
    )
    headers = _auth_headers(token, str(seeded.tenant_id))

    create_response = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "On Slack message",
            "trigger_kind": "event",
            "trigger_slug": "slack.message.posted",
            "connected_account_id": "ca_123",
            "target_product": "query",
            "target_prompt": "Respond to the Slack event.",
            "event_filter": {"match": "all", "rules": []},
        },
    )
    assert create_response.status_code == 201, create_response.text
    automation = create_response.json()
    assert automation["trigger_kind"] == "event"
    assert automation["status"] == "pending_confirmation"
    assert automation["confirmation_state"] == "pending_confirmation"
    assert automation["next_run_at"] is None
    automation_id = automation["id"]

    # A pending confirmation automation cannot be run manually.
    run_response = client.post(
        f"/api/v1/automations/{automation_id}/run",
        headers=headers,
    )
    assert run_response.status_code == 409, run_response.text

    # Resuming a pending-confirmation event automation is rejected.
    resume_response = client.post(f"/api/v1/automations/{automation_id}/resume", headers=headers)
    assert resume_response.status_code == 409, resume_response.text


def test_cross_tenant_isolation(
    client: TestClient,
    settings: Settings,
    seed_user,
) -> None:
    owner: SeededUser = seed_user(
        "tenant-owner",
        "owner@example.com",
        "StrongPass!1234",
        ("user",),
    )
    other: SeededUser = seed_user(
        "tenant-other",
        "other@example.com",
        "StrongPass!1234",
        ("user",),
    )
    owner_token = _login(
        client,
        tenant_id=str(owner.tenant_id),
        email=owner.email,
        password=owner.password,
    )
    other_token = _login(
        client,
        tenant_id=str(other.tenant_id),
        email=other.email,
        password=other.password,
    )

    owner_headers = _auth_headers(owner_token, str(owner.tenant_id))
    create_response = client.post(
        "/api/v1/automations",
        headers=owner_headers,
        json={
            "name": "Owner schedule",
            "trigger_kind": "time",
            "cadence": "interval",
            "interval_seconds": 3600,
            "timezone": "UTC",
            "target_product": "query",
        },
    )
    assert create_response.status_code == 201, create_response.text
    automation_id = create_response.json()["id"]

    # The other tenant cannot see or touch the owner's automation.
    other_headers = _auth_headers(other_token, str(other.tenant_id))
    list_response = client.get("/api/v1/automations", headers=other_headers)
    assert list_response.status_code == 200, list_response.text
    assert all(item["id"] != automation_id for item in list_response.json()["items"])

    get_response = client.get(f"/api/v1/automations/{automation_id}", headers=other_headers)
    assert get_response.status_code == 404, get_response.text


def test_deepspace_automation_creates_target_and_aevora_requires_one(
    client: TestClient,
    settings: Settings,
    seed_user,
    db_session,
) -> None:
    from sqlalchemy import select

    from app.deepspace.models.chat.conversation import Conversation
    from app.infra.database.session import set_db_tenant_context, set_db_user_context

    seeded: SeededUser = seed_user(
        "tenant-automation-targets",
        "targets@example.com",
        "StrongPass!1234",
        ("user",),
    )
    token = _login(
        client,
        tenant_id=str(seeded.tenant_id),
        email=seeded.email,
        password=seeded.password,
    )
    headers = _auth_headers(token, str(seeded.tenant_id))

    deepspace = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Dedicated DeepSpace target",
            "trigger_kind": "time",
            "cadence": "interval",
            "interval_seconds": 3600,
            "timezone": "UTC",
            "target_product": "deepspace",
            "target_prompt": "Hello",
        },
    )
    assert deepspace.status_code == 201, deepspace.text
    target_conversation_id = deepspace.json()["target_conversation_id"]
    assert target_conversation_id

    # Omitted DeepSpace targets are created for this authenticated owner and
    # tenant, rather than being left unbound for the worker to guess later.
    set_db_tenant_context(db_session, seeded.tenant_id)
    set_db_user_context(db_session, seeded.user_id)
    conversation = db_session.execute(
        select(Conversation).where(
            Conversation.id == target_conversation_id,
            Conversation.tenant_id == seeded.tenant_id,
            Conversation.user_id == seeded.user_id,
            Conversation.kind == "deepspace",
        )
    ).scalar_one_or_none()
    assert conversation is not None

    aevora = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Missing target aevora",
            "trigger_kind": "time",
            "cadence": "interval",
            "interval_seconds": 3600,
            "timezone": "UTC",
            "target_product": "aevora",
            "target_prompt": "Hello",
        },
    )
    assert aevora.status_code == 422, aevora.text

    unknown = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Unknown DeepSpace target",
            "trigger_kind": "time",
            "cadence": "interval",
            "interval_seconds": 3600,
            "timezone": "UTC",
            "target_product": "deepspace",
            "target_prompt": "Hello",
            "target_conversation_id": "00000000-0000-0000-0000-000000000001",
        },
    )
    assert unknown.status_code == 404, unknown.text


def test_beat_dispatch_claims_due_time_automation(
    client: TestClient,
    settings: Settings,
    seed_user,
    db_session,
    monkeypatch,
) -> None:
    import uuid as uuid_module
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.automations.models.automation import Automation
    from app.automations.models.automation_run import AutomationRun
    from app.automations.workers.tasks import dispatch_due, run_automation_task

    seeded: SeededUser = seed_user(
        "tenant-automation-beat",
        "beat@example.com",
        "StrongPass!1234",
        ("user",),
    )
    token = _login(
        client,
        tenant_id=str(seeded.tenant_id),
        email=seeded.email,
        password=seeded.password,
    )
    headers = _auth_headers(token, str(seeded.tenant_id))
    created = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Beat claim test",
            "trigger_kind": "time",
            "cadence": "interval",
            "interval_seconds": 60,
            "timezone": "UTC",
            "target_product": "query",
            "target_prompt": "Hello",
        },
    )
    assert created.status_code == 201, created.text
    automation_uuid = uuid_module.UUID(created.json()["id"])

    # Make it due, then run one beat tick with queueing captured.
    db_session.expire_all()
    automation = db_session.execute(
        select(Automation).where(Automation.id == automation_uuid)
    ).scalar_one()
    automation.next_run_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    captured: list[dict] = []
    monkeypatch.setattr(run_automation_task, "delay", lambda **kwargs: captured.append(kwargs))
    assert dispatch_due.run() >= 1
    assert len(captured) == 1

    db_session.expire_all()
    runs = (
        db_session.execute(
            select(AutomationRun).where(AutomationRun.automation_id == automation_uuid)
        )
        .scalars()
        .all()
    )
    assert len(runs) == 1
    assert runs[0].trigger_source == "beat"
    refreshed = db_session.execute(
        select(Automation).where(Automation.id == automation_uuid)
    ).scalar_one()
    assert refreshed.next_run_at > datetime.now(UTC)


def test_signed_webhook_creates_enqueues_run_and_dedupes(
    client: TestClient,
    settings: Settings,
    seed_user,
    db_session,
    monkeypatch,
) -> None:
    import base64
    import hashlib
    import hmac
    import json
    import time
    import uuid as uuid_module
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.automations.models.automation import Automation
    from app.automations.models.automation_run import AutomationRun
    from app.automations.models.automation_webhook_event import AutomationWebhookEvent
    from app.automations.models.composio_webhook_subscription import (
        ComposioWebhookSubscription,
    )
    from app.automations.workers.tasks import run_automation_task
    from app.integrations.services.connectors.connector_secret_crypto import ConnectorSecretCrypto

    seeded: SeededUser = seed_user(
        "tenant-automation-webhook",
        "webhook@example.com",
        "StrongPass!1234",
        ("user",),
    )
    token = _login(
        client,
        tenant_id=str(seeded.tenant_id),
        email=seeded.email,
        password=seeded.password,
    )
    headers = _auth_headers(token, str(seeded.tenant_id))
    created = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Slack reporter",
            "trigger_kind": "event",
            "trigger_slug": "slack_test_event",
            "connected_account_id": "ca_1",
            "target_product": "query",
            "target_prompt": "Summarize the Slack event.",
            "event_filter": {
                "match": "all",
                "rules": [{"field": "status", "operator": "equals", "value": "ok"}],
            },
        },
    )
    assert created.status_code == 201, created.text
    automation_uuid = uuid_module.UUID(created.json()["id"])

    # Simulate the confirmed state (Composio registration is external) and
    # store the webhook signing secret exactly as production does.
    db_session.expire_all()
    automation = db_session.execute(
        select(Automation).where(Automation.id == automation_uuid)
    ).scalar_one()
    automation.status = "active"
    automation.confirmation_state = "confirmed"
    automation.confirmed_at = datetime.now(UTC)
    secret = "whsec_integration-secret"
    encrypted = ConnectorSecretCrypto(settings).encrypt(
        secret,
        aad=f"composio:webhook:{seeded.tenant_id}:{seeded.user_id}".encode(),
    )
    db_session.add(
        ComposioWebhookSubscription(
            tenant_id=seeded.tenant_id,
            user_id=seeded.user_id,
            external_subscription_id="sub_test_1",
            webhook_url="https://example.invalid/api/v1/automations/webhooks/composio",
            secret_ciphertext=encrypted.ciphertext,
            secret_nonce=encrypted.nonce,
            secret_kid=encrypted.kid,
            enabled_events=["composio.trigger.message"],
        )
    )
    db_session.commit()

    captured: list[dict] = []
    monkeypatch.setattr(run_automation_task, "delay", lambda **kwargs: captured.append(kwargs))

    def signed_headers(message_id: str, payload: dict, *, bad: bool = False):
        timestamp = str(int(time.time()))
        raw = json.dumps(payload, separators=(",", ":"))
        digest = hmac.new(
            secret.encode(),
            f"{message_id}.{timestamp}.{raw}".encode(),
            hashlib.sha256,
        ).digest()
        signature = "v1," + ("wrong" if bad else base64.b64encode(digest).decode())
        return raw, {
            "webhook-id": message_id,
            "webhook-timestamp": timestamp,
            "webhook-signature": signature,
            "Content-Type": "application/json",
        }

    def event_payload(message_id: str, status: str) -> dict:
        return {
            "id": message_id,
            "timestamp": "2026-12-20T00:00:00Z",
            "type": "composio.trigger.message",
            "metadata": {
                "log_id": f"log-{message_id}",
                "trigger_slug": "slack_test_event",
                "trigger_id": "trg_1",
                "connected_account_id": "ca_1",
                "user_id": f"averqel:{seeded.tenant_id}:{seeded.user_id}",
            },
            "data": {"status": status, "text": "hello"},
        }

    raw, hdrs = signed_headers("msg_1", event_payload("msg_1", "ok"))
    response = client.post("/api/v1/automations/webhooks/composio", content=raw, headers=hdrs)
    assert response.status_code == 204, response.text
    assert len(captured) == 1

    db_session.expire_all()
    runs = (
        db_session.execute(
            select(AutomationRun).where(AutomationRun.automation_id == automation_uuid)
        )
        .scalars()
        .all()
    )
    assert len(runs) == 1
    assert runs[0].trigger_source == "webhook"
    events = (
        db_session.execute(
            select(AutomationWebhookEvent).where(
                AutomationWebhookEvent.automation_id == automation_uuid
            )
        )
        .scalars()
        .all()
    )
    assert len(events) == 1 and events[0].matched is True

    # Redelivery of the same event is deduped: no second run.
    response = client.post("/api/v1/automations/webhooks/composio", content=raw, headers=hdrs)
    assert response.status_code == 204, response.text
    assert len(captured) == 1

    # A bad signature is rejected.
    bad_raw, bad_hdrs = signed_headers("msg_2", event_payload("msg_2", "ok"), bad=True)
    response = client.post(
        "/api/v1/automations/webhooks/composio", content=bad_raw, headers=bad_hdrs
    )
    assert response.status_code == 401, response.text

    # A valid but filtered-out event creates no run.
    raw3, hdrs3 = signed_headers("msg_3", event_payload("msg_3", "no"))
    response = client.post("/api/v1/automations/webhooks/composio", content=raw3, headers=hdrs3)
    assert response.status_code == 204, response.text
    assert len(captured) == 1


def test_worker_completion_creates_notification_and_announcement(
    client: TestClient,
    settings: Settings,
    seed_user,
    db_session,
    monkeypatch,
) -> None:
    import json
    import uuid as uuid_module

    from sqlalchemy import select

    from app.automations.models.automation_run import AutomationRun
    from app.automations.workers import tasks as automation_tasks
    from app.notifications.models.user_notification import UserNotification

    seeded: SeededUser = seed_user(
        "tenant-automation-notify",
        "notify@example.com",
        "StrongPass!1234",
        ("user",),
    )
    token = _login(
        client,
        tenant_id=str(seeded.tenant_id),
        email=seeded.email,
        password=seeded.password,
    )
    headers = _auth_headers(token, str(seeded.tenant_id))
    created = client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "Notify me",
            "trigger_kind": "time",
            "cadence": "interval",
            "interval_seconds": 3600,
            "timezone": "UTC",
            "target_product": "query",
            "target_prompt": "Hello",
        },
    )
    assert created.status_code == 201, created.text
    automation_uuid = uuid_module.UUID(created.json()["id"])

    db_session.expire_all()
    run = AutomationRun(
        automation_id=automation_uuid,
        tenant_id=seeded.tenant_id,
        user_id=seeded.user_id,
        trigger_source="manual",
        request_id=f"automation-{automation_uuid}-notify-test",
        status="queued",
    )
    db_session.add(run)
    db_session.commit()
    run_uuid = run.id

    monkeypatch.setattr(automation_tasks, "_execute_query", lambda **kwargs: None)
    published: list[tuple] = []

    class _FakeRedis:
        def xadd(self, key, fields, **kwargs):
            published.append((key, fields))
            return "1-0"

    monkeypatch.setattr(
        "app.automations.services.notifications.get_redis_client", lambda: _FakeRedis()
    )

    result = automation_tasks.run_automation_task.apply(
        kwargs={"run_id": str(run_uuid), "tenant_id": str(seeded.tenant_id)}
    )
    assert result.successful(), result.result

    db_session.expire_all()
    finished = db_session.execute(
        select(AutomationRun).where(AutomationRun.id == run_uuid)
    ).scalar_one()
    assert finished.status == "completed"

    notifications = (
        db_session.execute(
            select(UserNotification).where(
                UserNotification.tenant_id == seeded.tenant_id,
                UserNotification.recipient_user_id == seeded.user_id,
                UserNotification.event_domain == "automations",
            )
        )
        .scalars()
        .all()
    )
    assert len(notifications) == 1
    assert notifications[0].event_type == "automation_completed"

    assert len(published) == 1
    payload = json.loads(published[0][1]["payload"])
    assert payload["resource"] == "automations"
    assert payload["type"] == "automation_completed"
    assert "Notify me" in payload["data"]["speech_text"]
