"""Unified registry combining bundled built-in skills and user-owned ``SKILL.md`` rows."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.skills.builtin import get_builtin_skill, load_builtin_skills
from app.skills.models.skill import AgentSkill
from app.skills.parser import ParsedSkill, parse_skill_markdown, render_skill_markdown
from app.skills.schemas.skills import (
    SkillCreateRequest,
    SkillDetail,
    SkillListResponse,
    SkillSource,
    SkillSummary,
    SkillUpdateRequest,
)


class SkillsRegistryService:
    """Tenant- and user-scoped service for listing, toggling, creating, and deleting skills."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _bind_owner(self, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)

    def _user_rows(self, tenant_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, AgentSkill]:
        self._bind_owner(tenant_id, user_id)
        rows = (
            self.db.execute(
                select(AgentSkill).where(
                    AgentSkill.tenant_id == tenant_id,
                    AgentSkill.user_id == user_id,
                )
            )
            .scalars()
            .all()
        )
        return {row.slug: row for row in rows}

    @staticmethod
    def _summary_from_builtin(
        builtin: ParsedSkill,
        override: AgentSkill | None = None,
    ) -> SkillSummary:
        return SkillSummary(
            slug=builtin.slug,
            name=builtin.name,
            description=builtin.description,
            category=builtin.category,
            tags=list(builtin.tags),
            version=builtin.version,
            source="builtin",
            source_url=None,
            enabled=override.enabled if override is not None else True,
            is_builtin=True,
            updated_at=override.updated_at if override is not None else None,
        )

    @staticmethod
    def _summary_from_row(row: AgentSkill) -> SkillSummary:
        source: SkillSource = (
            "github"
            if row.source == "github"
            else ("builtin" if row.source == "builtin" else "custom")
        )
        return SkillSummary(
            slug=row.slug,
            name=row.name,
            description=row.description,
            category=row.category,
            tags=list(row.tags or []),
            version=row.version,
            source=source,
            source_url=row.source_url,
            enabled=row.enabled,
            is_builtin=row.source == "builtin",
            updated_at=row.updated_at,
        )

    def list_skills(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> SkillListResponse:
        rows = self._user_rows(tenant_id, user_id)
        items: list[SkillSummary] = []
        seen: set[str] = set()
        for builtin in load_builtin_skills():
            items.append(self._summary_from_builtin(builtin, rows.get(builtin.slug)))
            seen.add(builtin.slug)
        for slug, row in sorted(rows.items()):
            if slug in seen:
                continue
            items.append(self._summary_from_row(row))
        enabled_count = sum(1 for item in items if item.enabled)
        return SkillListResponse(items=items, total=len(items), enabled_count=enabled_count)

    def get_skill(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, slug: str) -> SkillDetail:
        rows = self._user_rows(tenant_id, user_id)
        row = rows.get(slug)
        builtin = get_builtin_skill(slug)
        if builtin is not None:
            summary = self._summary_from_builtin(builtin, row)
            return SkillDetail(
                **summary.model_dump(),
                body=builtin.body,
                content_md=builtin.raw_content,
            )
        if row is None:
            raise ApiError(code="SKILL_NOT_FOUND", message="Skill not found.", status_code=404)
        parsed = parse_skill_markdown(row.content_md, fallback_slug=row.slug)
        summary = self._summary_from_row(row)
        return SkillDetail(
            **summary.model_dump(),
            body=parsed.body,
            content_md=row.content_md,
        )

    def create_custom_skill(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: SkillCreateRequest,
    ) -> SkillDetail:
        raw_md = (payload.content_md or "").strip()
        if not raw_md:
            if not (payload.name and payload.body):
                raise ApiError(
                    code="INVALID_SKILL",
                    message="Provide either full SKILL.md content or both name and body.",
                    status_code=422,
                )
            raw_md = render_skill_markdown(
                name=payload.name,
                description=(payload.description or payload.name).strip(),
                body=payload.body,
                category=payload.category or "general",
                tags=payload.tags,
                version=payload.version or "1.0.0",
            )
        try:
            parsed = parse_skill_markdown(raw_md)
        except ValueError as exc:
            raise ApiError(code="INVALID_SKILL", message=str(exc), status_code=422) from exc

        if get_builtin_skill(parsed.slug) is not None:
            raise ApiError(
                code="SKILL_SLUG_RESERVED",
                message=f"Slug '{parsed.slug}' belongs to a built-in skill.",
                status_code=409,
            )

        return self._upsert_user_skill(
            tenant_id=tenant_id,
            user_id=user_id,
            parsed=parsed,
            source="custom",
            source_url=None,
            enabled=payload.enabled,
        )

    def install_parsed_github_skill(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        source_url: str,
        parsed: ParsedSkill,
        enabled: bool = True,
    ) -> SkillDetail:
        if get_builtin_skill(parsed.slug) is not None:
            raise ApiError(
                code="SKILL_SLUG_RESERVED",
                message=f"Slug '{parsed.slug}' belongs to a built-in skill.",
                status_code=409,
            )
        return self._upsert_user_skill(
            tenant_id=tenant_id,
            user_id=user_id,
            parsed=parsed,
            source="github",
            source_url=source_url,
            enabled=enabled,
        )

    def _upsert_user_skill(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        parsed: ParsedSkill,
        source: SkillSource,
        source_url: str | None,
        enabled: bool,
    ) -> SkillDetail:
        self._bind_owner(tenant_id, user_id)
        existing = self.db.execute(
            select(AgentSkill).where(
                AgentSkill.tenant_id == tenant_id,
                AgentSkill.user_id == user_id,
                AgentSkill.slug == parsed.slug,
            )
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        if existing is None:
            row = AgentSkill(
                tenant_id=tenant_id,
                user_id=user_id,
                slug=parsed.slug,
                name=parsed.name,
                description=parsed.description,
                category=parsed.category,
                tags=list(parsed.tags),
                version=parsed.version,
                source=source,
                source_url=source_url,
                content_md=parsed.raw_content,
                enabled=enabled,
                created_at=now,
                updated_at=now,
            )
            self.db.add(row)
        else:
            existing.name = parsed.name
            existing.description = parsed.description
            existing.category = parsed.category
            existing.tags = list(parsed.tags)
            existing.version = parsed.version
            existing.source = source
            existing.source_url = source_url
            existing.content_md = parsed.raw_content
            existing.enabled = enabled
            existing.updated_at = now
            row = existing
        self.db.commit()
        self.db.refresh(row)
        summary = self._summary_from_row(row)
        return SkillDetail(**summary.model_dump(), body=parsed.body, content_md=row.content_md)

    def update_skill(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        slug: str,
        payload: SkillUpdateRequest,
    ) -> SkillDetail:
        self._bind_owner(tenant_id, user_id)
        builtin = get_builtin_skill(slug)
        row = self.db.execute(
            select(AgentSkill).where(
                AgentSkill.tenant_id == tenant_id,
                AgentSkill.user_id == user_id,
                AgentSkill.slug == slug,
            )
        ).scalar_one_or_none()

        if builtin is not None:
            # Built-in skills store only the enable/disable override row.
            next_enabled = payload.enabled if payload.enabled is not None else True
            now = datetime.now(UTC)
            if row is None:
                row = AgentSkill(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    slug=builtin.slug,
                    name=builtin.name,
                    description=builtin.description,
                    category=builtin.category,
                    tags=list(builtin.tags),
                    version=builtin.version,
                    source="builtin",
                    source_url=None,
                    content_md=builtin.raw_content,
                    enabled=next_enabled,
                    created_at=now,
                    updated_at=now,
                )
                self.db.add(row)
            else:
                row.enabled = next_enabled
                row.updated_at = now
            self.db.commit()
            self.db.refresh(row)
            summary = self._summary_from_builtin(builtin, row)
            return SkillDetail(
                **summary.model_dump(),
                body=builtin.body,
                content_md=builtin.raw_content,
            )

        if row is None:
            raise ApiError(code="SKILL_NOT_FOUND", message="Skill not found.", status_code=404)
        if payload.content_md is not None:
            try:
                parsed = parse_skill_markdown(payload.content_md, fallback_slug=row.slug)
            except ValueError as exc:
                raise ApiError(code="INVALID_SKILL", message=str(exc), status_code=422) from exc
            row.name = parsed.name
            row.description = parsed.description
            row.category = parsed.category
            row.tags = list(parsed.tags)
            row.version = parsed.version
            row.content_md = parsed.raw_content
        if payload.enabled is not None:
            row.enabled = payload.enabled
        row.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(row)
        parsed = parse_skill_markdown(row.content_md, fallback_slug=row.slug)
        summary = self._summary_from_row(row)
        return SkillDetail(**summary.model_dump(), body=parsed.body, content_md=row.content_md)

    def delete_skill(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, slug: str) -> None:
        if get_builtin_skill(slug) is not None:
            raise ApiError(
                code="SKILL_BUILTIN_PROTECTED",
                message="Built-in skills cannot be deleted. Disable them instead.",
                status_code=400,
            )
        self._bind_owner(tenant_id, user_id)
        row = self.db.execute(
            select(AgentSkill).where(
                AgentSkill.tenant_id == tenant_id,
                AgentSkill.user_id == user_id,
                AgentSkill.slug == slug,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ApiError(code="SKILL_NOT_FOUND", message="Skill not found.", status_code=404)
        self.db.delete(row)
        self.db.commit()
