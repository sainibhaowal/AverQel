"""Tenant- and user-scoped WebSocket hub for AverQel Local Desktop Bridge.

Supports single-worker in-memory routing out of the box and optional Redis
pub/sub cross-worker routing when ``start_pubsub(redis_url)`` is called.
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from app.desktop_bridge.services.pubsub import RedisBridgePubSub

logger = logging.getLogger(__name__)

ALLOWED_BRIDGE_TOOLS: frozenset[str] = frozenset(
    {
        "fs.list",
        "fs.read",
        "fs.write",
        "clipboard.read",
        "clipboard.write",
        "screenshot.capture",
        "apps.launch",
    }
)
DEFAULT_INVOKE_TIMEOUT_SECONDS = 15.0


class BridgeSocket(Protocol):
    async def send_json(self, data: dict[str, Any]) -> None: ...


@dataclass
class BridgeConnection:
    connection_id: str
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    socket: BridgeSocket
    capabilities: dict[str, bool] = field(default_factory=dict)
    connected_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    pending: dict[str, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)


class DesktopBridgeError(RuntimeError):
    """Raised when a bridge invocation fails validation, connectivity, or timeout."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "BRIDGE_ERROR") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class DesktopBridgeHub:
    """Routes tool invocations strictly to the calling user's own connected desktop."""

    def __init__(self, *, worker_id: str | None = None) -> None:
        self.worker_id = worker_id or f"worker-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self._connections: dict[tuple[uuid.UUID, uuid.UUID], BridgeConnection] = {}
        self._remote_pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._pubsub: RedisBridgePubSub | None = None

    @staticmethod
    def _owner_key(tenant_id: uuid.UUID, user_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
        return (tenant_id, user_id)

    async def start_pubsub(self, redis_url: str) -> bool:
        """Enable Redis pub/sub cross-worker routing (fail-open if unreachable)."""
        if not redis_url:
            return False
        pubsub = RedisBridgePubSub(redis_url=redis_url, worker_id=self.worker_id)
        started = await pubsub.start(
            on_invoke=self._handle_remote_invoke,
            on_reply=self._handle_remote_reply,
        )
        if started:
            self._pubsub = pubsub
        return started

    async def stop_pubsub(self) -> None:
        if self._pubsub is not None:
            await self._pubsub.stop()
            self._pubsub = None

    def register(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        socket: BridgeSocket,
        capabilities: dict[str, bool] | None = None,
    ) -> BridgeConnection:
        key = self._owner_key(tenant_id, user_id)
        previous = self._connections.get(key)
        if previous is not None:
            self._cancel_pending(previous, "Desktop bridge session was replaced.")
        conn = BridgeConnection(
            connection_id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            user_id=user_id,
            socket=socket,
            capabilities=dict(capabilities or {}),
        )
        self._connections[key] = conn
        if self._pubsub is not None and self._pubsub.active:
            asyncio.create_task(
                self._pubsub.set_presence(
                    tenant_id=str(tenant_id),
                    user_id=str(user_id),
                    record={
                        "worker_id": self.worker_id,
                        "connection_id": conn.connection_id,
                        "capabilities": dict(conn.capabilities),
                        "connected_at": conn.connected_at.isoformat(),
                    },
                )
            )
        return conn

    def unregister(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        connection_id: str,
    ) -> None:
        key = self._owner_key(tenant_id, user_id)
        current = self._connections.get(key)
        if current is None or current.connection_id != connection_id:
            return
        self._cancel_pending(current, "Desktop bridge disconnected.")
        self._connections.pop(key, None)
        if self._pubsub is not None and self._pubsub.active:
            asyncio.create_task(
                self._pubsub.clear_presence(
                    tenant_id=str(tenant_id),
                    user_id=str(user_id),
                    connection_id=connection_id,
                )
            )

    @staticmethod
    def _cancel_pending(conn: BridgeConnection, reason: str) -> None:
        for future in list(conn.pending.values()):
            if not future.done():
                future.set_exception(
                    DesktopBridgeError(reason, status_code=503, code="BRIDGE_DISCONNECTED")
                )
        conn.pending.clear()

    def status(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any]:
        conn = self._connections.get(self._owner_key(tenant_id, user_id))
        if conn is None:
            return {"connected": False, "capabilities": {}, "connected_at": None}
        return {
            "connected": True,
            "connection_id": conn.connection_id,
            "capabilities": dict(conn.capabilities),
            "connected_at": conn.connected_at.isoformat(),
        }

    async def status_async(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any]:
        """Cluster-aware status check (falls back to Redis presence when not local)."""
        local = self.status(tenant_id=tenant_id, user_id=user_id)
        if local["connected"] or self._pubsub is None or not self._pubsub.active:
            return local
        remote = await self._pubsub.get_presence(tenant_id=str(tenant_id), user_id=str(user_id))
        if remote is None:
            return local
        return {
            "connected": True,
            "connection_id": remote.get("connection_id"),
            "capabilities": dict(remote.get("capabilities") or {}),
            "connected_at": remote.get("connected_at"),
        }

    def resolve_result(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        request_id: str,
        payload: dict[str, Any],
    ) -> bool:
        conn = self._connections.get(self._owner_key(tenant_id, user_id))
        if conn is None:
            return False
        future = conn.pending.pop(request_id, None)
        if future is None or future.done():
            return False
        future.set_result(payload)
        return True

    async def _handle_remote_invoke(self, message: dict[str, Any]) -> None:
        if self._pubsub is None:
            return
        origin = message.get("origin_worker_id")
        request_id = message.get("request_id")
        if not isinstance(origin, str) or not isinstance(request_id, str):
            return
        try:
            tenant_id = uuid.UUID(str(message["tenant_id"]))
            user_id = uuid.UUID(str(message["user_id"]))
            result = await self._invoke_local(
                tenant_id=tenant_id,
                user_id=user_id,
                tool=str(message["tool"]),
                args=message.get("args") if isinstance(message.get("args"), dict) else {},
                timeout_seconds=float(
                    message.get("timeout_seconds") or DEFAULT_INVOKE_TIMEOUT_SECONDS
                ),
            )
            await self._pubsub.publish_reply(
                origin, {"request_id": request_id, "ok": True, "result": result}
            )
        except DesktopBridgeError as exc:
            await self._pubsub.publish_reply(
                origin,
                {
                    "request_id": request_id,
                    "ok": False,
                    "error": str(exc),
                    "code": exc.code,
                    "status_code": exc.status_code,
                },
            )
        except Exception as exc:  # noqa: BLE001
            await self._pubsub.publish_reply(
                origin,
                {
                    "request_id": request_id,
                    "ok": False,
                    "error": str(exc),
                    "code": "BRIDGE_ERROR",
                    "status_code": 500,
                },
            )

    async def _handle_remote_reply(self, message: dict[str, Any]) -> None:
        request_id = message.get("request_id")
        if not isinstance(request_id, str):
            return
        future = self._remote_pending.pop(request_id, None)
        if future is not None and not future.done():
            future.set_result(message)

    async def _invoke_local(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        tool: str,
        args: dict[str, Any] | None = None,
        timeout_seconds: float = DEFAULT_INVOKE_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        conn = self._connections.get(self._owner_key(tenant_id, user_id))
        if conn is None:
            raise DesktopBridgeError(
                "No AverQel Desktop Bridge device is connected for this account.",
                status_code=503,
                code="BRIDGE_OFFLINE",
            )
        request_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        conn.pending[request_id] = future
        try:
            await conn.socket.send_json(
                {
                    "type": "bridge.invoke",
                    "request_id": request_id,
                    "tool": tool,
                    "args": args or {},
                }
            )
            response = await asyncio.wait_for(future, timeout=timeout_seconds)
        except TimeoutError as exc:
            conn.pending.pop(request_id, None)
            raise DesktopBridgeError(
                f"Desktop Bridge timed out executing '{tool}'.",
                status_code=504,
                code="BRIDGE_TIMEOUT",
            ) from exc
        except Exception:
            conn.pending.pop(request_id, None)
            raise

        if not response.get("ok"):
            raise DesktopBridgeError(
                str(response.get("error") or f"Desktop Bridge failed executing '{tool}'."),
                status_code=400,
                code="BRIDGE_TOOL_ERROR",
            )
        result = response.get("result")
        return result if isinstance(result, dict) else {"value": result}

    async def invoke(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        tool: str,
        args: dict[str, Any] | None = None,
        timeout_seconds: float = DEFAULT_INVOKE_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        if tool not in ALLOWED_BRIDGE_TOOLS:
            raise DesktopBridgeError(
                f"Tool '{tool}' is not allowed on the desktop bridge.",
                status_code=422,
                code="BRIDGE_TOOL_NOT_ALLOWED",
            )
        if self._owner_key(tenant_id, user_id) in self._connections:
            return await self._invoke_local(
                tenant_id=tenant_id,
                user_id=user_id,
                tool=tool,
                args=args,
                timeout_seconds=timeout_seconds,
            )
        if self._pubsub is None or not self._pubsub.active:
            raise DesktopBridgeError(
                "No AverQel Desktop Bridge device is connected for this account.",
                status_code=503,
                code="BRIDGE_OFFLINE",
            )
        presence = await self._pubsub.get_presence(tenant_id=str(tenant_id), user_id=str(user_id))
        target_worker = presence.get("worker_id") if presence else None
        if not isinstance(target_worker, str) or target_worker == self.worker_id:
            raise DesktopBridgeError(
                "No AverQel Desktop Bridge device is connected for this account.",
                status_code=503,
                code="BRIDGE_OFFLINE",
            )
        request_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._remote_pending[request_id] = future
        try:
            published = await self._pubsub.publish_invoke(
                target_worker,
                {
                    "origin_worker_id": self.worker_id,
                    "request_id": request_id,
                    "tenant_id": str(tenant_id),
                    "user_id": str(user_id),
                    "tool": tool,
                    "args": args or {},
                    "timeout_seconds": timeout_seconds,
                },
            )
            if not published:
                raise DesktopBridgeError(
                    "Target Desktop Bridge worker is unreachable.",
                    status_code=503,
                    code="BRIDGE_OFFLINE",
                )
            response = await asyncio.wait_for(future, timeout=timeout_seconds + 2.0)
        except TimeoutError as exc:
            raise DesktopBridgeError(
                f"Desktop Bridge timed out executing '{tool}'.",
                status_code=504,
                code="BRIDGE_TIMEOUT",
            ) from exc
        finally:
            self._remote_pending.pop(request_id, None)

        if not response.get("ok"):
            raise DesktopBridgeError(
                str(response.get("error") or f"Desktop Bridge failed executing '{tool}'."),
                status_code=int(response.get("status_code") or 400),
                code=str(response.get("code") or "BRIDGE_TOOL_ERROR"),
            )
        result = response.get("result")
        return result if isinstance(result, dict) else {"value": result}


bridge_hub = DesktopBridgeHub()
