"""QueryService execution mixin (26 methods)."""

from __future__ import annotations

from app.query.services.orchestration.service._base import QueryServiceMixinBase
from app.query.services.orchestration.service.constants import (
    QUERY_CACHE_EVENTS_TOTAL,
    QUERY_PIPELINE_DURATION_SECONDS,
    UTC,
    Any,
    ApiError,
    AuthContext,
    ProviderSelectionCandidate,
    QueryCitation,
    QueryClassifier,
    ReasoningTraceModel,
    RetrievedChunk,
    SnippetService,
    StreamEvent,
    StructuredAnswerResponse,
    TraceCollector,
    cast,
    datetime,
    generate_uuid7_with_fallback,
    get_trace_id,
    json,
    time,
    uuid,
)
from app.query.services.orchestration.service.types import (
    QueryExecutionResult,
)


class QueryExecutionMixin(QueryServiceMixinBase):
    def execute(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        top_k: int,
        filters: dict[str, Any],
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
        source_types: list[str] | None,
        min_extraction_coverage: float | None,
        max_extraction_coverage: float | None,
        collection_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
        conversation_kind: str = "query",
        search_mode: str = "hybrid",
        thinking_enabled: bool = False,
        attached_document_ids: list[uuid.UUID] | None = None,
    ) -> QueryExecutionResult:
        self._enforce_quota(auth)
        self._validate_top_k(top_k)

        document_ids = self._resolve_collection_scope(
            auth=auth,
            collection_id=collection_id,
            document_ids=document_ids,
        )
        document_ids = self._include_attached_documents(
            auth=auth,
            document_ids=document_ids,
            attached_document_ids=attached_document_ids,
        )

        normalized_query = self.normalize_query(query_text)
        normalized_filters = self.normalize_filters(filters)
        embedding_selection = self.provider_selection.resolve_embeddings(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        )
        embedding_candidate = (
            embedding_selection.candidates[0] if embedding_selection.candidates else None
        )

        conversation = self._resolve_or_create_conversation(
            auth=auth,
            query_text=query_text,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
        )
        resolved_conversation_id = conversation.id

        previous_messages = self._build_previous_messages(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            conversation_kind=conversation_kind,
        )
        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            kind=conversation_kind,
            role="user",
            content=query_text,
        )

        outline_grounding = self._maybe_build_document_outline_grounding(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if outline_grounding is not None:
            provider_candidates = self.provider_selection.resolve_chat(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
            ).candidates
            if not provider_candidates:
                raise ApiError(
                    code="LLM_UNAVAILABLE",
                    message="A chat model is required for document outline answers.",
                    status_code=503,
                )
            outline_chunks = self._build_outline_grounding_chunks(
                query_text=query_text,
                grounding_text=outline_grounding,
            )
            answer_result = self.answer.synthesize(
                retrieved_chunks=outline_chunks,
                query_text=self._build_outline_llm_query(query_text),
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
            )
            return self._persist_inventory_query_result(
                auth=auth,
                query_text=query_text,
                normalized_query=normalized_query,
                normalized_filters=normalized_filters,
                top_k=top_k,
                answer=answer_result.answer,
                conversation_id=resolved_conversation_id,
                conversation_kind=conversation_kind,
                search_mode=search_mode,
                confidence=answer_result.confidence,
                followup_items=self._generate_followups(
                    query_text=query_text,
                    answer_text=self._answer_to_followup_text(answer_result.answer),
                    tenant_id=auth.tenant_id,
                    previous_messages=previous_messages,
                    provider_candidates=provider_candidates,
                ),
                provider_metadata=self._provider_metadata(answer_result)
                or {
                    "type": "llm_grounded",
                    "model": "document_outline",
                },
            )

        inventory_answer = self._maybe_build_document_inventory_answer(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if inventory_answer is not None:
            provider_candidates = self.provider_selection.resolve_chat(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
            ).candidates
            if not provider_candidates:
                return self._persist_inventory_query_result(
                    auth=auth,
                    query_text=query_text,
                    normalized_query=normalized_query,
                    normalized_filters=normalized_filters,
                    top_k=top_k,
                    answer=inventory_answer,
                    conversation_id=resolved_conversation_id,
                    conversation_kind=conversation_kind,
                    search_mode=search_mode,
                    confidence=1.0,
                    followup_items=self._generate_followups(
                        query_text=query_text,
                        answer_text=self._answer_to_followup_text(inventory_answer),
                        tenant_id=auth.tenant_id,
                        previous_messages=previous_messages,
                        provider_candidates=[],
                    ),
                    provider_metadata={
                        "type": "system",
                        "model": "document_inventory_fallback",
                    },
                )
            inventory_chunks = self._build_inventory_grounding_chunks(
                query_text=query_text,
                grounding_text=inventory_answer,
            )
            answer_result = self.answer.synthesize(
                retrieved_chunks=inventory_chunks,
                query_text=self._build_inventory_llm_query(query_text),
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
            )
            return self._persist_inventory_query_result(
                auth=auth,
                query_text=query_text,
                normalized_query=normalized_query,
                normalized_filters=normalized_filters,
                top_k=top_k,
                answer=answer_result.answer,
                conversation_id=resolved_conversation_id,
                conversation_kind=conversation_kind,
                search_mode=search_mode,
                confidence=answer_result.confidence,
                followup_items=self._generate_followups(
                    query_text=query_text,
                    answer_text=self._answer_to_followup_text(answer_result.answer),
                    tenant_id=auth.tenant_id,
                    previous_messages=previous_messages,
                    provider_candidates=provider_candidates,
                ),
                provider_metadata=self._provider_metadata(answer_result)
                or {
                    "type": "llm_grounded",
                    "model": "document_inventory",
                },
            )

        provider_candidates = self.provider_selection.resolve_chat(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        ).candidates
        dataset_chunks = self._build_dataset_operation_chunks(
            auth=auth,
            query_text=query_text,
            attached_document_ids=attached_document_ids,
            provider_candidates=provider_candidates,
        )

        # A cached answer is safe only for a standalone turn whose document
        # access scope and indexed document versions are part of the key.
        # Follow-up turns must always see their conversation context.
        cache_key: str | None = None
        if not previous_messages and not dataset_chunks:
            accessible_document_ids = self.documents.get_accessible_document_ids_global(
                user_id=auth.user_id,
            )
            access_scope_version = self._build_access_scope_version(
                accessible_document_ids=accessible_document_ids,
            )
            selected_chat_provider = provider_candidates[0] if provider_candidates else None
            cache_key = self.build_cache_key(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                access_scope_version=access_scope_version,
                normalized_query=normalized_query,
                normalized_filters=normalized_filters,
                top_k=top_k,
                embedding_provider=(
                    embedding_candidate.provider_type
                    if embedding_candidate is not None
                    else self.settings.embedding_provider
                ),
                embedding_model=(
                    embedding_candidate.model_name
                    if embedding_candidate is not None
                    else self.settings.embedding_model
                ),
                chat_provider=(
                    selected_chat_provider.provider_type
                    if selected_chat_provider is not None
                    else self.settings.llm_provider
                ),
                chat_model=(
                    selected_chat_provider.model_name
                    if selected_chat_provider is not None
                    else self.settings.llm_model
                ),
                search_mode=search_mode,
            )

        cached_payload = self.cache.get(cache_key) if cache_key is not None else None
        cached = cached_payload is not None
        QUERY_CACHE_EVENTS_TOTAL.labels(event="hit" if cached else "miss").inc()

        answer_result = None  # type: ignore[assignment]
        trace = None

        if cached_payload is not None:
            answer = cast(
                str | StructuredAnswerResponse,
                cached_payload.get("answer", self.settings.query_no_result_answer_text),
            )
            confidence = float(cached_payload.get("confidence", 0.0))
            citations = cast(list[dict[str, Any]], list(cached_payload.get("citations", [])))
            retrieval_duration_ms = None
            answer_duration_ms = None
            retrieved_chunks = []
        else:
            retrieval_phase_start = time.perf_counter()
            retrieval_result = self._retrieve_with_trace(
                auth=auth,
                normalized_query=normalized_query,
                top_k=top_k,
                document_ids=document_ids,
                created_at_from=created_at_from,
                created_at_to=created_at_to,
                source_types=source_types,
                min_extraction_coverage=min_extraction_coverage,
                max_extraction_coverage=max_extraction_coverage,
                search_mode=search_mode,
            )
            retrieved_chunks = retrieval_result["retrieved_chunks"]
            if dataset_chunks:
                retrieved_chunks = [*dataset_chunks, *retrieved_chunks]
            trace = cast(TraceCollector, retrieval_result["trace"])
            retrieval_duration_ms = (time.perf_counter() - retrieval_phase_start) * 1000

            answer_start = time.perf_counter()
            from app.skills.services.prompt_injection import format_enabled_skills_prompt

            active_skills_prompt = format_enabled_skills_prompt(
                self.db,
                auth.tenant_id,
                auth.user_id,
                user_query=query_text,
            )
            effective_previous = (
                [
                    {"role": "system", "content": active_skills_prompt},
                    *list(previous_messages or []),
                ]
                if active_skills_prompt
                else previous_messages
            )
            answer_result = self.answer.synthesize(
                retrieved_chunks=retrieved_chunks,
                query_text=query_text,
                tenant_id=auth.tenant_id,
                previous_messages=effective_previous,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
            )
            QUERY_PIPELINE_DURATION_SECONDS.labels(segment="answer").observe(
                time.perf_counter() - answer_start
            )
            answer_duration_ms = (time.perf_counter() - answer_start) * 1000

            answer = answer_result.answer
            confidence = answer_result.confidence
            citations = [
                {
                    "document_id": citation.document_id,
                    "chunk_id": citation.chunk_id,
                    "filename": citation.filename,
                    "snippet": citation.snippet,
                    "similarity_score": citation.similarity_score,
                    "source_type": citation.source_type,
                    "section_header": citation.section_header,
                    "page_number": citation.page_number,
                    "source_row_numbers": list(citation.source_row_numbers or []),
                    "matched_row_count": citation.matched_row_count,
                }
                for citation in answer_result.citations
            ]

            if cache_key is not None:
                self.cache.set(
                    key=cache_key,
                    value={
                        "answer": self._serialize_answer_for_cache(answer),
                        "confidence": confidence,
                        "citations": citations,
                    },
                    ttl_seconds=self.settings.query_cache_ttl_seconds,
                )

        trace_id = self._resolve_trace_id()
        persist_start = time.perf_counter()

        query_row = self.queries.create_query(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query_text=query_text,
            normalized_query=normalized_query,
            filters=normalized_filters,
            top_k=top_k,
            cache_hit=cached,
            answer=self._answer_to_storage_text(answer),
            confidence=confidence,
            trace_id=trace_id,
        )

        citation_rows: list[QueryCitation] = []
        for index, citation in enumerate(citations, start=1):
            if citation.get("source_type") == "dataset":
                # Dataset references point to real documents and source rows but
                # have no document_chunks row to satisfy QueryCitation's FK.
                continue
            citation_rows.append(
                QueryCitation(
                    id=generate_uuid7_with_fallback(),
                    tenant_id=auth.tenant_id,
                    query_id=query_row.id,
                    document_id=uuid.UUID(str(citation["document_id"])),
                    chunk_id=uuid.UUID(str(citation["chunk_id"])),
                    snippet=str(citation["snippet"]),
                    similarity_score=float(citation["similarity_score"]),
                    rank=index,
                )
            )
        if citation_rows:
            self.queries.create_citations(tenant_id=auth.tenant_id, citations=citation_rows)

        usage = answer_result.usage if answer_result is not None else None
        if not cached and usage:
            self.billing.record_usage(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                query_id=query_row.id,
                operation="query_execution",
                input_tokens=usage.get("prompt_tokens", 0),
                output_tokens=usage.get("completion_tokens", 0),
                model_name=(
                    answer_result.model_name
                    if answer_result is not None and answer_result.model_name is not None
                    else self.settings.llm_model
                ),
            )

        reasoning_trace_data: dict[str, Any] | None = None
        if not cached and trace is not None:
            reasoning_trace_data = trace.to_dict()
            reasoning_trace_data["trace_id"] = trace_id

        followup_items = self._generate_followups(
            query_text=query_text,
            answer_text=self._answer_to_followup_text(answer),
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            provider_candidates=provider_candidates,
        )
        persisted_blocks = (
            self._build_persisted_block_payloads(answer)
            if isinstance(answer, StructuredAnswerResponse)
            else []
        )
        status_history = self._build_query_status_history(
            previous_message_count=len(previous_messages),
            cached=cached,
            search_mode=search_mode,
            top_k=top_k,
            retrieved_chunks=retrieved_chunks,
            citations=citations,
            trace=trace,
            answer_text=self._answer_to_storage_text(answer),
            followup_items=followup_items,
            persisted_blocks=persisted_blocks,
            retrieval_duration_ms=retrieval_duration_ms,
            answer_duration_ms=answer_duration_ms,
        )

        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            kind=conversation_kind,
            role="assistant",
            content=self._answer_to_storage_text(answer),
            metadata_json={
                "trace_id": trace_id,
                "confidence": confidence,
                "citations": citations,
                "search_mode": search_mode,
                "provider": self._provider_metadata(answer_result),
                "reasoning_trace": reasoning_trace_data,
                "structured_answer": (
                    answer.model_dump(mode="json")
                    if isinstance(answer, StructuredAnswerResponse)
                    else None
                ),
                "blocks": persisted_blocks,
                "status_history": status_history,
                "files": [],
                "output": self._build_output_summary_from_blocks(persisted_blocks),
                "follow_up_suggestions": followup_items,
            },
        )

        self._maybe_commit()
        QUERY_PIPELINE_DURATION_SECONDS.labels(segment="persist").observe(
            time.perf_counter() - persist_start
        )

        reasoning_trace_model: ReasoningTraceModel | None = None
        if reasoning_trace_data is not None:
            reasoning_trace_model = ReasoningTraceModel(**reasoning_trace_data)

        return QueryExecutionResult(
            answer=answer,
            confidence=confidence,
            citations=citations,
            trace_id=trace_id,
            cached=cached,
            conversation_id=resolved_conversation_id,
            reasoning_trace=reasoning_trace_model,
        )

    def _persist_inventory_query_result(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        normalized_query: str,
        normalized_filters: dict[str, Any],
        top_k: int,
        answer: str | StructuredAnswerResponse,
        conversation_id: uuid.UUID,
        conversation_kind: str = "query",
        search_mode: str,
        confidence: float = 1.0,
        followup_items: list[str] | None = None,
        provider_metadata: dict[str, Any] | None = None,
    ) -> QueryExecutionResult:
        trace_id = self._resolve_trace_id()
        citations: list[dict[str, Any]] = []

        self.queries.create_query(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query_text=query_text,
            normalized_query=normalized_query,
            filters=normalized_filters,
            top_k=top_k,
            cache_hit=False,
            answer=self._answer_to_storage_text(answer),
            confidence=confidence,
            trace_id=trace_id,
        )
        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            kind=conversation_kind,
            role="assistant",
            content=self._answer_to_followup_text(answer),
            metadata_json={
                "trace_id": trace_id,
                "confidence": confidence,
                "citations": citations,
                "search_mode": search_mode,
                "provider": provider_metadata
                or {
                    "type": "system",
                    "model": "document_inventory",
                },
                "reasoning_trace": None,
                "status_history": self._followup_status_history(list(followup_items or [])),
                "files": [],
                "output": [],
                "follow_up_suggestions": list(followup_items or []),
            },
        )
        self._maybe_commit()

        return QueryExecutionResult(
            answer=answer,
            confidence=confidence,
            citations=citations,
            trace_id=trace_id,
            cached=False,
            conversation_id=conversation_id,
            reasoning_trace=None,
        )

    @staticmethod
    def _merge_unique_structured_blocks(
        existing: list[dict[str, Any]],
        incoming: dict[str, Any],
    ) -> list[dict[str, Any]]:
        incoming_type = str(incoming.get("type", "")).strip()
        incoming_id = str(incoming.get("id", "")).strip()
        if not incoming_type or not incoming_id:
            return existing
        next_blocks = list(existing)
        for index, block in enumerate(next_blocks):
            if (
                str(block.get("type", "")).strip() == incoming_type
                and str(block.get("id", "")).strip() == incoming_id
            ):
                next_blocks[index] = incoming
                return next_blocks
        next_blocks.append(incoming)
        return next_blocks

    def _build_persisted_block_payloads(
        self,
        answer: StructuredAnswerResponse | None,
    ) -> list[dict[str, Any]]:
        if answer is None:
            return []
        blocks: list[dict[str, Any]] = []
        if answer.comparison_table is not None:
            blocks.append(self.answer._build_table_payload(answer.comparison_table, index=1))
        if answer.chart is not None:
            blocks.append(self.answer._build_chart_payload(answer.chart, index=1))
        if answer.diagram is not None:
            blocks.append(self.answer._build_diagram_payload(answer.diagram, index=1))
        return blocks

    def _provider_metadata(self, answer_result: Any | None) -> dict[str, Any] | None:
        if answer_result is None:
            return None

        provider_type = getattr(answer_result, "provider_type", None)
        if not isinstance(provider_type, str) or not provider_type:
            return None

        model_name = getattr(answer_result, "model_name", None)
        provider_source = getattr(answer_result, "provider_source", None)
        fallback_used = getattr(answer_result, "fallback_used", False)

        return {
            "type": provider_type,
            "model": model_name if isinstance(model_name, str) and model_name else None,
            "source": (
                provider_source if isinstance(provider_source, str) and provider_source else None
            ),
            "fallback_used": bool(fallback_used),
        }

    def _build_previous_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        conversation_kind: str = "query",
    ) -> list[dict[str, str]]:
        history = self.chat.get_messages(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            kind=conversation_kind,
            limit=10,
        )
        return [
            {"role": m.role, "content": self._message_content_to_text(m.content)} for m in history
        ]

    def _retrieve_with_trace(
        self,
        *,
        auth: AuthContext,
        normalized_query: str,
        top_k: int,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
        source_types: list[str] | None,
        min_extraction_coverage: float | None,
        max_extraction_coverage: float | None,
        search_mode: str,
    ) -> dict[str, Any]:
        trace = TraceCollector()
        trace.start_stage("retrieval")
        retrieval_start = time.perf_counter()

        retrieved_chunks = self.retrieval.retrieve(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query=normalized_query,
            top_k=top_k,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
            source_types=source_types,
            min_extraction_coverage=min_extraction_coverage,
            max_extraction_coverage=max_extraction_coverage,
            search_mode=search_mode,
            trace=trace,
        )

        QUERY_PIPELINE_DURATION_SECONDS.labels(segment="retrieve").observe(
            time.perf_counter() - retrieval_start
        )

        hit_doc_ids = list({c.document_id for c in retrieved_chunks})
        if hit_doc_ids:
            biblio_chunks = self.retrieval.get_document_references(
                tenant_id=auth.tenant_id,
                document_ids=hit_doc_ids,
            )
            existing_chunk_ids = {c.chunk_id for c in retrieved_chunks}
            for chunk in biblio_chunks:
                if chunk.chunk_id not in existing_chunk_ids:
                    retrieved_chunks.insert(0, chunk)
                    existing_chunk_ids.add(chunk.chunk_id)

        trace.end_stage("retrieval")
        return {"retrieved_chunks": retrieved_chunks, "trace": trace}

    def _build_citation_dicts(self, chunks: list[RetrievedChunk]) -> list[dict[str, Any]]:
        return [
            {
                "document_id": str(c.document_id),
                "chunk_id": str(c.chunk_id),
                "filename": c.filename,
                "snippet": SnippetService.clean(c.content, 240),
                "similarity_score": round(c.similarity_score, 6),
                "source_type": c.source_type,
                "section_header": c.section_header,
                "page_number": c.page_number,
                "source_row_numbers": list(c.source_row_numbers or []),
                "matched_row_count": c.matched_row_count,
            }
            for c in chunks[:3]
        ]

    def _generate_followups(
        self,
        *,
        query_text: str,
        answer_text: str,
        tenant_id: uuid.UUID,
        previous_messages: list[dict[str, str]] | None,
        provider_candidates: list[ProviderSelectionCandidate],
    ) -> list[str]:
        if not answer_text.strip():
            return []
        payload = self.followups.generate(
            query_text=query_text,
            answer_text=answer_text,
            tenant_id=tenant_id,
            previous_messages=previous_messages,
            provider_candidates=provider_candidates,
        )
        return payload.follow_ups

    @staticmethod
    def _build_followup_events(items: list[str]) -> list[StreamEvent]:
        if not items:
            return []
        return [
            QueryExecutionMixin._status_event(
                code="followups",
                label="Preparing Follow-ups",
                state="running",
                detail="Preparing suggested next questions",
            ),
            StreamEvent(event="followups", data={"items": items}),
            QueryExecutionMixin._status_event(
                code="followups",
                label="Preparing Follow-ups",
                state="completed",
                detail=f"Prepared {len(items)} follow-up suggestions",
            ),
        ]

    @staticmethod
    def _status_timestamp() -> str:
        return datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")

    @classmethod
    def _status_event(
        cls,
        *,
        code: str,
        label: str,
        state: str,
        detail: str | None = None,
        duration_ms: float | None = None,
        timestamp: str | None = None,
    ) -> StreamEvent:
        payload: dict[str, Any] = {
            "code": code,
            "label": label,
            "state": state,
            "timestamp": timestamp or cls._status_timestamp(),
        }
        if detail:
            payload["detail"] = detail
        if duration_ms is not None:
            payload["duration_ms"] = round(duration_ms, 2)
        return StreamEvent(event="status", data=payload)

    @staticmethod
    def _distinct_document_count(chunks: list[RetrievedChunk]) -> int:
        return len({chunk.document_id for chunk in chunks})

    @classmethod
    def _build_query_status_history(
        cls,
        *,
        previous_message_count: int,
        cached: bool,
        search_mode: str,
        top_k: int,
        retrieved_chunks: list[RetrievedChunk],
        citations: list[dict[str, Any]],
        trace: TraceCollector | None,
        answer_text: str,
        followup_items: list[str],
        persisted_blocks: list[dict[str, Any]] | None = None,
        retrieval_duration_ms: float | None = None,
        answer_duration_ms: float | None = None,
    ) -> list[dict[str, Any]]:
        history: list[dict[str, Any]] = []
        steps = [
            cls._status_event(
                code="context",
                label="Loading Conversation Context",
                state="completed",
                detail=(
                    f"Loaded {previous_message_count} prior messages"
                    if previous_message_count
                    else "No prior messages in this conversation"
                ),
            ),
            cls._status_event(
                code="retrieval",
                label="Retrieving Evidence",
                state="completed",
                detail=(
                    "Served from cache"
                    if cached
                    else (
                        f"{search_mode} search retrieved {len(retrieved_chunks)} chunks "
                        f"from {cls._distinct_document_count(retrieved_chunks)} documents "
                        + (
                            (
                                f"(adaptive depth "
                                f"{trace.metadata.get('effective_retrieve_top_k', top_k)} / "
                                f"{trace.metadata.get('effective_rerank_top_k', top_k)} / "
                                f"{trace.metadata.get('effective_answer_top_k', top_k)})"
                            )
                            if trace is not None
                            else f"(top_k {top_k})"
                        )
                    )
                ),
                duration_ms=retrieval_duration_ms,
            ),
            cls._status_event(
                code="grounding",
                label="Grounding Answer",
                state="completed",
                detail=(
                    f"Prepared {len(citations)} citations from {len(retrieved_chunks)} retrieved chunks"
                ),
            ),
        ]
        if trace is not None:
            trace_data = trace.to_dict()
            rerank_suffix = ""
            if trace.metadata.get("reranking_applied") and isinstance(
                trace.metadata.get("reranker_model"), str
            ):
                rerank_suffix = f" · reranked with {trace.metadata['reranker_model']}"
            depth_suffix = ""
            if (
                trace.metadata.get("retrieval_depth_mode") == "adaptive"
                and isinstance(trace.metadata.get("effective_retrieve_top_k"), int)
                and isinstance(trace.metadata.get("effective_rerank_top_k"), int)
                and isinstance(trace.metadata.get("effective_answer_top_k"), int)
            ):
                depth_suffix = (
                    " · adaptive depth "
                    f"{trace.metadata['effective_retrieve_top_k']}/"
                    f"{trace.metadata['effective_rerank_top_k']}/"
                    f"{trace.metadata['effective_answer_top_k']}"
                )
            steps.append(
                cls._status_event(
                    code="trace",
                    label="Analytic Reasoning Trace",
                    state="completed",
                    detail=(
                        f"Searched {trace_data['chunks_searched']} chunks, "
                        f"evaluated {trace_data['chunks_evaluated']}, "
                        f"selected {trace_data['chunks_selected']}{rerank_suffix}{depth_suffix}"
                    ),
                )
            )
        steps.append(
            cls._status_event(
                code="synthesis",
                label="Synthesizing Answer",
                state="completed",
                detail=f"Generated {len(answer_text)} characters of answer content",
                duration_ms=answer_duration_ms,
            )
        )
        if persisted_blocks:
            steps.append(
                cls._status_event(
                    code="outputs",
                    label="Rendering Structured Outputs",
                    state="completed",
                    detail=f"Prepared {len(persisted_blocks)} structured output blocks",
                )
            )
        for step in steps:
            history = cls._append_status_history_entry(history, step.data)
        for event in cls._build_followup_events(followup_items):
            if event.event == "status":
                history = cls._append_status_history_entry(history, event.data)
        return history

    @staticmethod
    def _extract_stream_payload(event_str: str) -> dict[str, Any] | None:
        try:
            data_line = next(line for line in event_str.splitlines() if line.startswith("data:"))
        except StopIteration:
            return None
        try:
            payload = json.loads(data_line[5:].strip())
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _append_status_history_entry(
        history: list[dict[str, Any]], payload: dict[str, Any]
    ) -> list[dict[str, Any]]:
        label = str(payload.get("label", "")).strip()
        if not label:
            return history
        duration_value = payload.get("duration_ms")
        entry = {
            "code": (str(payload.get("code")).strip() if payload.get("code") is not None else None),
            "label": label,
            "state": str(payload.get("state") or "running"),
            "detail": (
                str(payload.get("detail")).strip() if payload.get("detail") is not None else None
            ),
            "timestamp": (
                str(payload.get("timestamp")).strip()
                if payload.get("timestamp") is not None
                else QueryExecutionMixin._status_timestamp()
            ),
            "duration_ms": (
                round(float(duration_value), 2) if isinstance(duration_value, int | float) else None
            ),
        }
        last = history[-1] if history else None
        if (
            last
            and last.get("code") == entry["code"]
            and last.get("label") == entry["label"]
            and last.get("state") == entry["state"]
            and last.get("detail") == entry["detail"]
        ):
            return history
        return [*history, entry]

    @classmethod
    def _followup_status_history(cls, items: list[str]) -> list[dict[str, Any]]:
        history: list[dict[str, Any]] = []
        for event in cls._build_followup_events(items):
            if event.event == "status":
                history = cls._append_status_history_entry(history, event.data)
        return history

    @staticmethod
    def _build_output_summary_from_blocks(
        blocks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        summaries: list[dict[str, Any]] = []
        for index, block in enumerate(blocks):
            block_type = str(block.get("type", "output")).strip() or "output"
            title = str(block.get("title") or f"{block_type.replace('_', ' ').title()} {index + 1}")
            detail = block.get("description")
            if not isinstance(detail, str) or not detail.strip():
                if block_type == "table":
                    rows = block.get("rows")
                    detail = f"{len(rows)} rows" if isinstance(rows, list) else None
                elif block_type == "chart":
                    series = block.get("series")
                    detail = f"{len(series)} points" if isinstance(series, list) else None
                elif block_type == "card":
                    content = block.get("content")
                    detail = content if isinstance(content, str) and content.strip() else None
                else:
                    detail = None
            summaries.append(
                {
                    "id": str(block.get("id") or f"output-{index}"),
                    "type": block_type,
                    "title": title,
                    "description": detail,
                }
            )
        return summaries

    @staticmethod
    def _message_content_to_text(content: Any) -> str:
        if isinstance(content, StructuredAnswerResponse):
            return json.dumps(content.model_dump(mode="json"), ensure_ascii=False)
        return str(content)

    @staticmethod
    def _answer_to_followup_text(answer: str | StructuredAnswerResponse) -> str:
        if isinstance(answer, StructuredAnswerResponse):
            sections: list[str] = []
            if answer.key_findings:
                sections.append("\n".join(answer.key_findings))
            if answer.detailed_analysis:
                sections.append(answer.detailed_analysis)
            if answer.limitations:
                sections.append(answer.limitations)
            if answer.conclusion:
                sections.append(answer.conclusion)
            return "\n\n".join(section.strip() for section in sections if section.strip())
        return str(answer)

    @staticmethod
    def _serialize_answer_for_cache(answer: str | StructuredAnswerResponse) -> Any:
        if isinstance(answer, StructuredAnswerResponse):
            return answer.model_dump(mode="json")
        return answer

    @staticmethod
    def _answer_to_storage_text(answer: str | StructuredAnswerResponse) -> str:
        if isinstance(answer, StructuredAnswerResponse):
            return json.dumps(answer.model_dump(mode="json"), ensure_ascii=False)
        return str(answer)

    def _maybe_commit(self) -> None:
        if self.settings.env == "test":
            self.db.flush()
        else:
            self.db.commit()

    @staticmethod
    def _resolve_trace_id() -> str:
        return get_trace_id() or f"trc_{generate_uuid7_with_fallback()}"

    def _validate_top_k(self, top_k: int) -> None:
        if top_k < self.settings.query_top_k_min or top_k > self.settings.query_top_k_max:
            raise ApiError(
                code="TOP_K_OUT_OF_RANGE",
                message="top_k is outside allowed bounds.",
                status_code=400,
                details={
                    "min": self.settings.query_top_k_min,
                    "max": self.settings.query_top_k_max,
                },
            )

    @staticmethod
    def normalize_query(query_text: str) -> str:
        return " ".join(query_text.strip().split()).lower()
