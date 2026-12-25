"""Aevora identity and session management HTTP endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.errors import ApiError
from app.infra.database.session import get_db
from app.voice.schemas.aevora import (
    AevoraSessionCreateRequest,
    AevoraSessionUpdateRequest,
    VoiceIdentityResponse,
)
from app.voice.services.aevora.core.constants import (
    AEVORA_NAME,
    AEVORA_SYSTEM_IDENTITY,
    VOICE_LIVE_TICKET_TTL_SECONDS,
)

router = APIRouter()


@router.get("/identity", response_model=VoiceIdentityResponse)
def get_voice_identity(
    _: AuthContext = Depends(get_auth_context),
) -> VoiceIdentityResponse:
    """Return Aevora's canonical voice assistant identity."""
    return VoiceIdentityResponse(
        name=AEVORA_NAME,
        system_instruction=AEVORA_SYSTEM_IDENTITY,
        ticket_ttl_seconds=VOICE_LIVE_TICKET_TTL_SECONDS,
    )


@router.get("/sessions", dependencies=[Depends(require_permissions("queries:run"))])
def list_aevora_sessions(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, Any]]]:
    from app.voice.api import aevora as aevora_api

    store = aevora_api.AevoraSessionStore(
        db, aevora_api.get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id
    )
    return {"items": store.list_sessions()}


@router.post("/sessions", dependencies=[Depends(require_permissions("queries:run"))])
def create_aevora_session(
    payload: AevoraSessionCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.voice.api import aevora as aevora_api

    store = aevora_api.AevoraSessionStore(
        db, aevora_api.get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id
    )
    return store.create_session(
        title=payload.title or "New Aevora Session",
        provider_id=payload.provider_id,
        model=payload.model,
    )


@router.patch(
    "/sessions/{session_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def update_aevora_session(
    session_id: str,
    payload: AevoraSessionUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.voice.api import aevora as aevora_api

    store = aevora_api.AevoraSessionStore(
        db, aevora_api.get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id
    )
    updated = store.update_session(
        session_id,
        title=payload.title,
        pinned=payload.pinned,
        provider_id=payload.provider_id,
        model=payload.model,
        messages=payload.messages,
    )
    if updated is None:
        raise ApiError(
            code="AEVORA_SESSION_NOT_FOUND", message="Session not found.", status_code=404
        )
    return updated


@router.delete(
    "/sessions/{session_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def delete_aevora_session(
    session_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    from app.voice.api import aevora as aevora_api

    store = aevora_api.AevoraSessionStore(
        db, aevora_api.get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id
    )
    if not store.delete_session(session_id):
        raise ApiError(
            code="AEVORA_SESSION_NOT_FOUND", message="Session not found.", status_code=404
        )
    return {"deleted": True}
