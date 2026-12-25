"""MemoryService memory creation, updates, and deletion (12 methods)."""

from __future__ import annotations

from typing import Literal

from app.deepspace.memory.service._base import MemoryServiceMixinBase
from app.deepspace.memory.service.constants import (
    MEMORY_STATUS_ACTIVE,
    MEMORY_STATUS_PENDING,
    SESSION_MEMORY_RETENTION_DAYS,
    UTC,
    AgentMemory,
    AgentMemoryPreferences,
    Any,
    EmbeddingService,
    StorageLifecycleService,
    StorageQuotaService,
    datetime,
    get_settings,
    hashlib,
    select,
)


class MutationsMixin(MemoryServiceMixinBase):
    @staticmethod
    def _activity_timestamp(memory: AgentMemory) -> datetime | None:
        timestamp = memory.last_accessed_at or memory.updated_at or memory.created_at
        if timestamp is None:
            return None
        if timestamp.tzinfo is None:
            return timestamp.replace(tzinfo=UTC)
        return timestamp

    @staticmethod
    def _age_days(memory: AgentMemory, *, now: datetime) -> float:
        timestamp = MutationsMixin._activity_timestamp(memory)
        if timestamp is None:
            return 0.0
        return max(0.0, (now - timestamp).total_seconds() / 86400)

    @staticmethod
    def _retention_window_days(memory: AgentMemory) -> int | None:
        metadata = dict(memory.metadata_json or {})
        explicit = metadata.get("retention_days")
        if isinstance(explicit, int) and explicit > 0:
            return explicit
        if str(memory.scope or "user") == "session":
            return SESSION_MEMORY_RETENTION_DAYS
        return None

    @staticmethod
    def _memory_retention_state(memory: AgentMemory, *, now: datetime) -> str:
        retention_days = MutationsMixin._retention_window_days(memory)
        if retention_days is None:
            return "persistent"
        return "stale" if MutationsMixin._age_days(memory, now=now) > retention_days else "active"

    @staticmethod
    def _importance_from_inputs(
        *, key: str, value: str, tags: list[str] | None, explicit: float | None
    ) -> float:
        if explicit is not None:
            return max(0.0, min(1.0, float(explicit)))
        text = f"{key} {value}".lower()
        score = 0.45
        if any(term in text for term in ("always", "never", "prefer", "important")):
            score += 0.2
        if tags and any(tag in {"preference", "identity", "workflow"} for tag in tags):
            score += 0.2
        if len(value) > 240:
            score += 0.05
        return max(0.1, min(1.0, score))

    @staticmethod
    def _dedupe_key(memory: AgentMemory) -> str:
        if memory.content_hash:
            return str(memory.content_hash)
        scope = str(memory.scope or "user")
        return hashlib.sha256(
            "\n".join([memory.key.strip().lower(), memory.value.strip(), scope]).encode("utf-8")
        ).hexdigest()

    def _related_memory_ids(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str,
        value: str,
        tags: list[str] | None,
    ) -> list[str]:
        """Build small tenant-scoped graph links using safe lexical overlap."""
        current_tokens = self._tokenize(f"{key} {value} {' '.join(tags or [])}")
        if not current_tokens:
            return []
        rows = (
            self.db.execute(
                select(AgentMemory)
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    AgentMemory.user_id == user_id,
                    AgentMemory.scope == "user",
                    AgentMemory.status.in_((MEMORY_STATUS_ACTIVE, MEMORY_STATUS_PENDING)),
                )
                .order_by(AgentMemory.updated_at.desc())
                .limit(64)
            )
            .scalars()
            .all()
        )
        ranked: list[tuple[float, AgentMemory]] = []
        for memory in rows:
            metadata = dict(memory.metadata_json or {})
            other_tokens = self._tokenize(
                f"{memory.key} {memory.value} {' '.join(memory.tags or [])} "
                f"{' '.join(str(item) for item in metadata.get('entities', []))}"
            )
            overlap = len(current_tokens & other_tokens)
            if overlap:
                ranked.append((overlap / max(1, len(current_tokens)), memory))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [str(memory.id) for _score, memory in ranked[:8]]

    def _embed_text(
        self,
        text: str,
        *,
        tenant_id: str,
        user_id: str,
        input_type: Literal["query", "passage"] = "passage",
    ) -> tuple[list[float], dict[str, Any]]:
        settings = self.settings or get_settings()
        service = EmbeddingService(settings, self.db)
        result = service.embed_many_with_metadata(
            [text],
            tenant_id=self._uuid_or_none(tenant_id),
            actor_user_id=self._uuid_or_none(user_id),
            input_type=input_type,
        )
        vector = result.vectors[0]
        metadata = result.metadata
        return vector, {
            "provider": metadata.provider,
            "model": metadata.model,
            "fallback_used": metadata.fallback_used,
            "failure_code": metadata.failure_code,
        }

    @staticmethod
    def _uuid_or_none(value: str) -> Any | None:
        import uuid

        try:
            return uuid.UUID(str(value))
        except (TypeError, ValueError):
            return None

    def _touch_lifecycle_source(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_type: str,
        source_id: str,
        activity_kind: str,
        dependency_group_id: str | None = None,
    ) -> None:
        """Write only retention identity metadata for a successful memory/task mutation."""
        tenant_uuid = self._uuid_or_none(tenant_id)
        if tenant_uuid is None:
            # Legacy non-UUID test/storage identities remain conservatively
            # outside automatic lifecycle archive rather than being guessed.
            return
        StorageLifecycleService(self.db).touch_source(
            tenant_id=tenant_uuid,
            category="queues" if source_type == "agent_todo" else "memory",
            source_type=source_type,
            source_id=source_id,
            owner_user_id=self._uuid_or_none(user_id),
            dependency_group_id=dependency_group_id,
            activity_kind=activity_kind,
        )

    def _ensure_storage_capacity(
        self,
        *,
        tenant_id: str,
        user_id: str,
        additional_bytes: int,
        replacing_bytes: int = 0,
    ) -> None:
        tenant_uuid = self._uuid_or_none(tenant_id)
        if tenant_uuid is None:
            return
        StorageQuotaService(self.db).ensure_capacity(
            tenant_id=tenant_uuid,
            user_id=self._uuid_or_none(user_id),
            additional_bytes=additional_bytes,
            replacing_bytes=replacing_bytes,
        )

    async def get_preferences(self, *, tenant_id: str, user_id: str) -> dict[str, bool]:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        preferences = self.db.execute(
            select(AgentMemoryPreferences).where(
                AgentMemoryPreferences.tenant_id == tenant_id,
                AgentMemoryPreferences.user_id == user_id,
            )
        ).scalar_one_or_none()
        if preferences is None:
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=3,
            )
            preferences = AgentMemoryPreferences(tenant_id=tenant_id, user_id=user_id)
            self.db.add(preferences)
            self.db.flush()
            self._touch_lifecycle_source(
                tenant_id=tenant_id,
                user_id=user_id,
                source_type="memory_preferences",
                source_id=str(preferences.id),
                activity_kind="memory_preferences_created",
            )
            self.db.commit()
        return self._preferences_to_dict(preferences)
