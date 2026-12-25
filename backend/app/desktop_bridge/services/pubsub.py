"""Redis pub/sub transport for cross-worker DesktopBridgeHub routing."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)

INVOKE_CHANNEL_PREFIX = "averqel:desktop_bridge:invoke:"
REPLY_CHANNEL_PREFIX = "averqel:desktop_bridge:reply:"
PRESENCE_KEY_PREFIX = "averqel:desktop_bridge:presence:"
DEFAULT_PRESENCE_TTL_SECONDS = 90

MessageHandler = Callable[[dict[str, Any]], Awaitable[None]]


def presence_key(tenant_id: str, user_id: str) -> str:
    return f"{PRESENCE_KEY_PREFIX}{tenant_id}:{user_id}"


def invoke_channel(worker_id: str) -> str:
    return f"{INVOKE_CHANNEL_PREFIX}{worker_id}"


def reply_channel(worker_id: str) -> str:
    return f"{REPLY_CHANNEL_PREFIX}{worker_id}"


class RedisBridgePubSub:
    """Async Redis pub/sub adapter for multi-worker DesktopBridgeHub routing.

    All failures degrade gracefully so single-worker deployments and tests
    continue operating purely in memory.
    """

    def __init__(self, *, redis_url: str, worker_id: str) -> None:
        self._redis_url = redis_url
        self._worker_id = worker_id
        self._client: Any | None = None
        self._pubsub: Any | None = None
        self._listener_task: asyncio.Task[None] | None = None
        self._on_invoke: MessageHandler | None = None
        self._on_reply: MessageHandler | None = None

    @property
    def active(self) -> bool:
        return self._client is not None and self._listener_task is not None

    async def start(
        self,
        *,
        on_invoke: MessageHandler,
        on_reply: MessageHandler,
    ) -> bool:
        if self.active:
            return True
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self._redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
            await client.ping()
            pubsub = client.pubsub()
            await pubsub.subscribe(
                invoke_channel(self._worker_id),
                reply_channel(self._worker_id),
            )
            self._client = client
            self._pubsub = pubsub
            self._on_invoke = on_invoke
            self._on_reply = on_reply
            self._listener_task = asyncio.create_task(self._listen_loop())
            return True
        except Exception:  # noqa: BLE001 - fail open to in-memory hub
            logger.warning(
                "DesktopBridge Redis pub/sub unavailable; running local-only.", exc_info=True
            )
            await self.stop()
            return False

    async def stop(self) -> None:
        task = self._listener_task
        self._listener_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if self._pubsub is not None:
            try:
                await self._pubsub.close()
            except Exception:  # noqa: BLE001
                pass
            self._pubsub = None
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:  # noqa: BLE001
                pass
            self._client = None

    async def _listen_loop(self) -> None:
        assert self._pubsub is not None
        inv_ch = invoke_channel(self._worker_id)
        rep_ch = reply_channel(self._worker_id)
        while True:
            try:
                message = await self._pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
                if not message or message.get("type") != "message":
                    await asyncio.sleep(0.05)
                    continue
                raw = message.get("data")
                if not isinstance(raw, str):
                    continue
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    continue
                channel = message.get("channel")
                if channel == inv_ch and self._on_invoke is not None:
                    await self._on_invoke(payload)
                elif channel == rep_ch and self._on_reply is not None:
                    await self._on_reply(payload)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.debug("DesktopBridge pub/sub listener error", exc_info=True)
                await asyncio.sleep(0.2)

    async def set_presence(
        self,
        *,
        tenant_id: str,
        user_id: str,
        record: dict[str, Any],
        ttl_seconds: int = DEFAULT_PRESENCE_TTL_SECONDS,
    ) -> None:
        if self._client is None:
            return
        try:
            await self._client.set(
                presence_key(tenant_id, user_id),
                json.dumps(record),
                ex=ttl_seconds,
            )
        except Exception:  # noqa: BLE001
            logger.debug("Failed to publish desktop bridge presence", exc_info=True)

    async def clear_presence(
        self,
        *,
        tenant_id: str,
        user_id: str,
        connection_id: str,
    ) -> None:
        if self._client is None:
            return
        try:
            current = await self.get_presence(tenant_id=tenant_id, user_id=user_id)
            if current and current.get("connection_id") == connection_id:
                await self._client.delete(presence_key(tenant_id, user_id))
        except Exception:  # noqa: BLE001
            logger.debug("Failed to clear desktop bridge presence", exc_info=True)

    async def get_presence(self, *, tenant_id: str, user_id: str) -> dict[str, Any] | None:
        if self._client is None:
            return None
        try:
            raw = await self._client.get(presence_key(tenant_id, user_id))
            if not isinstance(raw, str):
                return None
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            return None

    async def publish_invoke(self, target_worker_id: str, payload: dict[str, Any]) -> bool:
        if self._client is None:
            return False
        try:
            receivers = await self._client.publish(
                invoke_channel(target_worker_id),
                json.dumps(payload),
            )
            return bool(receivers)
        except Exception:  # noqa: BLE001
            return False

    async def publish_reply(self, origin_worker_id: str, payload: dict[str, Any]) -> bool:
        if self._client is None:
            return False
        try:
            receivers = await self._client.publish(
                reply_channel(origin_worker_id),
                json.dumps(payload),
            )
            return bool(receivers)
        except Exception:  # noqa: BLE001
            return False
