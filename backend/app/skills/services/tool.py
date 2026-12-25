"""Stage 3 Just-In-Time (JIT) ``load_skill(slug)`` tool for DeepSpace and Aevora.

Lets the model explicitly pull the full ``SKILL.md`` instruction body mid-turn
only when needed, keeping prompt context minimal even with hundreds of skills.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.skills.services.prompt_injection import _load_enabled_parsed_skills
from app.skills.services.semantic import hybrid_retrieve_skills

LOAD_SKILL_TOOL_NAME = "load_skill"

LOAD_SKILL_TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": LOAD_SKILL_TOOL_NAME,
        "description": (
            "Load the full SKILL.md instruction recipe for an enabled AverQel skill "
            "on demand when it matches the user's task."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "slug": {
                    "type": "string",
                    "description": "Exact slug of the enabled skill (e.g. 'create-pdf', 'inbox-cleanup').",
                }
            },
            "required": ["slug"],
            "additionalProperties": False,
        },
    },
}


def execute_load_skill(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    slug: str,
) -> dict[str, Any]:
    """Load one enabled skill's full ``SKILL.md`` body scoped to the authenticated user."""
    normalized = (slug or "").strip().lower()
    if not normalized:
        return {"ok": False, "error": "A skill slug is required."}

    enabled = _load_enabled_parsed_skills(db, tenant_id=tenant_id, user_id=user_id)
    match = next((skill for skill in enabled if skill.slug == normalized), None)
    if match is None:
        return {
            "ok": False,
            "error": f"Skill '{normalized}' is not found or is disabled.",
        }
    return {
        "ok": True,
        "slug": match.slug,
        "name": match.name,
        "category": match.category,
        "version": match.version,
        "description": match.description,
        "instructions": match.body,
    }


def search_skills_index(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    query: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Return lightweight ranked skill matches (no full bodies) for JIT discovery."""
    enabled = _load_enabled_parsed_skills(db, tenant_id=tenant_id, user_id=user_id)
    matches = hybrid_retrieve_skills(enabled, query, top_k=max(1, min(limit, 20)))
    return [
        {
            "slug": item.skill.slug,
            "name": item.skill.name,
            "description": item.skill.description,
            "category": item.skill.category,
            "score": item.score,
        }
        for item in matches
    ]
