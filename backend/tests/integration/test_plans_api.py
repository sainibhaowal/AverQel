from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.models.user import User
from app.deepspace.repositories.chat import DeepSpaceChatRepository
from app.storage.models.tenant_storage_allocation import TenantStorageAllocation
from app.storage.services.storage_quota import StorageQuotaExceededError
from tests.conftest import SeededUser


def _login(client: TestClient, seeded: SeededUser) -> str:
    response = client.post(
        "/api/v1/auth/login",
        headers={"X-Tenant-Id": str(seeded.tenant_id)},
        json={"email": seeded.email, "password": seeded.password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_plan_endpoint_exposes_free_and_editor_without_admin_card(
    client: TestClient,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
) -> None:
    seeded = seed_user("plan-user-tenant", "plan-user@example.com", "StrongPass!1234", ("user",))
    token = _login(client, seeded)

    response = client.get(
        "/api/v1/plans/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-Id": str(seeded.tenant_id)},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["current_plan"]["id"] == "free"
    assert body["current_plan"]["storage_limit_bytes"] == 500 * 1024 * 1024
    assert {plan["id"] for plan in body["plans"]} == {"free", "editor"}
    assert body["usage"]["total_bytes"] == 0


def test_plan_endpoint_exposes_admin_card_only_to_admin(
    client: TestClient,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
) -> None:
    seeded = seed_user("plan-admin-tenant", "plan-admin@example.com", "StrongPass!1234", ("admin",))
    token = _login(client, seeded)

    response = client.get(
        "/api/v1/plans/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-Id": str(seeded.tenant_id)},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["current_plan"]["id"] == "admin"
    assert body["current_plan"]["admin_account"] is True
    assert {plan["id"] for plan in body["plans"]} == {"free", "editor", "admin"}


def test_storage_endpoint_returns_tenant_scoped_inventory(
    client: TestClient,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
) -> None:
    seeded = seed_user("storage-tenant", "storage@example.com", "StrongPass!1234", ("user",))
    token = _login(client, seeded)

    response = client.get(
        "/api/v1/storage/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-Id": str(seeded.tenant_id)},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["current_plan"]["id"] == "free"
    assert body["usage"]["total_bytes"] == 0
    assert {metric["key"] for metric in body["metrics"]} >= {
        "documents",
        "library",
        "chat_history",
        "memory",
        "activity_and_runs",
    }
    assert all("content" not in metric for metric in body["metrics"])


def test_storage_retention_policy_is_tenant_scoped_and_safe_by_default(
    client: TestClient,
    db_session,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
) -> None:
    seeded = seed_user(
        "retention-policy-tenant", "retention-policy@example.com", "StrongPass!1234", ("user",)
    )
    token = _login(client, seeded)
    headers = {"Authorization": f"Bearer {token}", "X-Tenant-Id": str(seeded.tenant_id)}

    default_response = client.get("/api/v1/storage/retention", headers=headers)
    assert default_response.status_code == 200
    assert default_response.json() == {
        "mode": "off",
        "days": 0,
        "policy_version": 1,
        "automatic_purge_enabled": False,
    }

    update_response = client.put(
        "/api/v1/storage/retention",
        headers=headers,
        json={"mode": "30"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["mode"] == "30"
    assert update_response.json()["days"] == 30
    assert update_response.json()["automatic_purge_enabled"] is False

    allocation = db_session.execute(
        select(TenantStorageAllocation).where(TenantStorageAllocation.tenant_id == seeded.tenant_id)
    ).scalar_one()
    assert allocation.retention_mode == "30"
    assert allocation.retention_days == 30

    preview_response = client.get("/api/v1/storage/retention/preview", headers=headers)
    assert preview_response.status_code == 200
    preview = preview_response.json()
    assert preview["policy"]["mode"] == "30"
    assert preview["legacy_data_preserved"] is True
    assert preview["candidate_count"] == 0


def test_new_registration_receives_editor_storage_allocation_while_beta_grant_is_enabled(
    client: TestClient,
    db_session,
    settings,
) -> None:
    settings.beta_free_editor_enabled = True
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "allocated@example.com", "password": "StrongPass!1234"},
    )

    assert response.status_code == 200
    assert response.json()["user_id"]
    user_id = response.json()["user_id"]
    tenant_id = db_session.execute(select(User.tenant_id).where(User.id == user_id)).scalar_one()
    allocation = db_session.execute(
        select(TenantStorageAllocation).where(TenantStorageAllocation.tenant_id == tenant_id)
    ).scalar_one()
    assert user_id
    assert allocation.plan_id == "editor"
    assert allocation.allocated_bytes == 1024 * 1024 * 1024


def test_new_registration_receives_free_storage_allocation_when_beta_grant_is_disabled(
    client: TestClient,
    db_session,
    settings,
) -> None:
    settings.beta_free_editor_enabled = False
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "allocated-free@example.com", "password": "StrongPass!1234"},
    )

    assert response.status_code == 200
    assert response.json()["user_id"]
    user_id = response.json()["user_id"]
    tenant_id = db_session.execute(select(User.tenant_id).where(User.id == user_id)).scalar_one()
    allocation = db_session.execute(
        select(TenantStorageAllocation).where(TenantStorageAllocation.tenant_id == tenant_id)
    ).scalar_one()
    assert user_id
    assert allocation.plan_id == "free"
    assert allocation.allocated_bytes == 500 * 1024 * 1024


def test_chat_history_is_metered_and_rejected_at_the_tenant_limit(
    client: TestClient,
    db_session,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
) -> None:
    seeded = seed_user("chat-meter-tenant", "chat-meter@example.com", "StrongPass!1234", ("user",))
    token = _login(client, seeded)
    repo = DeepSpaceChatRepository(db_session)
    conversation = repo.create_conversation(
        tenant_id=seeded.tenant_id,
        user_id=seeded.user_id,
        title="Metered conversation",
    )
    db_session.commit()

    storage_response = client.get(
        "/api/v1/storage/current",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Tenant-Id": str(seeded.tenant_id),
        },
    )
    assert storage_response.status_code == 200
    chat_metric = next(
        metric for metric in storage_response.json()["metrics"] if metric["key"] == "chat_history"
    )
    assert chat_metric["included_in_quota"] is True
    assert chat_metric["bytes"] > 0

    allocation = db_session.execute(
        select(TenantStorageAllocation).where(TenantStorageAllocation.tenant_id == seeded.tenant_id)
    ).scalar_one()
    allocation.allocated_bytes = 1
    db_session.commit()

    with pytest.raises(StorageQuotaExceededError):
        repo.add_message(
            tenant_id=seeded.tenant_id,
            conversation_id=conversation.id,
            role="user",
            content="This message must be rejected before it is persisted.",
            user_id=seeded.user_id,
        )


def test_beta_notice_is_enabled_for_editor_and_hidden_for_admin(
    client: TestClient,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
    settings,
) -> None:
    settings.beta_free_editor_enabled = True
    editor = seed_user(
        "beta-notice-editor", "beta-editor@example.com", "StrongPass!1234", ("editor",)
    )
    admin = seed_user("beta-notice-admin", "beta-admin@example.com", "StrongPass!1234", ("admin",))

    editor_body = client.get(
        "/api/v1/plans/current",
        headers={
            "Authorization": f"Bearer {_login(client, editor)}",
            "X-Tenant-Id": str(editor.tenant_id),
        },
    ).json()
    assert editor_body["beta"]["enabled"] is True
    assert editor_body["beta"]["plan_id"] == "editor"
    assert editor_body["beta"]["plan_name"] == "Editor"
    assert editor_body["beta"]["resurface_hours"] == 36

    admin_body = client.get(
        "/api/v1/plans/current",
        headers={
            "Authorization": f"Bearer {_login(client, admin)}",
            "X-Tenant-Id": str(admin.tenant_id),
        },
    ).json()
    assert admin_body["beta"]["enabled"] is False


def test_beta_notice_is_disabled_when_grant_flag_is_off(
    client: TestClient,
    seed_user: Callable[[str, str, str, tuple[str, ...]], SeededUser],
    settings,
) -> None:
    settings.beta_free_editor_enabled = False
    editor = seed_user("beta-off-editor", "beta-off@example.com", "StrongPass!1234", ("editor",))

    body = client.get(
        "/api/v1/plans/current",
        headers={
            "Authorization": f"Bearer {_login(client, editor)}",
            "X-Tenant-Id": str(editor.tenant_id),
        },
    ).json()
    assert body["beta"]["enabled"] is False


def test_registered_user_sees_editor_plan_and_beta_notice(
    client: TestClient,
    settings,
) -> None:
    settings.beta_free_editor_enabled = True
    assert (
        client.post(
            "/api/v1/auth/register",
            json={"email": "beta-new@example.com", "password": "StrongPass!1234"},
        ).status_code
        == 200
    )
    token_body = client.post(
        "/api/v1/auth/login",
        json={"email": "beta-new@example.com", "password": "StrongPass!1234"},
    ).json()
    token = token_body["access_token"]
    tenant_id = token_body["user"]["tenant_id"]

    body = client.get(
        "/api/v1/plans/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id},
    ).json()
    assert body["current_plan"]["id"] == "editor"
    assert body["beta"]["enabled"] is True
