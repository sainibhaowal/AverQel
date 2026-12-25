"""Unit tests for the tenant- and user-isolated Local Desktop Bridge hub."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

from app.desktop_bridge.services.hub import DesktopBridgeError, DesktopBridgeHub

pytestmark = pytest.mark.unit_no_db


class _FakeSocket:
    def __init__(self, hub: DesktopBridgeHub, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self.hub = hub
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)
        self.hub.resolve_result(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            request_id=data["request_id"],
            payload={"ok": True, "result": {"echo_tool": data["tool"]}},
        )


def test_bridge_hub_isolates_tenants_and_invokes_owner_device() -> None:
    hub = DesktopBridgeHub()
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()
    user_a = uuid.uuid4()

    sock_a = _FakeSocket(hub, tenant_a, user_a)
    conn = hub.register(
        tenant_id=tenant_a,
        user_id=user_a,
        socket=sock_a,
        capabilities={"fs_read": True},
    )

    assert hub.status(tenant_id=tenant_a, user_id=user_a)["connected"] is True
    assert hub.status(tenant_id=tenant_b, user_id=user_a)["connected"] is False

    result = asyncio.run(
        hub.invoke(tenant_id=tenant_a, user_id=user_a, tool="fs.list", args={"path": "/tmp"})
    )
    assert result == {"echo_tool": "fs.list"}

    with pytest.raises(DesktopBridgeError) as exc_info:
        asyncio.run(hub.invoke(tenant_id=tenant_b, user_id=user_a, tool="fs.list"))
    assert exc_info.value.code == "BRIDGE_OFFLINE"

    with pytest.raises(DesktopBridgeError) as bad_tool:
        asyncio.run(hub.invoke(tenant_id=tenant_a, user_id=user_a, tool="shell.exec"))
    assert bad_tool.value.code == "BRIDGE_TOOL_NOT_ALLOWED"

    hub.unregister(tenant_id=tenant_a, user_id=user_a, connection_id=conn.connection_id)
    assert hub.status(tenant_id=tenant_a, user_id=user_a)["connected"] is False
