"""Authenticated WebSocket endpoint for offline sherpa-onnx streaming STT."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import uuid
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.config import get_settings
from app.core.errors import ApiError
from app.deepspace.api.chats import (
    _authenticate_websocket_auth_context,
    _require_websocket_permissions,
)
from app.deepspace.services.voice.stt_service import (
    MAX_PCM_CHUNK_BYTES,
    STT_SAMPLE_RATE,
    StreamingSttSession,
    SttUnavailableError,
    get_online_recognizer,
)
from app.infra.database.session import SessionLocal
from app.system.services.cache_service import get_redis_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/deepspace/stt", tags=["deepspace-stt"])

STT_TICKET_PREFIX = "averqel:deepspace:stt:ticket:"
STT_TICKET_TTL_SECONDS = 60
_CONSUME_TICKET_SCRIPT = """
local value = redis.call('GET', KEYS[1])
if value then redis.call('DEL', KEYS[1]) end
return value
"""


@router.post("/ticket")
def create_stt_ticket(auth: AuthContext = Depends(get_auth_context)) -> dict[str, int | str]:
    """Issue a short-lived, single-use ticket for browser STT WebSocket auth."""
    _require_websocket_permissions(auth)
    ticket = secrets.token_urlsafe(32)
    get_redis_client().setex(
        f"{STT_TICKET_PREFIX}{ticket}",
        STT_TICKET_TTL_SECONDS,
        json.dumps(
            {
                "user_id": str(auth.user_id),
                "tenant_id": str(auth.tenant_id),
                "roles": sorted(auth.roles),
                "permissions": sorted(auth.permissions),
                "token_id": auth.token_id,
            },
            separators=(",", ":"),
        ),
    )
    return {"ticket": ticket, "expires_in_seconds": STT_TICKET_TTL_SECONDS}


async def _authenticate_stt_ticket(ticket: str, redis_client: Any) -> AuthContext:
    if not ticket or len(ticket) > 128:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The STT WebSocket ticket is invalid or expired.",
            status_code=401,
        )

    raw = await redis_client.eval(
        _CONSUME_TICKET_SCRIPT,
        1,
        f"{STT_TICKET_PREFIX}{ticket}",
    )
    if raw is None:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The STT WebSocket ticket is invalid or expired.",
            status_code=401,
        )

    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("ticket payload must be an object")
        auth = AuthContext(
            user_id=uuid.UUID(str(payload["user_id"])),
            tenant_id=uuid.UUID(str(payload["tenant_id"])),
            roles=frozenset(str(role) for role in payload.get("roles", [])),
            permissions=frozenset(str(permission) for permission in payload.get("permissions", [])),
            token_id=str(payload.get("token_id") or "stt-ticket"),
        )
        _require_websocket_permissions(auth)
        return auth
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The STT WebSocket ticket is invalid.",
            status_code=401,
        ) from exc


@router.websocket("/stream")
async def stt_stream_websocket(websocket: WebSocket) -> None:
    """Stream 16 kHz mono PCM16 frames to sherpa-onnx and emit interim/final transcripts."""
    db = None
    redis_client = None
    try:
        settings = get_settings()
        ticket = str(websocket.query_params.get("ticket") or "").strip()
        if ticket:
            redis_client = aioredis.from_url(  # type: ignore[no-untyped-call]
                settings.redis_url, decode_responses=True
            )
            await _authenticate_stt_ticket(ticket, redis_client)
        else:
            db = SessionLocal()
            auth = await _authenticate_websocket_auth_context(
                websocket,
                db=db,
                settings=settings,
            )
            _require_websocket_permissions(auth)

        await websocket.accept()

        try:
            recognizer = await asyncio.to_thread(get_online_recognizer)
        except SttUnavailableError as exc:
            await websocket.send_json(
                {"type": "error", "code": "STT_UNAVAILABLE", "message": str(exc)}
            )
            await websocket.close(code=4503)
            return

        session = StreamingSttSession(recognizer)
        await websocket.send_json({"type": "ready", "sample_rate": STT_SAMPLE_RATE})

        while True:
            message = await asyncio.wait_for(websocket.receive(), timeout=120)
            msg_type = message.get("type")
            if msg_type == "websocket.disconnect":
                break

            raw_bytes = message.get("bytes")
            if isinstance(raw_bytes, bytes | bytearray):
                if len(raw_bytes) > MAX_PCM_CHUNK_BYTES:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": "CHUNK_TOO_LARGE",
                            "message": "Audio chunk exceeds maximum allowed size.",
                        }
                    )
                    continue
                events = await asyncio.to_thread(session.feed_pcm16, bytes(raw_bytes))
                for kind, text in events:
                    await websocket.send_json({"type": kind, "text": text})
                continue

            raw_text = message.get("text")
            if isinstance(raw_text, str):
                try:
                    control = json.loads(raw_text)
                except json.JSONDecodeError:
                    continue
                action = str(control.get("type") or "").strip().lower()
                if action in {"stop", "flush"}:
                    events = await asyncio.to_thread(session.flush)
                    for kind, text in events:
                        await websocket.send_json({"type": kind, "text": text})
                    if action == "stop":
                        await websocket.send_json({"type": "stopped"})
                        break

    except ApiError as exc:
        logger.info("DeepSpace STT WebSocket rejected: %s", exc.code)
        try:
            await websocket.close(code=4401 if exc.status_code == 401 else 4403)
        except Exception:  # noqa: BLE001
            logger.debug("DeepSpace STT WebSocket rejection close failed", exc_info=True)
    except TimeoutError:
        try:
            await websocket.close(code=1000)
        except Exception:  # noqa: BLE001
            pass
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        logger.exception("Error in DeepSpace STT WebSocket stream")
        try:
            await websocket.close(code=1011)
        except Exception:  # noqa: BLE001
            pass
    finally:
        if redis_client is not None:
            try:
                await redis_client.aclose()
            except Exception:  # noqa: BLE001
                pass
        if db is not None:
            db.close()
