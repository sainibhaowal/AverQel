"""Aevora browser automation approval and site-management HTTP endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.browser.services.policy import BrowserPolicyError
from app.browser.services.service import BrowserApprovalError, BrowserAutomationService
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.infra.database.session import get_db
from app.voice.schemas.aevora import AevoraBrowserApprovalDecisionRequest

router = APIRouter()


@router.get(
    "/browser/approvals",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_browser_approvals(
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
            product="aevora",
            conversation_id=conversation_id,
        )
    }


@router.post(
    "/browser/approvals/{approval_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def resolve_browser_approval(
    approval_id: str,
    payload: AevoraBrowserApprovalDecisionRequest,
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
            product="aevora",
            conversation_id=conversation_id,
        )
    except BrowserApprovalError as exc:
        raise ApiError(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
        ) from exc


@router.get(
    "/browser/sites",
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
    "/browser/sites/{site}",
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
