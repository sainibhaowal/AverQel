"""Computes live user onboarding progress directly from existing workspace tables."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.automations.models.automation import Automation
from app.integrations.models.mcp_server import MCPServer
from app.notifications.models.user_notification_preference import UserNotificationPreference
from app.skills.builtin import load_builtin_skills
from app.skills.models.skill import AgentSkill
from app.workspace.models.workspace import WorkspaceTodo


@dataclass(frozen=True)
class OnboardingStep:
    key: str
    title: str
    description: str
    href: str
    completed: bool


def _safe_scalar_int(db: Session, stmt: Select[tuple[int]]) -> int:
    try:
        value = db.scalar(stmt)
        return int(value or 0)
    except Exception:  # noqa: BLE001 - degrade gracefully if a table is absent in partial tests
        return 0


def build_onboarding_checklist(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, object]:
    """Return live first-steps completion state for the signed-in user."""
    notif_prefs_count = _safe_scalar_int(
        db,
        select(func.count(UserNotificationPreference.user_id)).where(
            UserNotificationPreference.tenant_id == tenant_id,
            UserNotificationPreference.user_id == user_id,
        ),
    )
    connected_mcp_count = _safe_scalar_int(
        db,
        select(func.count(MCPServer.id)).where(
            MCPServer.tenant_id == tenant_id,
            MCPServer.user_id == user_id,
            MCPServer.status == "connected",
        ),
    )
    custom_skill_count = _safe_scalar_int(
        db,
        select(func.count(AgentSkill.id)).where(
            AgentSkill.tenant_id == tenant_id,
            AgentSkill.user_id == user_id,
            AgentSkill.enabled.is_(True),
        ),
    )
    todo_count = _safe_scalar_int(
        db,
        select(func.count(WorkspaceTodo.id)).where(
            WorkspaceTodo.tenant_id == tenant_id,
            WorkspaceTodo.user_id == user_id,
        ),
    )
    automation_count = _safe_scalar_int(
        db,
        select(func.count(Automation.id)).where(
            Automation.tenant_id == tenant_id,
            Automation.user_id == user_id,
            Automation.status != "deleted",
        ),
    )

    builtin_ready = len(load_builtin_skills()) > 0
    steps = [
        OnboardingStep(
            key="quiet_hours",
            title="Review Quiet Hours",
            description="Customize your local quiet window and urgent alert break-through.",
            href="/dashboard/settings/notifications",
            completed=notif_prefs_count > 0,
        ),
        OnboardingStep(
            key="connect_mcp",
            title="Connect a Mail or Calendar app",
            description="Unlocks zero-config Morning Inbox Triage and Meeting Briefing workflows.",
            href="/dashboard/mcp",
            completed=connected_mcp_count > 0,
        ),
        OnboardingStep(
            key="agent_skills",
            title="Explore Agent Skills",
            description="Enable built-in SKILL.md recipes or install your own from GitHub.",
            href="/dashboard/skills",
            completed=builtin_ready or custom_skill_count > 0,
        ),
        OnboardingStep(
            key="create_todo",
            title="Add your first Todo",
            description="Track tasks directly inside AverQel and your Daily Briefing.",
            href="/dashboard/todos",
            completed=todo_count > 0,
        ),
        OnboardingStep(
            key="automation_active",
            title="Set up an Automation",
            description="Schedule recurring briefings or event-driven DeepSpace workflows.",
            href="/dashboard/automations",
            completed=automation_count > 0,
        ),
    ]
    completed_count = sum(1 for step in steps if step.completed)
    total_count = len(steps)
    return {
        "completed_count": completed_count,
        "total_count": total_count,
        "progress_percent": int(round((completed_count / total_count) * 100)) if total_count else 0,
        "all_completed": completed_count == total_count,
        "steps": [
            {
                "key": s.key,
                "title": s.title,
                "description": s.description,
                "href": s.href,
                "completed": s.completed,
            }
            for s in steps
        ],
    }
