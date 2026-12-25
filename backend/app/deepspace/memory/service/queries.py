"""MemoryService memory listing, search, and retrieval (13 methods)."""

from __future__ import annotations

from app.deepspace.memory.service._base import MemoryServiceMixinBase
from app.deepspace.memory.service.constants import (
    MEMORY_DECAY_HALF_LIFE_DAYS,
    MEMORY_STATUS_ACTIVE,
    UTC,
    AgentMemory,
    AgentMemoryPreferences,
    Any,
    and_,
    case,
    datetime,
    hashlib,
    math,
    or_,
    re,
)


class QueriesMixin(MemoryServiceMixinBase):
    @staticmethod
    def _normalize_owner_id(value: Any) -> str:
        return str(value)

    @staticmethod
    def _memory_to_dict(memory: AgentMemory) -> dict[str, Any]:
        return {
            "id": str(memory.id),
            "key": memory.key,
            "value": memory.value,
            "scope": memory.scope,
            "tags": list(memory.tags or []),
            "importance_score": float(memory.importance_score or 0.0),
            "confidence_score": float(memory.confidence_score or 0.0),
            "status": str(memory.status or MEMORY_STATUS_ACTIVE),
            "source": memory.source,
            "conversation_id": memory.conversation_id,
            "expires_at": memory.expires_at.isoformat() if memory.expires_at else None,
            "access_count": int(memory.access_count or 0),
            "last_accessed_at": (
                memory.last_accessed_at.isoformat() if memory.last_accessed_at else None
            ),
            "metadata": dict(memory.metadata_json or {}),
            "embedding_provider": memory.embedding_provider,
            "embedding_model": memory.embedding_model,
            "embedding_version": memory.embedding_version,
            "pgvector_ready": memory.embedding_vector is not None,
            "decay_score": None,
            "created_at": memory.created_at.isoformat() if memory.created_at else None,
            "updated_at": memory.updated_at.isoformat() if memory.updated_at else None,
        }

    @staticmethod
    def _active_memory_clause(*, now: datetime | None = None):
        now = now or datetime.now(UTC)
        return and_(
            AgentMemory.status == MEMORY_STATUS_ACTIVE,
            or_(AgentMemory.expires_at.is_(None), AgentMemory.expires_at > now),
        )

    @staticmethod
    def _accessible_memory_clause(*, user_id: str, conversation_id: str | None = None):
        user_scopes = AgentMemory.scope.in_(("user", "session"))
        user_owned = and_(AgentMemory.user_id == user_id, user_scopes)
        if conversation_id is not None:
            user_owned = and_(
                user_owned,
                or_(
                    AgentMemory.scope != "session",
                    AgentMemory.conversation_id == str(conversation_id),
                ),
            )
        return or_(user_owned, AgentMemory.scope == "global")

    @staticmethod
    def _preferences_to_dict(preferences: AgentMemoryPreferences) -> dict[str, bool]:
        return {
            "automatic_capture_enabled": bool(preferences.automatic_capture_enabled),
            "review_inferred_memories": bool(preferences.review_inferred_memories),
            "memory_retrieval_enabled": bool(preferences.memory_retrieval_enabled),
        }

    @staticmethod
    def _tokenize(value: str) -> set[str]:
        return {token for token in re.findall(r"[a-z0-9][a-z0-9_\-]{1,}", value.lower()) if token}

    @staticmethod
    def _normalize_scope(scope: str | None) -> str:
        normalized = str(scope or "user").strip().lower()
        if normalized in {"global", "shared"}:
            return "global"
        if normalized in {"session", "temporary"}:
            return "session"
        if normalized in {"persistent", "user", ""}:
            return "user"
        return "user"

    @staticmethod
    def _scope_priority_clause():
        return case(
            (AgentMemory.scope == "session", 0),
            (AgentMemory.scope == "user", 1),
            (AgentMemory.scope == "global", 2),
            else_=3,
        ).asc()

    @staticmethod
    def _scope_priority_value(scope: str | None) -> int:
        return {
            "session": 0,
            "user": 1,
            "global": 2,
        }.get(str(scope or "user"), 3)

    @staticmethod
    def _content_hash(*, key: str, value: str, scope: str) -> str:
        normalized = "\n".join([key.strip().lower(), value.strip(), scope.strip().lower()])
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def _cosine_similarity(left: list[float] | None, right: list[float] | None) -> float:
        if not left or not right or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right, strict=False))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(b * b for b in right))
        if left_norm == 0 or right_norm == 0:
            return 0.0
        return max(0.0, min(1.0, dot / (left_norm * right_norm)))

    @staticmethod
    def _freshness_score(memory: AgentMemory, *, now: datetime) -> float:
        timestamp = memory.updated_at or memory.created_at
        if timestamp is None:
            return 0.5
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        age_days = max(0.0, (now - timestamp).total_seconds() / 86400)
        return math.exp(-math.log(2) * age_days / MEMORY_DECAY_HALF_LIFE_DAYS)

    @staticmethod
    def _decay_score(memory: AgentMemory, *, now: datetime) -> float:
        freshness = QueriesMixin._freshness_score(memory, now=now)
        return max(0.0, min(1.0, 1.0 - freshness))
