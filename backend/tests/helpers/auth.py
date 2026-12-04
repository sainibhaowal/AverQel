from __future__ import annotations

import pyotp
from fastapi.testclient import TestClient

from app.auth.dependencies import create_access_token
from app.core.config import get_settings
from tests.conftest import SeededUser


def mfa_verified_headers(
    client: TestClient,
    seeded: SeededUser,
    *,
    roles: set[str] | None = None,
) -> dict[str, str]:
    """Enroll a seeded test user and return a real MFA-verified session token."""
    tenant_header = {"X-Tenant-Id": str(seeded.tenant_id)}
    bootstrap_token = create_access_token(
        user_id=seeded.user_id,
        tenant_id=seeded.tenant_id,
        roles=roles or {"user"},
        settings=get_settings(),
    )
    bootstrap_headers = {
        **tenant_header,
        "Authorization": f"Bearer {bootstrap_token}",
    }

    setup = client.post("/api/v1/auth/2fa/setup", headers=bootstrap_headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    confirmed = client.post(
        "/api/v1/auth/2fa/confirm",
        headers=bootstrap_headers,
        json={"code": pyotp.TOTP(secret).now()},
    )
    assert confirmed.status_code == 200, confirmed.text

    challenge = client.post(
        "/api/v1/auth/login",
        headers=tenant_header,
        json={"email": seeded.email, "password": seeded.password},
    )
    assert challenge.status_code == 200, challenge.text
    assert challenge.json()["requires_2fa"] is True
    verified = client.post(
        "/api/v1/auth/2fa/verify",
        headers=tenant_header,
        json={
            "pending_token": challenge.json()["pending_token"],
            "code": pyotp.TOTP(secret).now(),
        },
    )
    assert verified.status_code == 200, verified.text
    return {
        **tenant_header,
        "Authorization": f"Bearer {verified.json()['access_token']}",
    }
