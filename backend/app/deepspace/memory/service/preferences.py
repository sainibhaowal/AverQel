"""MemoryService preferences and extraction helpers (12 methods)."""

from __future__ import annotations

from app.deepspace.memory.service._base import MemoryServiceMixinBase
from app.deepspace.memory.service.constants import (
    MAX_AUTO_MEMORY_CANDIDATES,
    MAX_MEMORY_RETRIEVAL_ITEMS,
    MEMORY_EMBEDDING_VERSION,
    MEMORY_SCHEMA_VERSION,
    MEMORY_STATUS_ACTIVE,
    MEMORY_STATUS_ARCHIVED,
    MEMORY_STATUS_PENDING,
    SESSION_MEMORY_RETENTION_DAYS,
    UTC,
    AgentMemory,
    AgentMemoryPreferences,
    Any,
    StorageQuotaService,
    datetime,
    generate_uuid7_with_fallback,
    logger,
    re,
    select,
    timedelta,
)


class PreferencesMixin(MemoryServiceMixinBase):
    async def update_preferences(
        self,
        *,
        tenant_id: str,
        user_id: str,
        automatic_capture_enabled: bool | None = None,
        review_inferred_memories: bool | None = None,
        memory_retrieval_enabled: bool | None = None,
    ) -> dict[str, bool]:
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
        if automatic_capture_enabled is not None:
            preferences.automatic_capture_enabled = bool(automatic_capture_enabled)
        if review_inferred_memories is not None:
            preferences.review_inferred_memories = bool(review_inferred_memories)
        if memory_retrieval_enabled is not None:
            preferences.memory_retrieval_enabled = bool(memory_retrieval_enabled)
        preferences.updated_at = datetime.now(UTC)
        self.db.flush()
        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_type="memory_preferences",
            source_id=str(preferences.id),
            activity_kind="memory_preferences_updated",
        )
        self.db.commit()
        return self._preferences_to_dict(preferences)

    @staticmethod
    def _is_sensitive_candidate(value: str) -> bool:
        lowered = value.lower()
        blocked_terms = (
            "password",
            "api key",
            "access token",
            "refresh token",
            "secret key",
            "private key",
            "credential",
            "credit card",
            "social security",
            "medical",
            "diagnosis",
            "health condition",
        )
        return any(term in lowered for term in blocked_terms)

    @staticmethod
    def _slug(value: str, *, fallback: str = "memory") -> str:
        words = re.findall(r"[a-z0-9]+", value.lower())
        return "_".join(words[:8])[:80] or fallback

    @classmethod
    def _structured_candidate(
        cls,
        *,
        key: str,
        value: str,
        memory_type: str,
        predicate: str,
        confidence: float,
        tags: list[str],
        explicit: bool,
        subject: str = "user",
    ) -> dict[str, Any] | None:
        normalized_value = " ".join(value.strip().split())
        if len(normalized_value) < 8 or len(normalized_value) > 1000:
            return None
        if cls._is_sensitive_candidate(normalized_value):
            return None
        entity_tokens = [
            token
            for token in sorted(cls._tokenize(normalized_value))
            if token not in {"prefer", "always", "never", "remember", "please"}
        ][:16]
        return {
            "key": key[:120],
            "value": normalized_value,
            "tags": sorted({*tags, memory_type, "explicit" if explicit else "inferred"}),
            "confidence": max(0.0, min(1.0, confidence)),
            "importance": 0.9 if explicit else 0.65,
            "explicit": explicit,
            "metadata": {
                "schema": MEMORY_SCHEMA_VERSION,
                "memory_type": memory_type,
                "subject": subject,
                "predicate": predicate,
                "object": normalized_value,
                "entities": entity_tokens,
                "temporal_scope": "persistent",
                "capture_mode": "explicit" if explicit else "automatic",
                "source_message": ("explicit_user_request" if explicit else "latest_user_turn"),
            },
        }

    @classmethod
    def _candidates_from_prompt(cls, prompt: str) -> list[dict[str, Any]]:
        """Extract conservative, structured durable facts from one user turn.

        This is intentionally bounded and deterministic. It never treats an ordinary
        question or transcript as memory, and it never stores sensitive credentials.
        Explicit remember requests bypass the automatic-capture preference because the
        user has given direct consent for that specific fact.
        """
        normalized = " ".join(str(prompt or "").strip().split())
        if len(normalized) < 8 or len(normalized) > 2000:
            return []
        candidates: list[dict[str, Any]] = []

        explicit_match = re.search(
            r"\b(?:please\s+)?(?:remember\b|save\b|keep\s+in\s+mind\b)(?:\s+this)?\s*(?:for\s+(?:next|future)\s+time)?\s*(?:that|:|-)?\s*(.+)$",
            normalized,
            flags=re.IGNORECASE,
        )
        explicit_text = explicit_match.group(1).strip() if explicit_match else ""

        fact_match = re.search(
            r"\bmy\s+([a-z][a-z0-9 _-]{1,50})\s+is\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if fact_match:
            subject_name = fact_match.group(1).strip()
            value = f"My {subject_name} is {fact_match.group(2).strip()}"
            candidates.append(
                cls._structured_candidate(
                    key=f"fact_{cls._slug(subject_name)}",
                    value=value,
                    memory_type="fact",
                    predicate="has_value",
                    confidence=0.98 if explicit_match else 0.86,
                    tags=["identity" if subject_name in {"name", "role", "job"} else "fact"],
                    explicit=bool(explicit_match),
                )
            )

        preference_match = re.search(
            r"\b(?:i|we)\s+(prefer|always|never)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if preference_match:
            predicate = preference_match.group(1).lower()
            preference_value = f"I {predicate} {preference_match.group(2).strip()}"
            candidates.append(
                cls._structured_candidate(
                    key=f"preference_{cls._slug(preference_match.group(2))}",
                    value=preference_value,
                    memory_type="preference" if predicate == "prefer" else "workflow",
                    predicate=predicate,
                    confidence=0.98 if explicit_match else 0.88,
                    tags=["preference" if predicate == "prefer" else "workflow"],
                    explicit=bool(explicit_match),
                )
            )

        workflow_match = re.search(
            r"\b(?:for|when)\s+(.+?)\s*,?\s*(?:always|never)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if workflow_match:
            workflow_value = (
                f"For {workflow_match.group(1).strip()}, {workflow_match.group(2).strip()}"
            )

        decision_match = re.search(
            r"\b(?:we|i)\s+(?:have\s+)?decided\s+(?:that\s+)?(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if decision_match:
            decision_text = decision_match.group(1).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"decision_{cls._slug(decision_text)}",
                    value=f"Decision: {decision_text}",
                    memory_type="decision",
                    predicate="decided",
                    confidence=0.97 if explicit_match else 0.86,
                    tags=["decision", "project_state"],
                    explicit=bool(explicit_match),
                )
            )

        commitment_match = re.search(
            r"\b(?:i|we)\s+(?:will|must|need\s+to)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if commitment_match:
            commitment_text = commitment_match.group(1).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"commitment_{cls._slug(commitment_text)}",
                    value=f"Commitment: {commitment_text}",
                    memory_type="commitment",
                    predicate="committed_action",
                    confidence=0.94 if explicit_match else 0.8,
                    tags=["commitment", "project_state"],
                    explicit=bool(explicit_match),
                )
            )

        goal_match = re.search(
            r"\b(?:the\s+)?(?:project\s+goal|goal|objective)\s*(?:is|:|-)?\s*(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if goal_match:
            goal_text = goal_match.group(1).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"goal_{cls._slug(goal_text)}",
                    value=f"Project goal: {goal_text}",
                    memory_type="project_goal",
                    predicate="has_goal",
                    confidence=0.96 if explicit_match else 0.84,
                    tags=["project_goal", "project_state"],
                    explicit=bool(explicit_match),
                )
            )

        artifact_match = re.search(
            r"\b(?:the\s+)?(?:important\s+)?(?:file|document|artifact|library\s+item)\s+([\w./-]{2,200})\s+(?:is|contains|tracks|refers\s+to)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if artifact_match:
            artifact_name = artifact_match.group(1).strip()
            artifact_value = artifact_match.group(2).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"artifact_{cls._slug(artifact_name)}",
                    value=f"Artifact {artifact_name}: {artifact_value}",
                    memory_type="artifact_reference",
                    predicate="references_artifact",
                    confidence=0.93 if explicit_match else 0.78,
                    tags=["artifact_reference", "project_state"],
                    explicit=bool(explicit_match),
                    subject="workspace",
                )
            )
            candidates.append(
                cls._structured_candidate(
                    key=f"workflow_{cls._slug(workflow_match.group(1))}",
                    value=workflow_value,
                    memory_type="workflow",
                    predicate="workflow_rule",
                    confidence=0.96 if explicit_match else 0.82,
                    tags=["workflow", "rule"],
                    explicit=bool(explicit_match),
                )
            )

        # An explicit request can contain a durable statement that does not match one
        # of the structured forms above. Keep it as a single general fact instead of
        # silently dropping the user's direct instruction.
        if explicit_match and not candidates and explicit_text:
            candidates.append(
                cls._structured_candidate(
                    key=f"fact_{cls._slug(explicit_text)}",
                    value=explicit_text,
                    memory_type="fact",
                    predicate="remembered_fact",
                    confidence=0.95,
                    tags=["fact"],
                    explicit=True,
                )
            )

        return [candidate for candidate in candidates if candidate][:MAX_AUTO_MEMORY_CANDIDATES]

    @classmethod
    def _candidate_from_prompt(cls, prompt: str) -> tuple[str, str, list[str], float] | None:
        """Backward-compatible view of the first structured candidate."""
        candidate = cls._candidates_from_prompt(prompt)
        if not candidate:
            return None
        item = candidate[0]
        return item["key"], item["value"], item["tags"], item["confidence"]

    async def consolidate_turn(
        self,
        *,
        tenant_id: str,
        user_id: str,
        conversation_id: str,
        prompt: str,
    ) -> dict[str, Any] | None:
        """Consolidate explicit or consented automatic facts after a successful turn."""
        preferences = await self.get_preferences(tenant_id=tenant_id, user_id=user_id)
        if self._is_sensitive_candidate(prompt):
            return {"status": "blocked_sensitive", "reason": "sensitive_content"}
        candidates = self._candidates_from_prompt(prompt)
        if not candidates:
            return None
        explicit_candidates = [item for item in candidates if item["explicit"]]
        if not preferences["automatic_capture_enabled"]:
            candidates = explicit_candidates
        if not candidates:
            return None
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            key = str(candidate["key"])
            value = str(candidate["value"])
            explicit = bool(candidate["explicit"])
            status = (
                MEMORY_STATUS_ACTIVE
                if explicit or not preferences["review_inferred_memories"]
                else MEMORY_STATUS_PENDING
            )
            existing = (
                self.db.execute(
                    select(AgentMemory)
                    .where(
                        AgentMemory.tenant_id == tenant_id,
                        AgentMemory.user_id == user_id,
                        AgentMemory.scope == "user",
                        AgentMemory.key == key,
                        AgentMemory.status != MEMORY_STATUS_ARCHIVED,
                    )
                    .order_by(AgentMemory.updated_at.desc())
                )
                .scalars()
                .first()
            )
            metadata = dict(candidate["metadata"])
            if existing is not None and existing.value.strip() != value.strip():
                metadata["supersedes_memory_id"] = str(existing.id)
                if explicit and status == MEMORY_STATUS_ACTIVE:
                    existing.status = MEMORY_STATUS_ARCHIVED
                    existing.metadata_json = {
                        **dict(existing.metadata_json or {}),
                        "superseded_at": datetime.now(UTC).isoformat(),
                        "superseded_by": key,
                    }
                    self.db.commit()
            memory_id = await self.store_fact(
                tenant_id=tenant_id,
                user_id=user_id,
                key=key,
                value=value,
                scope="user",
                tags=list(candidate["tags"]),
                importance_score=float(candidate["importance"]),
                confidence_score=float(candidate["confidence"]),
                source=("explicit_memory_request" if explicit else "conversation_consolidation"),
                conversation_id=conversation_id,
                status=status,
                metadata_json=metadata,
            )
            results.append(
                {
                    "memory_id": memory_id,
                    "status": "saved" if status == MEMORY_STATUS_ACTIVE else "pending",
                    "key": key,
                    "memory_type": metadata.get("memory_type"),
                    "explicit": explicit,
                }
            )
        if not results:
            return None
        primary = results[0]
        return {
            "status": primary["status"],
            "memory_id": primary["memory_id"],
            "candidates": results,
            "count": len(results),
        }

    async def store_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str,
        value: str,
        scope: str = "user",
        tags: list[str] | None = None,
        importance_score: float | None = None,
        confidence_score: float | None = None,
        source: str | None = None,
        conversation_id: str | None = None,
        status: str = MEMORY_STATUS_ACTIVE,
        expires_at: datetime | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> str:
        """Store a deduplicated, embedding-backed memory fact."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)

        from app.deepspace.integrations.client_proxy import client_proxy_registry

        channel = "storage"
        if client_proxy_registry.is_storage_connected(str(tenant_id), str(user_id)):
            return await client_proxy_registry.db_proxy_call(
                str(tenant_id),
                str(user_id),
                "db.memories.store_fact",
                {
                    "key": key,
                    "value": value,
                    "scope": scope,
                    "tags": tags,
                    "importance_score": importance_score,
                    "confidence_score": confidence_score,
                    "source": source,
                    "conversation_id": conversation_id,
                    "status": status,
                    "metadata_json": metadata_json,
                },
                channel=channel,
            )

        normalized_key = key.strip()
        normalized_value = value.strip()
        normalized_scope = self._normalize_scope(scope)
        normalized_status = (
            status
            if status in {MEMORY_STATUS_ACTIVE, MEMORY_STATUS_PENDING}
            else MEMORY_STATUS_ACTIVE
        )
        if normalized_scope == "session" and expires_at is None:
            expires_at = datetime.now(UTC) + timedelta(days=SESSION_MEMORY_RETENTION_DAYS)
        if not normalized_key:
            raise ValueError("key is required")
        if not normalized_value:
            raise ValueError("value is required")

        content_hash = self._content_hash(
            key=normalized_key, value=normalized_value, scope=normalized_scope
        )
        scope_filter = (
            AgentMemory.scope == "global"
            if normalized_scope == "global"
            else AgentMemory.user_id == user_id
        )

        duplicate_stmt = select(AgentMemory).where(
            AgentMemory.tenant_id == tenant_id,
            scope_filter,
            AgentMemory.content_hash == content_hash,
        )
        existing = self.db.execute(duplicate_stmt).scalars().first()

        if existing:
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=StorageQuotaService.estimate_bytes(
                    normalized_key, normalized_value, metadata_json, tags
                ),
                replacing_bytes=StorageQuotaService.estimate_bytes(
                    existing.key, existing.value, existing.metadata_json, existing.tags
                ),
            )
            importance = self._importance_from_inputs(
                key=normalized_key,
                value=normalized_value,
                tags=tags,
                explicit=importance_score,
            )
            existing.key = normalized_key
            existing.value = normalized_value
            existing.scope = normalized_scope
            existing.status = normalized_status
            existing.source = source or existing.source
            existing.conversation_id = conversation_id or existing.conversation_id
            existing.expires_at = expires_at or existing.expires_at
            existing.confidence_score = max(
                float(existing.confidence_score or 0.0),
                max(
                    0.0,
                    min(
                        1.0,
                        float(confidence_score if confidence_score is not None else 1.0),
                    ),
                ),
            )
            existing.content_hash = content_hash
            existing.importance_score = max(float(existing.importance_score or 0.0), importance)
            previous_metadata = dict(existing.metadata_json or {})
            confidence_history = list(previous_metadata.get("confidence_history") or [])
            confidence_history.append(
                max(
                    0.0,
                    min(
                        1.0,
                        float(confidence_score if confidence_score is not None else 1.0),
                    ),
                )
            )
            existing.metadata_json = {
                **previous_metadata,
                **dict(metadata_json or {}),
                "embedding_reused": True,
                "schema": previous_metadata.get("schema", MEMORY_SCHEMA_VERSION),
                "reinforcement_count": int(previous_metadata.get("reinforcement_count", 0)) + 1,
                "last_confirmed_at": datetime.now(UTC).isoformat(),
                "confidence_history": confidence_history[-12:],
            }
            if tags:
                existing.tags = sorted(set((existing.tags or []) + tags))
            mem_id = existing.id
        else:
            if (
                normalized_status == MEMORY_STATUS_ACTIVE
                and normalized_scope == "user"
                and source
                in {
                    "manual_memory",
                    "deepspace_memory_tool",
                    "user_edit",
                }
            ):
                conflicting_memories = (
                    self.db.execute(
                        select(AgentMemory).where(
                            AgentMemory.tenant_id == tenant_id,
                            AgentMemory.user_id == user_id,
                            AgentMemory.scope == "user",
                            AgentMemory.status == MEMORY_STATUS_ACTIVE,
                            AgentMemory.key == normalized_key,
                        )
                    )
                    .scalars()
                    .all()
                )
                for conflicting in conflicting_memories:
                    conflicting.status = MEMORY_STATUS_ARCHIVED
                    conflicting.metadata_json = {
                        **dict(conflicting.metadata_json or {}),
                        "superseded_at": datetime.now(UTC).isoformat(),
                        "superseded_by_key": normalized_key,
                    }
            importance = self._importance_from_inputs(
                key=normalized_key,
                value=normalized_value,
                tags=tags,
                explicit=importance_score,
            )
            embedding_text = f"{normalized_key}\n{normalized_value}"
            embedding, embedding_metadata = self._embed_text(
                embedding_text, tenant_id=tenant_id, user_id=user_id
            )
            mem_id = str(generate_uuid7_with_fallback())
            structured_metadata = dict(metadata_json or {})
            related_ids = self._related_memory_ids(
                tenant_id=tenant_id,
                user_id=user_id,
                key=normalized_key,
                value=normalized_value,
                tags=tags,
            )
            if related_ids:
                structured_metadata["related_memory_ids"] = related_ids
            structured_metadata.setdefault("schema", MEMORY_SCHEMA_VERSION)
            structured_metadata.setdefault("reinforcement_count", 1)
            structured_metadata.setdefault("last_confirmed_at", datetime.now(UTC).isoformat())
            structured_metadata.setdefault(
                "confidence_history",
                [
                    max(
                        0.0,
                        min(
                            1.0,
                            float(confidence_score if confidence_score is not None else 1.0),
                        ),
                    )
                ],
            )
            memory = AgentMemory(
                id=mem_id,
                tenant_id=tenant_id,
                user_id=user_id,
                key=normalized_key,
                value=normalized_value,
                embedding=embedding,
                embedding_vector=embedding,
                embedding_provider=embedding_metadata.get("provider"),
                embedding_model=embedding_metadata.get("model"),
                embedding_version=MEMORY_EMBEDDING_VERSION,
                content_hash=content_hash,
                importance_score=importance,
                confidence_score=max(
                    0.0,
                    min(
                        1.0,
                        float(confidence_score if confidence_score is not None else 1.0),
                    ),
                ),
                status=normalized_status,
                source=(str(source).strip()[:120] if source else None),
                conversation_id=(str(conversation_id).strip()[:120] if conversation_id else None),
                expires_at=expires_at,
                access_count=0,
                metadata_json={
                    **structured_metadata,
                    "embedding_fallback_used": bool(embedding_metadata.get("fallback_used")),
                    "embedding_failure_code": embedding_metadata.get("failure_code"),
                },
                scope=normalized_scope,
                tags=sorted(set(tags or [])),
            )
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=StorageQuotaService.estimate_bytes(
                    memory.key, memory.value, memory.metadata_json, memory.tags
                ),
            )
            self.db.add(memory)

        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_type="agent_memory",
            source_id=str(mem_id),
            dependency_group_id=str(conversation_id) if conversation_id else None,
            activity_kind="memory_fact_written",
        )
        self.db.commit()
        return mem_id

    async def search_memories(
        self,
        *,
        tenant_id: str,
        user_id: str,
        query: str,
        limit: int = 5,
        conversation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return semantically ranked memories scoped to the current tenant/user."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)

        from app.deepspace.integrations.client_proxy import client_proxy_registry

        channel = "storage"
        if client_proxy_registry.is_storage_connected(str(tenant_id), str(user_id)):
            return await client_proxy_registry.db_proxy_call(
                str(tenant_id),
                str(user_id),
                "db.memories.search_memories",
                {"query": query, "limit": limit, "conversation_id": conversation_id},
                channel=channel,
            )

        normalized_query = query.strip()
        if not normalized_query:
            return []

        query_embedding, _metadata = self._embed_text(
            normalized_query,
            tenant_id=tenant_id,
            user_id=user_id,
            input_type="query",
        )
        candidates_with_distance = self._search_candidates_with_pgvector(
            tenant_id=tenant_id,
            user_id=user_id,
            query_embedding=query_embedding,
            limit=max(min(limit, MAX_MEMORY_RETRIEVAL_ITEMS) * 12, 50),
            conversation_id=conversation_id,
        )
        if candidates_with_distance is None:
            stmt = (
                select(AgentMemory)
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    self._accessible_memory_clause(
                        user_id=user_id, conversation_id=conversation_id
                    ),
                    self._active_memory_clause(),
                )
                .order_by(
                    self._scope_priority_clause(),
                    AgentMemory.updated_at.desc(),
                    AgentMemory.created_at.desc(),
                )
                .limit(max(limit * 12, 50))
            )
            candidates_with_distance = [
                (memory, None) for memory in self.db.execute(stmt).scalars().all()
            ]
        query_tokens = self._tokenize(normalized_query)
        now = datetime.now(UTC)
        scored: list[tuple[float, float, float, float, AgentMemory]] = []
        for memory, distance in candidates_with_distance:
            semantic = (
                max(0.0, 1.0 / (1.0 + float(distance)))
                if distance is not None
                else self._cosine_similarity(
                    query_embedding,
                    (
                        memory.embedding_vector
                        if memory.embedding_vector is not None
                        else memory.embedding
                    ),
                )
            )
            memory_tokens = self._tokenize(f"{memory.key} {memory.value}")
            lexical = len(query_tokens & memory_tokens) / len(query_tokens) if query_tokens else 0.0
            freshness = self._freshness_score(memory, now=now)
            importance = max(0.0, min(1.0, float(memory.importance_score or 0.0)))
            confidence = max(0.0, min(1.0, float(memory.confidence_score or 0.0)))
            scope_bonus = {
                "session": 0.1,
                "user": 0.06,
                "global": 0.03,
            }.get(str(memory.scope or "user"), 0.0)
            score = (
                semantic * 0.52
                + lexical * 0.2
                + importance * 0.1
                + confidence * 0.1
                + freshness * 0.04
                + scope_bonus
            )
            metadata_entities = {
                str(item).lower() for item in (memory.metadata_json or {}).get("entities", [])
            }
            graph_overlap = (
                len(query_tokens & metadata_entities) / len(query_tokens) if query_tokens else 0.0
            )
            score += graph_overlap * 0.04
            if score > 0:
                scored.append((score, semantic, lexical, freshness, memory))

        scored.sort(key=lambda item: item[0], reverse=True)
        deduped: list[tuple[float, float, float, float, AgentMemory]] = []
        seen_dedupe_keys: set[str] = set()
        for scored_item in scored:
            dedupe_key = self._dedupe_key(scored_item[4])
            if dedupe_key in seen_dedupe_keys:
                continue
            seen_dedupe_keys.add(dedupe_key)
            deduped.append(scored_item)
        selected = deduped[: min(MAX_MEMORY_RETRIEVAL_ITEMS, max(1, limit))]
        for _score, _semantic, _lexical, _freshness, memory in selected:
            memory.access_count = int(memory.access_count or 0) + 1
            memory.last_accessed_at = now
        if selected:
            self.db.commit()

        return [
            {
                **self._memory_to_dict(memory),
                "relevance_score": round(score, 6),
                "semantic_score": round(semantic, 6),
                "lexical_score": round(lexical, 6),
                "freshness_score": round(freshness, 6),
                "decay_score": round(self._decay_score(memory, now=now), 6),
            }
            for score, semantic, lexical, freshness, memory in selected
        ]

    def _search_candidates_with_pgvector(
        self,
        *,
        tenant_id: str,
        user_id: str,
        query_embedding: list[float],
        limit: int,
        conversation_id: str | None = None,
    ) -> list[tuple[AgentMemory, float | None]] | None:
        """Use native pgvector ranking when the database supports it."""
        try:
            distance = AgentMemory.embedding_vector.l2_distance(query_embedding)
            rows = self.db.execute(
                select(AgentMemory, distance.label("distance"))
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    self._accessible_memory_clause(
                        user_id=user_id, conversation_id=conversation_id
                    ),
                    self._active_memory_clause(),
                    AgentMemory.embedding_vector.is_not(None),
                )
                .order_by(distance.asc())
                .limit(limit)
            ).all()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Falling back to in-memory memory vector ranking: %s",
                exc,
                exc_info=True,
            )
            self.db.rollback()
            return None
        return [
            (memory, float(distance) if distance is not None else None) for memory, distance in rows
        ]

    async def retrieve_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str | None,
        conversation_id: str | None = None,
    ) -> str | None:
        """Return the latest fact stored under the provided key."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        normalized_key = str(key or "").strip()
        if not normalized_key:
            return None

        stmt = (
            select(AgentMemory)
            .where(
                AgentMemory.tenant_id == tenant_id,
                self._accessible_memory_clause(user_id=user_id, conversation_id=conversation_id),
                self._active_memory_clause(),
                AgentMemory.key == normalized_key,
            )
            .order_by(
                self._scope_priority_clause(),
                AgentMemory.updated_at.desc(),
                AgentMemory.created_at.desc(),
            )
        )
        memory = self.db.execute(stmt).scalars().first()
        if memory:
            memory.access_count = int(memory.access_count or 0) + 1
            memory.last_accessed_at = datetime.now(UTC)
            self.db.commit()
        return memory.value if memory else None

    async def list_all_memories(
        self, *, tenant_id: str, user_id: str, include_archived: bool = False
    ) -> list[dict[str, Any]]:
        """List all persisted memories accessible to the current tenant/user."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        filters = [
            AgentMemory.tenant_id == tenant_id,
            self._accessible_memory_clause(user_id=user_id),
        ]
        if not include_archived:
            filters.append(AgentMemory.status != MEMORY_STATUS_ARCHIVED)
        stmt = (
            select(AgentMemory)
            .where(*filters)
            .order_by(
                self._scope_priority_clause(),
                AgentMemory.updated_at.desc(),
                AgentMemory.created_at.desc(),
            )
        )
        memories = self.db.execute(stmt).scalars().all()
        return [self._memory_to_dict(memory) for memory in memories]
