"""FastAPI router for AverQel Agent Skills (``SKILL.md``)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.errors import ApiError
from app.infra.database.session import get_db
from app.skills.schemas.skills import (
    SkillCreateRequest,
    SkillDetail,
    SkillGitHubInstallRequest,
    SkillListResponse,
    SkillUpdateRequest,
)
from app.skills.services.github_installer import fetch_and_parse_github_skill
from app.skills.services.registry import SkillsRegistryService
from app.skills.services.tool import search_skills_index

router = APIRouter(prefix="/skills", tags=["skills"])


def get_skills_service(db: Session = Depends(get_db)) -> SkillsRegistryService:
    return SkillsRegistryService(db)


@router.get("", response_model=SkillListResponse)
def list_skills(
    auth: AuthContext = Depends(get_auth_context),
    svc: SkillsRegistryService = Depends(get_skills_service),
) -> SkillListResponse:
    return svc.list_skills(tenant_id=auth.tenant_id, user_id=auth.user_id)


@router.get("/search")
def search_skills(
    q: str = Query(..., min_length=1, max_length=400),
    limit: int = Query(default=5, ge=1, le=20),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Fast JIT skill search returning ranked compact matches (no full bodies)."""
    items = search_skills_index(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        query=q,
        limit=limit,
    )
    return {"query": q, "items": items}


@router.get("/{slug}", response_model=SkillDetail)
def get_skill(
    slug: str,
    auth: AuthContext = Depends(get_auth_context),
    svc: SkillsRegistryService = Depends(get_skills_service),
) -> SkillDetail:
    return svc.get_skill(tenant_id=auth.tenant_id, user_id=auth.user_id, slug=slug)


@router.post("", response_model=SkillDetail, status_code=status.HTTP_201_CREATED)
def create_skill(
    payload: SkillCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    svc: SkillsRegistryService = Depends(get_skills_service),
) -> SkillDetail:
    return svc.create_custom_skill(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        payload=payload,
    )


@router.post("/install-github", response_model=SkillDetail, status_code=status.HTTP_201_CREATED)
async def install_github_skill(
    payload: SkillGitHubInstallRequest,
    auth: AuthContext = Depends(get_auth_context),
    svc: SkillsRegistryService = Depends(get_skills_service),
) -> SkillDetail:
    try:
        normalized_url, parsed = await fetch_and_parse_github_skill(payload.url)
    except ValueError as exc:
        raise ApiError(code="INVALID_GITHUB_SKILL", message=str(exc), status_code=422) from exc
    return svc.install_parsed_github_skill(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        source_url=normalized_url,
        parsed=parsed,
        enabled=payload.enabled,
    )


@router.patch("/{slug}", response_model=SkillDetail)
def update_skill(
    slug: str,
    payload: SkillUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    svc: SkillsRegistryService = Depends(get_skills_service),
) -> SkillDetail:
    return svc.update_skill(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        slug=slug,
        payload=payload,
    )


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def delete_skill(
    slug: str,
    auth: AuthContext = Depends(get_auth_context),
    svc: SkillsRegistryService = Depends(get_skills_service),
) -> Response:
    svc.delete_skill(tenant_id=auth.tenant_id, user_id=auth.user_id, slug=slug)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
