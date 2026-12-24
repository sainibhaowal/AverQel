"""Shared HTTP endpoints for browser approval and site management."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.browser.services.policy import BrowserPolicyError
from app.browser.services.service import BrowserApprovalError, BrowserAutomationService
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.infra.database.session import get_db

BrowserProduct = Literal["deepspace", "aevora"]


class BrowserApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str = Field(pattern="^(approved|denied)$")
    note: str | None = Field(default=None, max_length=1000)


router = APIRouter(prefix="/browser", tags=["browser"])


@router.get(
    "/approvals",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_pending_browser_approvals(
    product: Annotated[BrowserProduct | None, Query()] = None,
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, list[dict[str, Any]]]:
    service = BrowserAutomationService(db, settings)
    return {
        "items": service.list_pending_approvals(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product=product,
            conversation_id=conversation_id,
        )
    }


@router.post(
    "/approvals/{approval_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def resolve_pending_browser_approval(
    approval_id: str,
    payload: BrowserApprovalDecisionRequest,
    product: Annotated[BrowserProduct | None, Query()] = None,
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    service = BrowserAutomationService(db, settings)
    try:
        return await service.resolve_approval(
            approval_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            decision=payload.decision,
            note=payload.note,
            product=product,
            conversation_id=conversation_id,
        )
    except BrowserApprovalError as exc:
        raise ApiError(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
        ) from exc


@router.get(
    "/sites",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_browser_sites(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, list[dict[str, Any]]]:
    service = BrowserAutomationService(db, settings)
    return {
        "items": service.list_sites(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
    }


@router.delete(
    "/sites/{site}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def revoke_browser_site(
    site: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    service = BrowserAutomationService(db, settings)
    try:
        return await service.revoke_site(
            site,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
    except BrowserPolicyError as exc:
        raise ApiError(
            code="VALIDATION_ERROR",
            message=str(exc),
            status_code=400,
        ) from exc


class BrowserSessionOpenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=4, max_length=2048)


class BrowserSessionInputRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["click", "type", "key", "scroll", "back", "forward", "reload"]
    x: float | None = Field(default=None, ge=0.0, le=1.0)
    y: float | None = Field(default=None, ge=0.0, le=1.0)
    text: str | None = Field(default=None, max_length=2000)
    key: str | None = Field(default=None, max_length=32)
    delta_x: float | None = Field(default=None, ge=-2000.0, le=2000.0)
    delta_y: float | None = Field(default=None, ge=-2000.0, le=2000.0)


@router.get(
    "/session",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_browser_session_state(
    product: Annotated[BrowserProduct, Query()] = "deepspace",
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    service = BrowserAutomationService(db, settings)
    return await service.get_session_state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        product=product,
        conversation_id=conversation_id,
    )


@router.post(
    "/session/open",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def open_browser_session_url(
    payload: BrowserSessionOpenRequest,
    product: Annotated[BrowserProduct, Query()] = "deepspace",
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    from app.browser.services.service import BrowserAutomationError

    service = BrowserAutomationService(db, settings)
    raw = payload.url.strip()
    if not raw.startswith(("https://", "http://")):
        raw = f"https://{raw}"
    try:
        return await service.panel_open_url(
            raw,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product=product,
            conversation_id=conversation_id,
        )
    except BrowserPolicyError as exc:
        raise ApiError(code="VALIDATION_ERROR", message=str(exc), status_code=400) from exc
    except BrowserAutomationError as exc:
        raise ApiError(code=exc.code, message=exc.message, status_code=400) from exc


@router.get(
    "/session/frame",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_browser_session_frame(
    product: Annotated[BrowserProduct, Query()] = "deepspace",
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    width: Annotated[int | None, Query(ge=360, le=1920)] = None,
    height: Annotated[int | None, Query(ge=360, le=1600)] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    from urllib.parse import quote

    from app.browser.services.service import BrowserAutomationError

    service = BrowserAutomationService(db, settings)
    try:
        jpeg, safe_url, safe_title = await service.panel_frame(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product=product,
            conversation_id=conversation_id,
            width=width,
            height=height,
        )
    except BrowserAutomationError as exc:
        status = 404 if exc.code == "session_not_found" else 502
        raise ApiError(code=exc.code, message=exc.message, status_code=status) from exc
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "X-Browser-Url": quote(safe_url, safe=""),
            "X-Browser-Title": quote(safe_title, safe=""),
        },
    )


@router.post(
    "/session/input",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def send_browser_session_input(
    payload: BrowserSessionInputRequest,
    product: Annotated[BrowserProduct, Query()] = "deepspace",
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    from app.browser.services.service import BrowserAutomationError

    service = BrowserAutomationService(db, settings)
    try:
        return await service.panel_input(
            payload.model_dump(exclude_none=True),
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product=product,
            conversation_id=conversation_id,
        )
    except BrowserAutomationError as exc:
        status = 404 if exc.code == "session_not_found" else 400
        raise ApiError(code=exc.code, message=exc.message, status_code=status) from exc


@router.delete(
    "/session",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def close_browser_session(
    product: Annotated[BrowserProduct, Query()] = "deepspace",
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    service = BrowserAutomationService(db, settings)
    return await service.panel_close(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        product=product,
        conversation_id=conversation_id,
    )
