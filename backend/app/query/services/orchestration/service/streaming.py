"""QueryService streaming mixin (9 methods)."""

from __future__ import annotations

from app.query.services.orchestration.service._base import QueryServiceMixinBase
from app.query.services.orchestration.service.constants import (
    UTC,
    AnswerService,
    Any,
    ApiError,
    AsyncIterator,
    AuthContext,
    ProviderSelectionCandidate,
    QueryClassifier,
    RetrievedChunk,
    StreamEvent,
    TraceCollector,
    asyncio,
    cast,
    datetime,
    generate_uuid7_with_fallback,
    json,
    logger,
    time,
    uuid,
)


class QueryStreamingMixin(QueryServiceMixinBase):
    async def stream_execute(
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
    ) -> AsyncIterator[str]:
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
        self.normalize_filters(filters)
        conversation = self._resolve_or_create_conversation(
            auth=auth,
            query_text=query_text,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
        )
        resolved_conversation_id = conversation.id

        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            kind=conversation_kind,
            role="user",
            content=query_text,
        )
        self._maybe_commit()

        provider_candidates = self.provider_selection.resolve_chat(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        ).candidates
        outline_grounding = self._maybe_build_document_outline_grounding(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if outline_grounding is not None:
            start_event = StreamEvent(
                event="start",
                data={
                    "message_id": str(generate_uuid7_with_fallback()),
                    "conversation_id": str(resolved_conversation_id),
                    "started_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
                    "operation": "new_turn",
                },
            )
            yield AnswerService.encode_sse_event(start_event)
            previous_messages = self._build_previous_messages(
                tenant_id=auth.tenant_id,
                conversation_id=resolved_conversation_id,
            )
            trace_id = self._resolve_trace_id()
            yield AnswerService.encode_sse_event(
                StreamEvent(
                    event="meta",
                    data={
                        "conversation_id": str(resolved_conversation_id),
                        "message_id": None,
                        "trace_id": trace_id,
                        "confidence": 1.0,
                        "cached": False,
                        "query_type": "document_outline",
                        "source_count": 0,
                    },
                )
            )
            full_answer_parts: list[str] = []
            latest_replace_content: str | None = None
            outline_thinking_parts: list[str] = []
            async for event in self.answer.stream_synthesize_events_async(
                retrieved_chunks=self._build_outline_grounding_chunks(
                    query_text=query_text,
                    grounding_text=outline_grounding,
                ),
                query_text=self._build_outline_llm_query(query_text),
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
                thinking_enabled=thinking_enabled,
            ):
                if event.event == "delta":
                    text = str(event.data.get("text", ""))
                    if text:
                        full_answer_parts.append(text)
                elif event.event == "thinking":
                    text = str(event.data.get("text", ""))
                    if text:
                        outline_thinking_parts.append(text)
                elif event.event == "replace":
                    replace_content = str(event.data.get("content", "")).strip()
                    if replace_content:
                        latest_replace_content = replace_content
                yield AnswerService.encode_sse_event(event)

            final_text = latest_replace_content or "".join(full_answer_parts).strip()
            followup_items = self._generate_followups(
                query_text=query_text,
                answer_text=final_text,
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                provider_candidates=provider_candidates,
            )
            followup_status_history = self._followup_status_history(followup_items)
            for event in self._build_followup_events(followup_items):
                yield AnswerService.encode_sse_event(event)

            if not final_text:
                yield AnswerService.encode_sse_event(
                    StreamEvent(
                        event="error",
                        data={
                            "code": "STREAM_EMPTY_PROVIDER_RESPONSE",
                            "message": "The chat model did not return an answer.",
                        },
                    )
                )
                return

            try:
                self.chat.add_message(
                    tenant_id=auth.tenant_id,
                    conversation_id=resolved_conversation_id,
                    kind=conversation_kind,
                    role="assistant",
                    content=final_text,
                    metadata_json={
                        "trace_id": trace_id,
                        "confidence": 1.0,
                        "citations": [],
                        "search_mode": search_mode,
                        "provider": {
                            "type": "llm_grounded",
                            "model": "document_outline",
                        },
                        "reasoning_trace": None,
                        "status_history": followup_status_history,
                        "files": [],
                        "output": [],
                        "thinking": (
                            {
                                "content": "".join(outline_thinking_parts).strip(),
                                "enabled": thinking_enabled,
                            }
                            if outline_thinking_parts
                            else None
                        ),
                        "follow_up_suggestions": followup_items,
                    },
                )
                self._maybe_commit()
            except Exception:  # noqa: BLE001
                logger.exception("Failed to persist grounded outline assistant response.")
            yield AnswerService.encode_sse_event(
                StreamEvent(event="done", data={"completed": True})
            )
            return

        inventory_answer = self._maybe_build_document_inventory_answer(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if inventory_answer is not None:
            previous_messages = self._build_previous_messages(
                tenant_id=auth.tenant_id,
                conversation_id=resolved_conversation_id,
            )
            start_event = StreamEvent(
                event="start",
                data={
                    "message_id": str(generate_uuid7_with_fallback()),
                    "conversation_id": str(resolved_conversation_id),
                    "started_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
                    "operation": "new_turn",
                },
            )
            yield AnswerService.encode_sse_event(start_event)
            trace_id = self._resolve_trace_id()
            yield AnswerService.encode_sse_event(
                StreamEvent(
                    event="meta",
                    data={
                        "conversation_id": str(resolved_conversation_id),
                        "message_id": None,
                        "trace_id": trace_id,
                        "confidence": 1.0,
                        "cached": False,
                        "query_type": "document_inventory",
                        "source_count": 0,
                    },
                )
            )
            if not provider_candidates:
                yield AnswerService.encode_sse_event(
                    StreamEvent(
                        event="replace",
                        data={
                            "content": inventory_answer,
                            "format": "markdown",
                            "structured": None,
                        },
                    )
                )
                followup_items = self._generate_followups(
                    query_text=query_text,
                    answer_text=inventory_answer,
                    tenant_id=auth.tenant_id,
                    previous_messages=previous_messages,
                    provider_candidates=[],
                )
                for event in self._build_followup_events(followup_items):
                    yield AnswerService.encode_sse_event(event)
                yield AnswerService.encode_sse_event(
                    StreamEvent(event="done", data={"completed": True})
                )
                followup_status_history = self._followup_status_history(followup_items)
                try:
                    self.chat.add_message(
                        tenant_id=auth.tenant_id,
                        conversation_id=resolved_conversation_id,
                        kind=conversation_kind,
                        role="assistant",
                        content=inventory_answer,
                        metadata_json={
                            "trace_id": trace_id,
                            "confidence": 1.0,
                            "citations": [],
                            "search_mode": search_mode,
                            "provider": {
                                "type": "system",
                                "model": "document_inventory_fallback",
                            },
                            "reasoning_trace": None,
                            "status_history": followup_status_history,
                            "files": [],
                            "output": [],
                            "thinking": None,
                            "follow_up_suggestions": followup_items,
                        },
                    )
                    self._maybe_commit()
                except Exception:  # noqa: BLE001
                    logger.exception("Failed to persist fallback inventory assistant response.")
                return
            inventory_chunks = self._build_inventory_grounding_chunks(
                query_text=query_text,
                grounding_text=inventory_answer,
            )
            full_answer_parts = []
            latest_replace_content = None
            inventory_thinking_parts: list[str] = []
            async for event in self.answer.stream_synthesize_events_async(
                retrieved_chunks=inventory_chunks,
                query_text=self._build_inventory_llm_query(query_text),
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
                thinking_enabled=thinking_enabled,
            ):
                if event.event == "delta":
                    text = str(event.data.get("text", ""))
                    if text:
                        full_answer_parts.append(text)
                elif event.event == "thinking":
                    text = str(event.data.get("text", ""))
                    if text:
                        inventory_thinking_parts.append(text)
                elif event.event == "replace":
                    replace_content = str(event.data.get("content", "")).strip()
                    if replace_content:
                        latest_replace_content = replace_content
                yield AnswerService.encode_sse_event(event)

            final_text = latest_replace_content or "".join(full_answer_parts).strip()
            followup_items = self._generate_followups(
                query_text=query_text,
                answer_text=final_text,
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                provider_candidates=provider_candidates,
            )
            followup_status_history = self._followup_status_history(followup_items)
            for event in self._build_followup_events(followup_items):
                yield AnswerService.encode_sse_event(event)

            if not final_text:
                yield AnswerService.encode_sse_event(
                    StreamEvent(
                        event="error",
                        data={
                            "code": "STREAM_EMPTY_PROVIDER_RESPONSE",
                            "message": "The chat model did not return an answer.",
                        },
                    )
                )
                return

            try:
                self.chat.add_message(
                    tenant_id=auth.tenant_id,
                    conversation_id=resolved_conversation_id,
                    kind=conversation_kind,
                    role="assistant",
                    content=final_text,
                    metadata_json={
                        "trace_id": trace_id,
                        "confidence": 1.0,
                        "citations": [],
                        "search_mode": search_mode,
                        "provider": {
                            "type": "llm_grounded",
                            "model": "document_inventory",
                        },
                        "reasoning_trace": None,
                        "status_history": followup_status_history,
                        "files": [],
                        "output": [],
                        "thinking": (
                            {
                                "content": "".join(inventory_thinking_parts).strip(),
                                "enabled": thinking_enabled,
                            }
                            if inventory_thinking_parts
                            else None
                        ),
                        "follow_up_suggestions": followup_items,
                    },
                )
                self._maybe_commit()
            except Exception:  # noqa: BLE001
                logger.exception("Failed to persist grounded inventory assistant response.")
            yield AnswerService.encode_sse_event(
                StreamEvent(event="done", data={"completed": True})
            )
            return

        start_event = StreamEvent(
            event="start",
            data={
                "message_id": str(generate_uuid7_with_fallback()),
                "conversation_id": str(resolved_conversation_id),
                "started_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
                "operation": "new_turn",
            },
        )
        yield AnswerService.encode_sse_event(start_event)

        previous_messages = self._build_previous_messages(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            conversation_kind=conversation_kind,
        )
        pre_stream_status_history: list[dict[str, Any]] = []
        context_status = self._status_event(
            code="context",
            label="Loading Conversation Context",
            state="completed",
            detail=(
                f"Loaded {len(previous_messages)} prior messages"
                if previous_messages
                else "No prior messages in this conversation"
            ),
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, context_status.data
        )
        yield AnswerService.encode_sse_event(context_status)
        query_type = QueryClassifier.classify(query_text)
        provider_candidates = self.provider_selection.resolve_chat(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        ).candidates
        dataset_status = self._status_event(
            code="dataset_query",
            label="Checking attached tables",
            state="running",
            detail="Preparing exact calculations from indexed CSV or TSV files",
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, dataset_status.data
        )
        yield AnswerService.encode_sse_event(dataset_status)
        try:
            dataset_chunks = await asyncio.to_thread(
                self._build_dataset_operation_chunks,
                auth=auth,
                query_text=query_text,
                attached_document_ids=attached_document_ids,
                provider_candidates=provider_candidates,
            )
        except ApiError as exc:
            yield AnswerService.encode_sse_event(
                StreamEvent(event="error", data={"code": exc.code, "message": exc.message})
            )
            return
        dataset_completed = self._status_event(
            code="dataset_query",
            label="Checking attached tables",
            state="completed",
            detail=(
                f"Computed results from {len(dataset_chunks)} attached table(s)"
                if dataset_chunks
                else "No exact table calculation was needed"
            ),
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, dataset_completed.data
        )
        yield AnswerService.encode_sse_event(dataset_completed)
        retrieval_running_status = self._status_event(
            code="retrieval",
            label="Retrieving Evidence",
            state="running",
            detail=f"{search_mode} search in progress (top_k {top_k})",
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, retrieval_running_status.data
        )
        yield AnswerService.encode_sse_event(retrieval_running_status)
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
        retrieval_completed_status = self._status_event(
            code="retrieval",
            label="Retrieving Evidence",
            state="completed",
            detail=(
                f"Retrieved {len(retrieved_chunks)} chunks from "
                f"{self._distinct_document_count(retrieved_chunks)} documents"
            ),
            duration_ms=retrieval_duration_ms,
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, retrieval_completed_status.data
        )
        yield AnswerService.encode_sse_event(retrieval_completed_status)

        confidence = self.answer._calculate_confidence(retrieved_chunks)
        citations = self._build_citation_dicts(retrieved_chunks)
        trace_id = self._resolve_trace_id()
        reasoning_trace_data = trace.to_dict()
        grounding_status = self._status_event(
            code="grounding",
            label="Grounding Answer",
            state="completed",
            detail=(
                f"Prepared {len(citations)} citations from {len(retrieved_chunks)} retrieved chunks"
            ),
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, grounding_status.data
        )
        yield AnswerService.encode_sse_event(grounding_status)
        trace_status = self._status_event(
            code="trace",
            label="Analytic Reasoning Trace",
            state="completed",
            detail=(
                f"Searched {reasoning_trace_data['chunks_searched']} chunks, "
                f"evaluated {reasoning_trace_data['chunks_evaluated']}, "
                f"selected {reasoning_trace_data['chunks_selected']}"
                + (
                    f" · reranked with {trace.metadata['reranker_model']}"
                    if trace.metadata.get("reranking_applied")
                    and isinstance(trace.metadata.get("reranker_model"), str)
                    else ""
                )
            ),
        )
        pre_stream_status_history = self._append_status_history_entry(
            pre_stream_status_history, trace_status.data
        )
        yield AnswerService.encode_sse_event(trace_status)

        # Extract provider info for meta event
        selected_candidate = (
            provider_candidates[0] if provider_candidates else self.answer._env_provider_candidate()
        )

        metadata_event = StreamEvent(
            event="meta",
            data={
                "conversation_id": str(resolved_conversation_id),
                "message_id": None,
                "trace_id": trace_id,
                "confidence": round(confidence, 6),
                "cached": False,
                "query_type": (
                    query_type.value if hasattr(query_type, "value") else str(query_type)
                ),
                "source_count": len(citations),
                "reasoning_trace": reasoning_trace_data,
                "model_name": selected_candidate.model_name
                or selected_candidate.provider_type
                or "DeepSpace AI",
                "provider_type": selected_candidate.provider_type,
                "context_limit": selected_candidate.context_window,
                "context_limit_source": selected_candidate.context_window_source,
            },
        )
        yield AnswerService.encode_sse_event(metadata_event)

        if reasoning_trace_data is not None:
            trace_event = StreamEvent(
                event="trace",
                data={
                    "trace": {
                        **reasoning_trace_data,
                        "trace_id": trace_id,
                    }
                },
            )
            yield AnswerService.encode_sse_event(trace_event)

        full_answer_parts = []
        latest_replace_content = None
        latest_replace_structured: dict[str, Any] | None = None
        streamed_blocks: list[dict[str, Any]] = []
        streamed_thinking_parts: list[str] = []
        streamed_status_history: list[dict[str, Any]] = [*pre_stream_status_history]
        streamed_files: list[dict[str, Any]] = []
        streamed_output: list[dict[str, Any]] = []
        synthesis_running_status = self._status_event(
            code="synthesis",
            label="Synthesizing Answer",
            state="running",
            detail=(
                f"Generating a {query_type.value if hasattr(query_type, 'value') else str(query_type)} answer"
            ),
        )
        streamed_status_history = self._append_status_history_entry(
            streamed_status_history, synthesis_running_status.data
        )
        yield AnswerService.encode_sse_event(synthesis_running_status)
        synthesis_phase_start = time.perf_counter()

        async for event_str in self._stream_answer_events(
            auth=auth,
            query_text=query_text,
            query_type=query_type,
            retrieved_chunks=retrieved_chunks,
            previous_messages=previous_messages,
            citations=citations,
            provider_candidates=provider_candidates,
            thinking_enabled=thinking_enabled,
        ):
            if event_str.startswith("event: delta"):
                # Extract text payload for persistence accumulation.
                try:
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    text = str(payload.get("text", ""))
                    if text:
                        full_answer_parts.append(text)
                except Exception:  # noqa: BLE001
                    logger.debug("Failed to parse streamed delta payload.", exc_info=True)
            elif event_str.startswith("event: replace"):
                try:
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    replace_content = str(payload.get("content", "")).strip()
                    if replace_content:
                        latest_replace_content = replace_content
                    structured_payload = payload.get("structured")
                    if isinstance(structured_payload, dict):
                        latest_replace_structured = structured_payload
                except Exception:  # noqa: BLE001
                    logger.debug("Failed to parse streamed replace payload.", exc_info=True)
            elif any(
                event_str.startswith(f"event: {name}")
                for name in ("table", "chart", "card", "diagram")
            ):
                try:
                    event_name = next(
                        line[6:].strip()
                        for line in event_str.splitlines()
                        if line.startswith("event:")
                    )
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    if isinstance(payload, dict):
                        streamed_blocks = self._merge_unique_structured_blocks(
                            streamed_blocks,
                            {
                                **payload,
                                "type": event_name,
                            },
                        )
                except Exception:  # noqa: BLE001
                    logger.debug("Failed to parse streamed block payload.", exc_info=True)
            elif event_str.startswith("event: thinking"):
                try:
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    text = str(payload.get("text", ""))
                    if text:
                        streamed_thinking_parts.append(text)
                except Exception:  # noqa: BLE001
                    logger.debug("Failed to parse streamed thinking payload.", exc_info=True)
            elif event_str.startswith("event: status"):
                payload = self._extract_stream_payload(event_str)
                if payload is not None:
                    streamed_status_history = self._append_status_history_entry(
                        streamed_status_history, payload
                    )
            elif event_str.startswith("event: files"):
                payload = self._extract_stream_payload(event_str)
                items = payload.get("items") if payload is not None else None
                if isinstance(items, list):
                    streamed_files = [item for item in items if isinstance(item, dict)]
            elif event_str.startswith("event: output"):
                payload = self._extract_stream_payload(event_str)
                items = payload.get("items") if payload is not None else None
                if isinstance(items, list):
                    streamed_output = [item for item in items if isinstance(item, dict)]

            yield event_str

        final_text = latest_replace_content or "".join(full_answer_parts).strip()
        streamed_status_history = self._append_status_history_entry(
            streamed_status_history,
            self._status_event(
                code="synthesis",
                label="Synthesizing Answer",
                state="completed",
                detail=f"Generated {len(final_text)} characters of answer content",
                duration_ms=(time.perf_counter() - synthesis_phase_start) * 1000,
            ).data,
        )
        if streamed_blocks:
            streamed_status_history = self._append_status_history_entry(
                streamed_status_history,
                self._status_event(
                    code="outputs",
                    label="Rendering Structured Outputs",
                    state="completed",
                    detail=f"Prepared {len(streamed_blocks)} structured output blocks",
                ).data,
            )
        if not streamed_status_history or streamed_status_history[-1].get("code") != "trace":
            streamed_status_history = self._append_status_history_entry(
                streamed_status_history,
                self._status_event(
                    code="trace",
                    label="Analytic Reasoning Trace",
                    state="completed",
                    detail=(
                        f"Searched {reasoning_trace_data['chunks_searched']} chunks, "
                        f"evaluated {reasoning_trace_data['chunks_evaluated']}, "
                        f"selected {reasoning_trace_data['chunks_selected']}"
                    ),
                ).data,
            )
        followup_items = self._generate_followups(
            query_text=query_text,
            answer_text=final_text,
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            provider_candidates=provider_candidates,
        )
        for event in self._build_followup_events(followup_items):
            if event.event == "status":
                streamed_status_history = self._append_status_history_entry(
                    streamed_status_history, event.data
                )
            yield AnswerService.encode_sse_event(event)

        if not final_text:
            yield AnswerService.encode_sse_event(
                StreamEvent(
                    event="error",
                    data={
                        "code": "STREAM_EMPTY_PROVIDER_RESPONSE",
                        "message": "The chat model did not return an answer.",
                    },
                )
            )
            return

        terminal_status = self._status_event(
            code="complete",
            label="Completed",
            state="completed",
            detail="Stream finished successfully",
        )
        streamed_status_history = self._append_status_history_entry(
            streamed_status_history, terminal_status.data
        )

        try:
            persisted_structured = (
                latest_replace_structured if isinstance(latest_replace_structured, dict) else None
            )
            self.chat.add_message(
                tenant_id=auth.tenant_id,
                conversation_id=resolved_conversation_id,
                kind=conversation_kind,
                role="assistant",
                content=final_text,
                metadata_json={
                    "trace_id": trace_id,
                    "confidence": round(confidence, 6),
                    "citations": citations,
                    "search_mode": search_mode,
                    "reasoning_trace": reasoning_trace_data,
                    "thinking": (
                        {
                            "content": "".join(streamed_thinking_parts).strip(),
                            "enabled": thinking_enabled,
                        }
                        if streamed_thinking_parts
                        else None
                    ),
                    "structured_answer": persisted_structured,
                    "blocks": streamed_blocks,
                    "status_history": streamed_status_history,
                    "files": streamed_files,
                    "output": (
                        streamed_output
                        if streamed_output
                        else self._build_output_summary_from_blocks(streamed_blocks)
                    ),
                    "follow_up_suggestions": followup_items,
                },
            )
            self._maybe_commit()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist streamed assistant response.")
        yield AnswerService.encode_sse_event(StreamEvent(event="done", data={"completed": True}))
        yield AnswerService.encode_sse_event(terminal_status)

    async def regenerate_message_stream(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        assistant_message_id: uuid.UUID,
        conversation_kind: str = "query",
        top_k: int,
        search_mode: str,
        document_id: uuid.UUID | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        user_message, assistant_message = self.chat.get_latest_turn_pair(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=conversation_kind,
        )
        if user_message is None or assistant_message is None:
            raise ApiError(
                code="TURN_NOT_FOUND",
                message="Latest conversation turn was not found.",
                status_code=404,
            )
        if assistant_message.id != assistant_message_id:
            raise ApiError(
                code="MESSAGE_REGENERATE_NOT_ALLOWED",
                message="Only the latest assistant message can be regenerated.",
                status_code=409,
            )
        async for chunk in self._stream_existing_turn_response(
            auth=auth,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
            user_message=user_message,
            assistant_message=assistant_message,
            query_text=self._message_display_content(user_message),
            top_k=top_k,
            search_mode=search_mode,
            document_id=document_id,
            operation="regenerate",
            thinking_enabled=thinking_enabled,
        ):
            yield chunk

    async def edit_and_regenerate_message_stream(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        user_message_id: uuid.UUID,
        conversation_kind: str = "query",
        updated_content: str,
        top_k: int,
        search_mode: str,
        document_id: uuid.UUID | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        user_message, assistant_message = self.chat.get_latest_turn_pair(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=conversation_kind,
        )
        if user_message is None or assistant_message is None:
            raise ApiError(
                code="TURN_NOT_FOUND",
                message="Latest conversation turn was not found.",
                status_code=404,
            )
        if user_message.id != user_message_id:
            raise ApiError(
                code="MESSAGE_EDIT_NOT_ALLOWED",
                message="Only the latest user message can be edited.",
                status_code=409,
            )

        self.chat.create_message_version(
            tenant_id=auth.tenant_id,
            message_id=user_message.id,
            content=updated_content,
            metadata_json=self._message_active_metadata(user_message),
            source_type="user_edit",
            activate=True,
        )
        self._maybe_commit()
        refreshed_user = self.chat.get_message(
            tenant_id=auth.tenant_id,
            message_id=user_message.id,
            user_id=auth.user_id,
        )
        if refreshed_user is None:
            raise ApiError(
                code="MESSAGE_NOT_FOUND",
                message="Edited user message could not be reloaded.",
                status_code=404,
            )
        async for chunk in self._stream_existing_turn_response(
            auth=auth,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
            user_message=refreshed_user,
            assistant_message=assistant_message,
            query_text=updated_content,
            top_k=top_k,
            search_mode=search_mode,
            document_id=document_id,
            operation="edit_regenerate",
            thinking_enabled=thinking_enabled,
        ):
            yield chunk

    async def _stream_existing_turn_response(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        conversation_kind: str,
        user_message: Any,
        assistant_message: Any,
        query_text: str,
        top_k: int,
        search_mode: str,
        document_id: uuid.UUID | None,
        operation: str,
        thinking_enabled: bool,
    ) -> AsyncIterator[str]:
        self._enforce_quota(auth)
        self._validate_top_k(top_k)
        normalized_query = self.normalize_query(query_text)

        start_event = StreamEvent(
            event="start",
            data={
                "message_id": str(assistant_message.id),
                "conversation_id": str(conversation_id),
                "started_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
                "operation": operation,
            },
        )
        yield AnswerService.encode_sse_event(start_event)

        previous_messages = self._build_previous_messages_until(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
            through_message_id=user_message.id,
        )
        query_type = QueryClassifier.classify(query_text)
        provider_candidates = self.provider_selection.resolve_chat(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        ).candidates
        response_directive = self._build_regeneration_directive(
            operation=operation,
            assistant_message=assistant_message,
        )
        temperature_override = (
            max(float(self.settings.llm_temperature), 0.2)
            if operation in {"regenerate", "edit_regenerate"}
            else None
        )
        status_history: list[dict[str, Any]] = []
        context_status = self._status_event(
            code="context",
            label="Loading Conversation Context",
            state="completed",
            detail=(
                f"Loaded {len(previous_messages)} prior messages"
                if previous_messages
                else "No prior messages in this conversation"
            ),
        )
        status_history = self._append_status_history_entry(status_history, context_status.data)
        yield AnswerService.encode_sse_event(context_status)
        retrieval_running_status = self._status_event(
            code="retrieval",
            label="Retrieving Evidence",
            state="running",
            detail=f"{search_mode} search in progress (top_k {top_k})",
        )
        status_history = self._append_status_history_entry(
            status_history, retrieval_running_status.data
        )
        yield AnswerService.encode_sse_event(retrieval_running_status)
        retrieval_phase_start = time.perf_counter()
        retrieval_result = self._retrieve_with_trace(
            auth=auth,
            normalized_query=normalized_query,
            top_k=top_k,
            document_ids=[document_id] if document_id is not None else None,
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            search_mode=search_mode,
        )
        retrieved_chunks = retrieval_result["retrieved_chunks"]
        trace = cast(TraceCollector, retrieval_result["trace"])
        retrieval_duration_ms = (time.perf_counter() - retrieval_phase_start) * 1000
        retrieval_completed_status = self._status_event(
            code="retrieval",
            label="Retrieving Evidence",
            state="completed",
            detail=(
                f"Retrieved {len(retrieved_chunks)} chunks from "
                f"{self._distinct_document_count(retrieved_chunks)} documents"
            ),
            duration_ms=retrieval_duration_ms,
        )
        status_history = self._append_status_history_entry(
            status_history, retrieval_completed_status.data
        )
        yield AnswerService.encode_sse_event(retrieval_completed_status)
        confidence = self.answer._calculate_confidence(retrieved_chunks)
        citations = self._build_citation_dicts(retrieved_chunks)
        trace_id = self._resolve_trace_id()
        reasoning_trace_data = trace.to_dict()
        grounding_status = self._status_event(
            code="grounding",
            label="Grounding Answer",
            state="completed",
            detail=(
                f"Prepared {len(citations)} citations from {len(retrieved_chunks)} retrieved chunks"
            ),
        )
        status_history = self._append_status_history_entry(status_history, grounding_status.data)
        yield AnswerService.encode_sse_event(grounding_status)
        trace_status = self._status_event(
            code="trace",
            label="Analytic Reasoning Trace",
            state="completed",
            detail=(
                f"Searched {reasoning_trace_data['chunks_searched']} chunks, "
                f"evaluated {reasoning_trace_data['chunks_evaluated']}, "
                f"selected {reasoning_trace_data['chunks_selected']}"
            ),
        )
        status_history = self._append_status_history_entry(status_history, trace_status.data)
        yield AnswerService.encode_sse_event(trace_status)

        yield AnswerService.encode_sse_event(
            StreamEvent(
                event="meta",
                data={
                    "conversation_id": str(conversation_id),
                    "message_id": str(assistant_message.id),
                    "trace_id": trace_id,
                    "confidence": round(confidence, 6),
                    "cached": False,
                    "query_type": (
                        query_type.value if hasattr(query_type, "value") else str(query_type)
                    ),
                    "source_count": len(citations),
                    "reasoning_trace": reasoning_trace_data,
                },
            )
        )
        if reasoning_trace_data is not None:
            yield AnswerService.encode_sse_event(
                StreamEvent(
                    event="trace",
                    data={"trace": {**reasoning_trace_data, "trace_id": trace_id}},
                )
            )

        full_answer_parts: list[str] = []
        latest_replace_content: str | None = None
        thinking_parts: list[str] = []
        files: list[dict[str, Any]] = []
        output_items: list[dict[str, Any]] = []
        synthesis_running_status = self._status_event(
            code="synthesis",
            label="Synthesizing Answer",
            state="running",
            detail="Generating a regenerated answer",
        )
        status_history = self._append_status_history_entry(
            status_history, synthesis_running_status.data
        )
        yield AnswerService.encode_sse_event(synthesis_running_status)
        synthesis_phase_start = time.perf_counter()
        async for event_str in self._stream_answer_events(
            auth=auth,
            query_text=query_text,
            query_type=query_type,
            retrieved_chunks=retrieved_chunks,
            previous_messages=previous_messages,
            citations=citations,
            provider_candidates=provider_candidates,
            response_directive=response_directive,
            temperature_override=temperature_override,
            thinking_enabled=thinking_enabled,
        ):
            if event_str.startswith("event: delta"):
                try:
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    text = str(payload.get("text", ""))
                    if text:
                        full_answer_parts.append(text)
                except Exception:
                    logger.debug("Failed to parse streamed delta payload.", exc_info=True)
            elif event_str.startswith("event: replace"):
                try:
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    replace_content = str(payload.get("content", "")).strip()
                    if replace_content:
                        latest_replace_content = replace_content
                except Exception:
                    logger.debug("Failed to parse streamed replace payload.", exc_info=True)
            elif event_str.startswith("event: thinking"):
                try:
                    data_line = next(
                        line for line in event_str.splitlines() if line.startswith("data:")
                    )
                    payload = json.loads(data_line[5:].strip())
                    text = str(payload.get("text", ""))
                    if text:
                        thinking_parts.append(text)
                except Exception:
                    logger.debug("Failed to parse streamed thinking payload.", exc_info=True)
            elif event_str.startswith("event: status"):
                payload = self._extract_stream_payload(event_str)
                if payload is not None:
                    status_history = self._append_status_history_entry(status_history, payload)
            elif event_str.startswith("event: files"):
                payload = self._extract_stream_payload(event_str)
                items = payload.get("items") if payload is not None else None
                if isinstance(items, list):
                    files = [item for item in items if isinstance(item, dict)]
            elif event_str.startswith("event: output"):
                payload = self._extract_stream_payload(event_str)
                items = payload.get("items") if payload is not None else None
                if isinstance(items, list):
                    output_items = [item for item in items if isinstance(item, dict)]
            yield event_str

        final_text = latest_replace_content or "".join(full_answer_parts).strip()
        status_history = self._append_status_history_entry(
            status_history,
            self._status_event(
                code="synthesis",
                label="Synthesizing Answer",
                state="completed",
                detail=f"Generated {len(final_text)} characters of answer content",
                duration_ms=(time.perf_counter() - synthesis_phase_start) * 1000,
            ).data,
        )
        followup_items = self._generate_followups(
            query_text=query_text,
            answer_text=final_text,
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            provider_candidates=provider_candidates,
        )
        for event in self._build_followup_events(followup_items):
            if event.event == "status":
                status_history = self._append_status_history_entry(status_history, event.data)
            yield AnswerService.encode_sse_event(event)

        if final_text:
            try:
                self.chat.create_message_version(
                    tenant_id=auth.tenant_id,
                    message_id=assistant_message.id,
                    content=final_text,
                    metadata_json={
                        "trace_id": trace_id,
                        "confidence": round(confidence, 6),
                        "citations": citations,
                        "search_mode": search_mode,
                        "reasoning_trace": reasoning_trace_data,
                        "thinking": (
                            {
                                "content": "".join(thinking_parts).strip(),
                                "enabled": thinking_enabled,
                            }
                            if thinking_parts
                            else None
                        ),
                        "status_history": status_history,
                        "files": files,
                        "output": output_items,
                        "follow_up_suggestions": followup_items,
                    },
                    source_type="regenerate",
                    activate=True,
                )
                self._maybe_commit()
            except Exception:
                logger.exception("Failed to persist regenerated assistant response.")

    def _message_display_content(self, message: Any) -> str:
        active_version = getattr(message, "active_version", None)
        if active_version is not None and isinstance(active_version.content, str):
            return active_version.content
        return str(getattr(message, "content", ""))

    def _message_active_metadata(self, message: Any) -> dict[str, Any]:
        active_version = getattr(message, "active_version", None)
        if active_version is not None and isinstance(active_version.metadata_json, dict):
            return dict(active_version.metadata_json)
        return dict(getattr(message, "metadata_json", {}) or {})

    def _build_previous_messages_until(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        conversation_kind: str = "query",
        through_message_id: uuid.UUID,
    ) -> list[dict[str, str]]:
        history = self.chat.get_messages(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            kind=conversation_kind,
            limit=100,
        )
        previous_messages: list[dict[str, str]] = []
        for message in history:
            previous_messages.append(
                {
                    "role": message.role,
                    "content": self._message_content_to_text(
                        self._message_display_content(message)
                    ),
                }
            )
            if message.id == through_message_id:
                break
        return previous_messages[-10:]

    async def _stream_answer_events(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        query_type: Any,
        retrieved_chunks: list[RetrievedChunk],
        previous_messages: list[dict[str, str]],
        citations: list[dict[str, Any]],
        provider_candidates: list[ProviderSelectionCandidate],
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        for citation in citations:
            yield AnswerService.encode_sse_event(
                StreamEvent(event="citation", data={"item": citation})
            )

        async for event in self.answer.stream_synthesize_events_async(
            retrieved_chunks=retrieved_chunks,
            query_text=query_text,
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            query_type=query_type,
            provider_candidates=provider_candidates,
            response_directive=response_directive,
            temperature_override=temperature_override,
            thinking_enabled=thinking_enabled,
        ):
            yield AnswerService.encode_sse_event(event)

    def _build_regeneration_directive(
        self,
        *,
        operation: str,
        assistant_message: Any,
    ) -> str | None:
        if operation not in {"regenerate", "edit_regenerate"}:
            return None
        previous_answer = self._message_content_to_text(
            self._message_display_content(assistant_message)
        ).strip()
        directive = (
            "This is a regenerated answer for the same conversation turn. "
            "Stay grounded in the retrieved evidence, but produce a meaningfully different response shape, wording, and emphasis. "
            "Do not repeat the previous answer verbatim."
        )
        if previous_answer:
            snippet = previous_answer[:1500]
            directive += f"\nAvoid repeating this earlier answer verbatim:\n{snippet}"
        return directive
