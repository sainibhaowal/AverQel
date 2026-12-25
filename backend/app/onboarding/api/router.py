"""FastAPI router for AverQel first-steps onboarding checklist."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.infra.database.session import get_db
from app.onboarding.services.checklist import build_onboarding_checklist

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


class OnboardingStepResponse(BaseModel):
    key: str
    title: str
    description: str
    href: str
    completed: bool

    model_config = ConfigDict(extra="forbid")


class OnboardingChecklistResponse(BaseModel):
    completed_count: int
    total_count: int
    progress_percent: int
    all_completed: bool
    steps: list[OnboardingStepResponse]

    model_config = ConfigDict(extra="forbid")


@router.get("/checklist", response_model=OnboardingChecklistResponse)
def get_onboarding_checklist(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> OnboardingChecklistResponse:
    data: dict[str, Any] = build_onboarding_checklist(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    return OnboardingChecklistResponse.model_validate(data)
