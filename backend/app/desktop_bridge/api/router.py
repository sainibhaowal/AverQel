"""FastAPI router and authenticated WebSocket endpoint for Local Desktop Bridge."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from app.auth.dependencies import AuthContext, decode_access_token, get_auth_context
from app.core.config import get_settings
from app.core.errors import ApiError
from app.desktop_bridge.services.hub import DesktopBridgeError, bridge_hub

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/desktop-bridge", tags=["desktop-bridge"])


class BridgeStatusResponse(BaseModel):
    connected: bool
    connection_id: str | None = None
    capabilities: dict[str, bool] = Field(default_factory=dict)
    connected_at: str | None = None

    model_config = ConfigDict(extra="forbid")


class BridgeInvokeRequest(BaseModel):
    tool: str = Field(..., min_length=3, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")


@router.get("/status", response_model=BridgeStatusResponse)
async def get_bridge_status(
    auth: AuthContext = Depends(get_auth_context),
) -> BridgeStatusResponse:
    return BridgeStatusResponse.model_validate(
        await bridge_hub.status_async(tenant_id=auth.tenant_id, user_id=auth.user_id)
    )


@router.post("/invoke")
async def invoke_bridge_tool(
    payload: BridgeInvokeRequest,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    try:
        result = await bridge_hub.invoke(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            tool=payload.tool,
            args=payload.args,
        )
        return {"ok": True, "result": result}
    except DesktopBridgeError as exc:
        raise ApiError(code=exc.code, message=str(exc), status_code=exc.status_code) from exc


def _authenticate_hello_token(raw_token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    try:
        claims = decode_access_token(raw_token, get_settings())
        tenant_id = uuid.UUID(str(claims["tenant_id"]))
        user_id = uuid.UUID(str(claims["sub"]))
        return tenant_id, user_id
    except Exception:  # noqa: BLE001 - reject invalid/expired tokens cleanly
        return None


@router.websocket("/ws")
async def desktop_bridge_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    tenant_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    connection_id: str | None = None
    try:
        hello = await websocket.receive_json()
        if not isinstance(hello, dict) or hello.get("type") != "bridge.hello":
            await websocket.close(code=4400, reason="Expected bridge.hello handshake.")
            return
        token = hello.get("token")
        if not isinstance(token, str) or not token.strip():
            await websocket.close(code=4401, reason="Authentication token required.")
            return
        identity = _authenticate_hello_token(token.strip())
        if identity is None:
            await websocket.close(code=4401, reason="Invalid or expired token.")
            return
        tenant_id, user_id = identity
        raw_caps = hello.get("capabilities")
        caps = {str(k): bool(v) for k, v in raw_caps.items()} if isinstance(raw_caps, dict) else {}
        conn = bridge_hub.register(
            tenant_id=tenant_id,
            user_id=user_id,
            socket=websocket,
            capabilities=caps,
        )
        connection_id = conn.connection_id
        await websocket.send_json({"type": "bridge.ready", "connection_id": connection_id})

        while True:
            message = await websocket.receive_json()
            if not isinstance(message, dict):
                continue
            if message.get("type") == "bridge.result" and isinstance(
                message.get("request_id"), str
            ):
                bridge_hub.resolve_result(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    request_id=message["request_id"],
                    payload=message,
                )
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        logger.debug("Desktop bridge WebSocket closed on error", exc_info=True)
    finally:
        if tenant_id is not None and user_id is not None and connection_id is not None:
            bridge_hub.unregister(
                tenant_id=tenant_id,
                user_id=user_id,
                connection_id=connection_id,
            )
