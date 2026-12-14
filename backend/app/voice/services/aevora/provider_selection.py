"""Provider selection, live ticket authentication, and safe error helpers for Aevora."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.providers.repositories.configs import ProviderConfigsRepository
from app.providers.services.voice_api_provider import VOICE_PROVIDER_TYPES
from app.voice.services.aevora.constants import (
    _CONSUME_TICKET_SCRIPT,
    VOICE_LIVE_TICKET_PREFIX,
)


def _select_voice_provider(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    provider_id: uuid.UUID | None,
) -> Any:
    repo = ProviderConfigsRepository(db)
    if provider_id is not None:
        provider = repo.get_accessible_by_id(
            tenant_id=tenant_id,
            provider_config_id=provider_id,
            owner_user_id=user_id,
        )
        if provider is None or not provider.enabled:
            raise ApiError(
                code="VOICE_PROVIDER_NOT_FOUND",
                message="Selected Voice API provider was not found or is disabled.",
                status_code=404,
            )
        return provider

    providers = repo.list_by_tenant(tenant_id=tenant_id, owner_user_id=user_id)
    for provider in providers:
        if not provider.enabled:
            continue
        is_voice = provider.provider_type in (
            VOICE_PROVIDER_TYPES | {"groq", "lmstudio", "ollama"}
        ) or bool(dict(provider.metadata_json or {}).get("supports_voice"))
        if is_voice:
            return provider

    raise ApiError(
        code="VOICE_PROVIDER_UNCONFIGURED",
        message="No Voice API provider is configured. Add Gemini Live, OpenAI Live, or Cartesia in Settings.",
        status_code=400,
    )


async def _authenticate_voice_live_ticket(
    ticket: str, redis_client: Any
) -> AuthContext:
    if not ticket or len(ticket) > 128:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The live voice WebSocket ticket is invalid or expired.",
            status_code=401,
        )
    raw = await redis_client.eval(
        _CONSUME_TICKET_SCRIPT,
        1,
        f"{VOICE_LIVE_TICKET_PREFIX}{ticket}",
    )
    if raw is None:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The live voice WebSocket ticket is invalid or expired.",
            status_code=401,
        )
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("ticket payload must be an object")
        return AuthContext(
            user_id=uuid.UUID(str(payload["user_id"])),
            tenant_id=uuid.UUID(str(payload["tenant_id"])),
            roles=frozenset(str(role) for role in payload.get("roles", [])),
            permissions=frozenset(
                str(permission) for permission in payload.get("permissions", [])
            ),
            token_id=str(payload.get("token_id") or "voice-live-ticket"),
        )
    except Exception as exc:  # noqa: BLE001
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The live voice WebSocket ticket is invalid.",
            status_code=401,
        ) from exc


async def _send_voice_error_and_close(
    websocket: WebSocket,
    *,
    message: str,
    code: int,
    reason: str,
    stage: str | None = None,
) -> None:
    """Send a useful stream error, then always attempt the WebSocket close frame."""
    try:
        payload: dict[str, Any] = {"type": "error", "message": message}
        if stage:
            payload["stage"] = stage
        await websocket.send_json(payload)
    except Exception:  # noqa: BLE001
        pass
    try:
        await websocket.close(code=code, reason=reason)
    except Exception:  # noqa: BLE001
        pass


def _safe_pipeline_error_detail(error: BaseException, *, limit: int = 480) -> str:
    """Keep provider diagnostics useful without forwarding credentials or huge bodies."""
    detail = str(error).strip() or type(error).__name__
    detail = re.sub(
        r"(?i)(authorization\s*[:=]\s*(?:bearer|token)\s+)[^\s,;]+",
        r"\1[redacted]",
        detail,
    )
    detail = re.sub(
        r"(?i)([?&](?:key|api[_-]?key|token|access_token|authorization)=)[^&\s]+",
        r"\1[redacted]",
        detail,
    )
    detail = re.sub(r"\b(?:sk|key)-[A-Za-z0-9_-]{12,}\b", "[redacted]", detail)
    return detail[:limit]


class _PipelineStageError(RuntimeError):
    def __init__(self, stage: str, provider: str, model: str, detail: str) -> None:
        self.stage = stage
        self.provider = provider
        self.model = model
        super().__init__(detail)
