"""Dynamic prompt formatter injecting matching Agent Skill bodies into AverQel assistants.

- When ``user_query`` is supplied (DeepSpace, Query, live turns), runs the fast
  in-memory ``retrieve_relevant_skills`` matcher across ALL enabled skills
  (including 100+ custom/GitHub skills) and injects the **full SKILL.md recipe
  body** for the top matches (up to ``MAX_ACTIVE_BODY_CHARS``).
- When ``user_query`` is omitted (e.g. Aevora session initialization), returns
  a compact catalog of enabled skills so the assistant stays aware of them
  without bloating the context window.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.skills.builtin import load_builtin_skills
from app.skills.models.skill import AgentSkill
from app.skills.parser import ParsedSkill, parse_skill_markdown
from app.skills.services.retriever import DEFAULT_TOP_K
from app.skills.services.semantic import hybrid_retrieve_skills

logger = logging.getLogger(__name__)

MAX_CATALOG_PROMPT_CHARS = 2_400
MAX_CATALOG_SKILLS = 24
MAX_ACTIVE_BODY_CHARS = 6_000


def _load_enabled_parsed_skills(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> list[ParsedSkill]:
    """Load every enabled built-in and user-installed skill for this owner."""
    set_db_tenant_context(db, tenant_id)
    set_db_user_context(db, user_id)
    rows = (
        db.execute(
            select(AgentSkill).where(
                AgentSkill.tenant_id == tenant_id,
                AgentSkill.user_id == user_id,
            )
        )
        .scalars()
        .all()
    )
    by_slug = {row.slug: row for row in rows}
    enabled: list[ParsedSkill] = []
    seen: set[str] = set()

    for builtin in load_builtin_skills():
        override = by_slug.get(builtin.slug)
        if override is None or override.enabled:
            enabled.append(builtin)
        seen.add(builtin.slug)

    for slug, row in sorted(by_slug.items()):
        if slug in seen or not row.enabled:
            continue
        try:
            enabled.append(parse_skill_markdown(row.content_md, fallback_slug=slug))
        except ValueError:
            continue
    return enabled


def format_enabled_skills_prompt(
    db: Session | None,
    tenant_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    *,
    user_query: str | None = None,
    top_k: int = DEFAULT_TOP_K,
    query_embedding: Sequence[float] | None = None,
    skill_embeddings: Mapping[str, Sequence[float]] | None = None,
) -> str:
    """Return full matching ``SKILL.md`` recipes for ``user_query``, or a compact catalog.

    Fails closed to an empty string so chat, query, and voice turns never break
    if the skills table is unavailable.
    """
    if db is None or tenant_id is None or user_id is None:
        return ""
    try:
        enabled = _load_enabled_parsed_skills(db, tenant_id=tenant_id, user_id=user_id)
        if not enabled:
            return ""

        # Dynamic full-body retrieval when we know what the user just asked.
        if user_query and user_query.strip():
            matches = hybrid_retrieve_skills(
                enabled,
                user_query,
                query_embedding=query_embedding,
                skill_embeddings=skill_embeddings,
                top_k=top_k,
            )
            if not matches:
                return ""
            sections: list[str] = [
                "Active AverQel Skills (auto-selected for this request — follow these instructions directly):"
            ]
            total_chars = len(sections[0])
            for match in matches:
                skill = match.skill
                header = f"### Skill: {skill.name} [{skill.slug}]\n"
                remaining = MAX_ACTIVE_BODY_CHARS - total_chars - len(header) - 2
                if remaining <= 120:
                    break
                body = skill.body.strip()
                if len(body) > remaining:
                    body = body[:remaining].rstrip() + "\n..."
                block = f"{header}{body}"
                sections.append(block)
                total_chars += len(block) + 2
            return "\n\n".join(sections) if len(sections) > 1 else ""

        # Fallback compact catalog (e.g. voice session bootstrap before turn text arrives).
        lines = ["Enabled AverQel Skills (apply the matching recipe when relevant):"]
        total_chars = len(lines[0])
        for skill in enabled[:MAX_CATALOG_SKILLS]:
            entry = f"- [{skill.slug}] {skill.name}: {skill.description}"
            if total_chars + len(entry) + 1 > MAX_CATALOG_PROMPT_CHARS:
                break
            lines.append(entry)
            total_chars += len(entry) + 1
        return "\n".join(lines) if len(lines) > 1 else ""
    except Exception:  # noqa: BLE001 - prompt enrichment must never block assistant turns
        logger.debug("Enabled skills prompt enrichment skipped", exc_info=True)
        return ""
