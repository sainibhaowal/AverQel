"""MemoryService dedup, pruning, and summary helpers (12 methods)."""

from __future__ import annotations

from app.deepspace.memory.service._base import MemoryServiceMixinBase
from app.deepspace.memory.service.constants import (
    MEMORY_DECAY_HALF_LIFE_DAYS,
    MEMORY_EMBEDDING_VERSION,
    MEMORY_STATUS_ACTIVE,
    MEMORY_STATUS_ARCHIVED,
    MEMORY_STATUS_PENDING,
    SESSION_MEMORY_RETENTION_DAYS,
    UTC,
    AgentMemory,
    Any,
    StorageQuotaService,
    datetime,
    delete,
    or_,
    select,
    timedelta,
)


class MaintenanceMixin(MemoryServiceMixinBase):
    async def get_memory(
        self, *, tenant_id: str, user_id: str, memory_id: str
    ) -> dict[str, Any] | None:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        memory = self.db.execute(
            select(AgentMemory).where(
                AgentMemory.id == str(memory_id),
                AgentMemory.tenant_id == tenant_id,
                self._accessible_memory_clause(user_id=user_id),
            )
        ).scalar_one_or_none()
        return self._memory_to_dict(memory) if memory is not None else None

    async def update_memory(
        self,
        *,
        tenant_id: str,
        user_id: str,
        memory_id: str,
        value: str,
        scope: str = "user",
        tags: list[str] | None = None,
        importance_score: float | None = None,
        confidence_score: float | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Update an owned memory and regenerate its embedding safely."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        memory = self.db.execute(
            select(AgentMemory).where(
                AgentMemory.id == str(memory_id),
                AgentMemory.tenant_id == tenant_id,
                AgentMemory.user_id == user_id,
                AgentMemory.status != MEMORY_STATUS_ARCHIVED,
            )
        ).scalar_one_or_none()
        if memory is None:
            return None
        normalized_value = value.strip()
        normalized_scope = self._normalize_scope(scope)
        if not normalized_value:
            raise ValueError("value is required")
        if normalized_scope == "global":
            raise ValueError("Only explicitly shared memory may use global scope.")
        normalized_tags = sorted({str(tag).strip() for tag in (tags or []) if str(tag).strip()})
        content_hash = self._content_hash(
            key=memory.key, value=normalized_value, scope=normalized_scope
        )
        duplicate = self.db.execute(
            select(AgentMemory).where(
                AgentMemory.tenant_id == tenant_id,
                AgentMemory.content_hash == content_hash,
                AgentMemory.id != str(memory_id),
                AgentMemory.user_id == user_id,
                AgentMemory.status == MEMORY_STATUS_ACTIVE,
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise ValueError("An equivalent memory already exists.")
        embedding, embedding_metadata = self._embed_text(
            f"{memory.key}\n{normalized_value}", tenant_id=tenant_id, user_id=user_id
        )
        self._ensure_storage_capacity(
            tenant_id=tenant_id,
            user_id=user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(
                memory.key, normalized_value, metadata_json, normalized_tags
            ),
            replacing_bytes=StorageQuotaService.estimate_bytes(
                memory.key, memory.value, memory.metadata_json, memory.tags
            ),
        )
        memory.value = normalized_value
        memory.scope = normalized_scope
        memory.tags = normalized_tags
        memory.importance_score = self._importance_from_inputs(
            key=memory.key,
            value=normalized_value,
            tags=normalized_tags,
            explicit=importance_score,
        )
        memory.confidence_score = max(
            0.0,
            min(
                1.0,
                float(
                    confidence_score
                    if confidence_score is not None
                    else memory.confidence_score or 1.0
                ),
            ),
        )
        memory.status = MEMORY_STATUS_ACTIVE
        memory.source = "user_edit"
        memory.metadata_json = dict(metadata_json or {})
        memory.embedding = embedding
        memory.embedding_vector = embedding
        memory.embedding_provider = embedding_metadata.get("provider")
        memory.embedding_model = embedding_metadata.get("model")
        memory.embedding_version = MEMORY_EMBEDDING_VERSION
        memory.content_hash = content_hash
        memory.updated_at = datetime.now(UTC)
        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_type="agent_memory",
            source_id=str(memory.id),
            dependency_group_id=str(memory.conversation_id) if memory.conversation_id else None,
            activity_kind="memory_fact_updated",
        )
        self.db.commit()
        return self._memory_to_dict(memory)

    async def approve_memory_candidate(
        self, *, tenant_id: str, user_id: str, memory_id: str
    ) -> dict[str, Any] | None:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        memory = self.db.execute(
            select(AgentMemory).where(
                AgentMemory.id == str(memory_id),
                AgentMemory.tenant_id == tenant_id,
                AgentMemory.user_id == user_id,
                AgentMemory.status == MEMORY_STATUS_PENDING,
            )
        ).scalar_one_or_none()
        if memory is None:
            return None
        memory.status = MEMORY_STATUS_ACTIVE
        memory.source = "user_approved_consolidation"
        memory.updated_at = datetime.now(UTC)
        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_type="agent_memory",
            source_id=str(memory.id),
            dependency_group_id=str(memory.conversation_id) if memory.conversation_id else None,
            activity_kind="memory_fact_approved",
        )
        self.db.commit()
        return self._memory_to_dict(memory)

    async def reject_memory_candidate(
        self, *, tenant_id: str, user_id: str, memory_id: str
    ) -> bool:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        result = self.db.execute(
            delete(AgentMemory).where(
                AgentMemory.id == str(memory_id),
                AgentMemory.tenant_id == tenant_id,
                AgentMemory.user_id == user_id,
                AgentMemory.status == MEMORY_STATUS_PENDING,
            )
        )
        self.db.commit()
        return bool(result.rowcount)

    async def clear_personal_memories(self, *, tenant_id: str, user_id: str) -> int:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        result = self.db.execute(
            delete(AgentMemory).where(
                AgentMemory.tenant_id == tenant_id,
                AgentMemory.user_id == user_id,
                AgentMemory.scope.in_(("user", "session")),
            )
        )
        self.db.commit()
        return int(result.rowcount or 0)

    async def forget_memory(self, *, tenant_id: str, user_id: str, key: str) -> bool:
        """User can explicitly delete memories by key."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        normalized_key = key.strip()
        stmt = delete(AgentMemory).where(
            AgentMemory.tenant_id == tenant_id,
            AgentMemory.user_id == user_id,
            AgentMemory.scope.in_(("user", "session")),
            AgentMemory.key == normalized_key,
        )
        res = self.db.execute(stmt)
        self.db.commit()
        return res.rowcount > 0

    async def summarize_memories(self, *, tenant_id: str, user_id: str) -> str:
        """Create a deterministic synthesis fact from the highest-value memories."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        mems = await self.list_all_memories(tenant_id=tenant_id, user_id=user_id)
        if not mems:
            return "No memories to summarize."
        ranked = sorted(
            mems,
            key=lambda item: (
                float(item.get("importance_score") or 0.0),
                int(item.get("access_count") or 0),
            ),
            reverse=True,
        )[:10]
        bullet_text = "; ".join(f"{item['key']}: {str(item['value'])[:180]}" for item in ranked)
        summary = f"Synthesized {len(ranked)} high-value memories: {bullet_text}"
        await self.store_fact(
            tenant_id=tenant_id,
            user_id=user_id,
            key="historical_synthesis",
            value=summary,
            scope="user",
            tags=["summary", "memory"],
            importance_score=0.75,
            metadata_json={"source": "memory_summarizer", "input_count": len(mems)},
        )
        return summary

    async def evaluate_memory_quality(
        self, *, tenant_id: str, user_id: str, sample_queries: list[str] | None = None
    ) -> dict[str, Any]:
        """Return a lightweight retrieval-health report for memory regression checks."""
        memories = await self.list_all_memories(tenant_id=tenant_id, user_id=user_id)
        total = len(memories)
        embedded = sum(1 for item in memories if item.get("embedding_provider"))
        scope_breakdown: dict[str, int] = {}
        retention_breakdown: dict[str, int] = {}
        duplicate_hashes: set[str] = set()
        seen_hashes: set[str] = set()
        now = datetime.now(UTC)
        stale_count = 0
        stale_session_count = 0
        decay_scores: list[float] = []
        for item in memories:
            scope = str(item.get("scope") or "user")
            scope_breakdown[scope] = scope_breakdown.get(scope, 0) + 1
            memory = self.db.get(AgentMemory, item.get("id"))
            if memory is not None:
                retention_state = self._memory_retention_state(memory, now=now)
                retention_breakdown[retention_state] = (
                    retention_breakdown.get(retention_state, 0) + 1
                )
                if retention_state == "stale":
                    stale_count += 1
                    if scope == "session":
                        stale_session_count += 1
                decay_scores.append(self._decay_score(memory, now=now))
            digest = self._content_hash(
                key=str(item.get("key") or ""),
                value=str(item.get("value") or ""),
                scope=scope,
            )
            if digest in seen_hashes:
                duplicate_hashes.add(digest)
            seen_hashes.add(digest)
        duplicate_count = len(duplicate_hashes)
        retention_risk_count = stale_count + duplicate_count
        stale_ratio = (stale_count / total) if total else 0.0
        duplicate_ratio = (duplicate_count / total) if total else 0.0
        memory_health_score = max(
            0.0,
            min(
                100.0,
                (embedded / total if total else 1.0) * 40.0
                + max(0.0, 40.0 - stale_ratio * 40.0)
                + max(0.0, 20.0 - duplicate_ratio * 20.0),
            ),
        )
        query_reports = []
        for query in sample_queries or []:
            results = await self.search_memories(
                tenant_id=tenant_id, user_id=user_id, query=query, limit=3
            )
            query_reports.append(
                {
                    "query": query,
                    "matches": len(results),
                    "top_score": results[0]["relevance_score"] if results else 0.0,
                }
            )
        return {
            "memory_count": total,
            "embedded_count": embedded,
            "pgvector_count": sum(1 for item in memories if item.get("pgvector_ready")),
            "embedding_coverage": round(embedded / total, 4) if total else 1.0,
            "duplicate_count": duplicate_count,
            "scope_breakdown": scope_breakdown,
            "retention_breakdown": retention_breakdown,
            "stale_count": stale_count,
            "stale_session_count": stale_session_count,
            "average_decay_score": (
                round(sum(decay_scores) / len(decay_scores), 4) if decay_scores else 0.0
            ),
            "memory_health_score": round(memory_health_score, 2),
            "retention_risk_count": retention_risk_count,
            "sample_queries": query_reports,
        }

    async def cleanup_duplicate_memories(self, *, tenant_id: str, user_id: str) -> dict[str, Any]:
        """Collapse duplicate memory rows so storage stays clean over time."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        memories = await self.list_all_memories(tenant_id=tenant_id, user_id=user_id)
        if not memories:
            return {
                "memory_count": 0,
                "duplicate_groups": 0,
                "removed_count": 0,
                "kept_count": 0,
            }

        rows = (
            self.db.execute(
                select(AgentMemory).where(
                    AgentMemory.tenant_id == tenant_id,
                    or_(
                        AgentMemory.user_id == user_id,
                        AgentMemory.scope.in_(("session", "global")),
                    ),
                )
            )
            .scalars()
            .all()
        )
        grouped: dict[str, list[AgentMemory]] = {}
        for memory in rows:
            grouped.setdefault(self._dedupe_key(memory), []).append(memory)

        removed_count = 0
        duplicate_groups = 0
        kept_count = 0
        now = datetime.now(UTC)
        for group in grouped.values():
            if len(group) < 2:
                kept_count += len(group)
                continue
            duplicate_groups += 1
            group.sort(
                key=lambda memory: (
                    self._scope_priority_value(memory.scope),
                    float(memory.importance_score or 0.0),
                    int(memory.access_count or 0),
                    memory.updated_at or memory.created_at or now,
                    memory.created_at or now,
                ),
                reverse=True,
            )
            keeper = group[0]
            combined_tags: list[str] = []
            combined_metadata: dict[str, Any] = dict(keeper.metadata_json or {})
            max_importance = float(keeper.importance_score or 0.0)
            for duplicate in group[1:]:
                combined_tags.extend([str(tag) for tag in (duplicate.tags or []) if tag])
                combined_metadata.update(dict(duplicate.metadata_json or {}))
                max_importance = max(max_importance, float(duplicate.importance_score or 0.0))
                self.db.delete(duplicate)
                removed_count += 1
            combined_tags.extend([str(tag) for tag in (keeper.tags or []) if tag])
            keeper.tags = sorted({tag for tag in combined_tags if tag})
            keeper.metadata_json = {
                **combined_metadata,
                "duplicate_group_count": len(group),
                "duplicate_memory_ids": [str(item.id) for item in group[1:]],
                "deduped_at": now.isoformat(),
            }
            keeper.importance_score = max_importance
            keeper.updated_at = now
            kept_count += 1

        if removed_count > 0:
            self.db.commit()

        return {
            "memory_count": len(rows),
            "duplicate_groups": duplicate_groups,
            "removed_count": removed_count,
            "kept_count": kept_count,
        }

    async def cleanup_stale_memories(
        self,
        *,
        tenant_id: str,
        user_id: str,
        retention_days: int = SESSION_MEMORY_RETENTION_DAYS,
    ) -> dict[str, Any]:
        """Remove expired session-scoped memories while leaving persistent facts intact."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        retention_days = max(1, int(retention_days or SESSION_MEMORY_RETENTION_DAYS))
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)

        rows = (
            self.db.execute(
                select(AgentMemory).where(
                    AgentMemory.tenant_id == tenant_id,
                    AgentMemory.user_id == user_id,
                    AgentMemory.scope == "session",
                )
            )
            .scalars()
            .all()
        )
        removed_count = 0
        retained_count = 0
        stale_ids: list[str] = []
        for memory in rows:
            timestamp = self._activity_timestamp(memory)
            if timestamp is not None and timestamp <= cutoff:
                stale_ids.append(str(memory.id))
                self.db.delete(memory)
                removed_count += 1
            else:
                retained_count += 1

        if removed_count > 0:
            self.db.commit()

        return {
            "memory_count": len(rows),
            "removed_count": removed_count,
            "retained_count": retained_count,
            "retention_days": retention_days,
            "stale_memory_ids": stale_ids,
        }

    async def evaluate_memory_retention(
        self,
        *,
        tenant_id: str,
        user_id: str,
        retention_days: int = SESSION_MEMORY_RETENTION_DAYS,
    ) -> dict[str, Any]:
        """Return a retention snapshot for lifecycle monitoring."""
        report = await self.evaluate_memory_quality(tenant_id=tenant_id, user_id=user_id)
        report["retention_policy"] = {
            "session_retention_days": retention_days,
            "decay_half_life_days": MEMORY_DECAY_HALF_LIFE_DAYS,
        }
        report["session_retention_days"] = retention_days
        return report

    async def preview_memory_lifecycle(
        self,
        *,
        tenant_id: str,
        user_id: str,
        retention_days: int = SESSION_MEMORY_RETENTION_DAYS,
        sample_queries: list[str] | None = None,
    ) -> dict[str, Any]:
        """Return a non-destructive lifecycle snapshot for operator visibility."""
        memories = await self.list_all_memories(tenant_id=tenant_id, user_id=user_id)
        now = datetime.now(UTC)
        stale_preview: list[dict[str, Any]] = []
        stale_ids: list[str] = []
        for item in memories:
            memory = self.db.get(AgentMemory, item.get("id"))
            if memory is None:
                continue
            retention_state = self._memory_retention_state(memory, now=now)
            if retention_state != "stale":
                continue
            stale_ids.append(str(memory.id))
            stale_preview.append(
                {
                    **self._memory_to_dict(memory),
                    "retention_state": retention_state,
                }
            )

        report = await self.evaluate_memory_quality(
            tenant_id=tenant_id,
            user_id=user_id,
            sample_queries=sample_queries,
        )
        report["retention_policy"] = {
            "session_retention_days": retention_days,
            "decay_half_life_days": MEMORY_DECAY_HALF_LIFE_DAYS,
        }
        report["session_retention_days"] = retention_days
        report["stale_memory_ids"] = stale_ids
        report["stale_preview_count"] = len(stale_ids)
        report["attention_memories"] = stale_preview[:10]
        return report
