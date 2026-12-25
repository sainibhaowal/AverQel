"""QueryStreamingMixin regeneration and existing-turn replay methods."""

from __future__ import annotations

from app.query.services.orchestration.service._base import QueryServiceMixinBase
from app.query.services.orchestration.service.constants import (
    UTC,
    AnswerService,
    Any,
    ApiError,
    AsyncIterator,
    AuthContext,
    QueryClassifier,
    StreamEvent,
    TraceCollector,
    cast,
    datetime,
    json,
    logger,
    time,
    uuid,
)


class QueryStreamRegenerationMixin(QueryServiceMixinBase):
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
