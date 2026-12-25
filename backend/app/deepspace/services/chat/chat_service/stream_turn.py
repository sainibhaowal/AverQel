"""DeepSpaceChatService stream_turn mixin (1 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service._base import ChatServiceMixinBase
from app.deepspace.services.chat.chat_service.constants import (
    _PRIVATE_PROVIDER_CONTINUATION_LAST_TURN_KEY,
    _PRIVATE_PROVIDER_CONTINUATIONS_KEY,
    DEEPSPACE_AGENT_POLICY,
    DEEPSPACE_BUDGET_ALLOCATIONS_TOTAL,
    DEEPSPACE_CACHE_USAGE_TOTAL,
    DEEPSPACE_CANARY_MISMATCHES_TOTAL,
    DEEPSPACE_COMPACT_POLICY,
    DEEPSPACE_CONTEXT_COMPACTIONS_TOTAL,
    DEEPSPACE_CONTEXT_OVERFLOW_PREVENTED_TOTAL,
    DEEPSPACE_EXECUTION_BATCHES_TOTAL,
    DEEPSPACE_MCP_RESULT_REFERENCES_TOTAL,
    DEEPSPACE_RESULT_REFERENCE_EVENTS_TOTAL,
    DISCOVER_TOOLS_TOOL,
    MAX_CONNECTED_TOOL_RECOVERY_RETRIES,
    MAX_EMPTY_PROVIDER_RETRIES,
    MAX_RAW_HISTORY_MESSAGES,
    MAX_TOOL_ARGUMENT_CORRECTIONS,
    MCP_BROKER_TOOL,
    MCP_BROKER_TOOL_NAMES,
    MCP_CALL_TOOL,
    MCP_CATALOG_CHANGED_REASON,
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
    NATIVE_TOOL_REGISTRY,
    REASONING_REDACTION_VERSION,
    Any,
    AsyncIterator,
    AuthContext,
    ChatGenerateRequest,
    DeepSpaceContextEpoch,
    DeepSpaceEmptyResponseError,
    DeepSpaceWorkspaceFile,
    MCPToolPolicyDecision,
    MemoryService,
    NativeToolValidationError,
    ProviderContinuationPersistenceError,
    ProviderRequestError,
    RateLimitService,
    RuntimePhase,
    _safe_label,
    asyncio,
    browser_available,
    cancellation_key,
    cast,
    codex_supported_reasoning_efforts,
    hashlib,
    increment_runtime_metric,
    is_deepseek_v4_model,
    json,
    logger,
    merge_reasoning_capabilities,
    normalize_chat_usage,
    normalize_reasoning_effort_value,
    normalize_visual_markdown,
    re,
    reasoning_capabilities,
    redact_reasoning_text,
    replace,
    safe_extraction_status,
    select,
    supports_required_tool_choice,
    time,
    transition_checkpoint,
    unique_tool_definitions,
    uses_deepseek_reasoning_protocol,
    uuid,
)
from app.deepspace.services.chat.chat_service.helpers import (
    _mark_provider_output_event,
    _normalize_reasoning_effort,
    _TimedProviderItem,
    sse,
)


class ChatStreamTurnMixin(ChatServiceMixinBase):
    async def stream_turn(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID | None,
        prompt: str,
        existing_assistant_message_id: uuid.UUID | None = None,
        client_request_id: str | None = None,
        thinking_enabled: bool = False,
        reasoning_effort: str | None = None,
        request: Any | None = None,
        resume_approval_id: str | None = None,
        resume_user_question_id: str | None = None,
        resume_from_request_id: str | None = None,
        attachment_file_ids: list[str] | None = None,
    ) -> AsyncIterator[str]:
        request_started_monotonic = time.monotonic()
        prompt = " ".join(prompt.strip().split())
        client_request_id = str(client_request_id or "").strip() or None
        provider_cancel_key = (
            cancellation_key(auth.tenant_id, auth.user_id, client_request_id)
            if client_request_id
            else None
        )
        resume_approval_id = str(resume_approval_id or "").strip() or None
        resume_user_question_id = str(resume_user_question_id or "").strip() or None
        resume_from_request_id = str(resume_from_request_id or "").strip() or None
        attachment_file_ids = list(
            dict.fromkeys(str(item) for item in (attachment_file_ids or []))
        )[:10]
        if resume_approval_id and resume_user_question_id:
            yield sse(
                "error",
                {
                    "code": "INVALID_RESUME_REQUEST",
                    "message": "Only one pending DeepSpace request can be resumed at a time.",
                },
            )
            return
        resumed_pending: dict[str, Any] | None = None
        resumed_user_question: dict[str, Any] | None = None
        resumed_failed_run: Any | None = None
        retry_from_saved_prompt = False
        resume_denied = False
        run_id: uuid.UUID | None = None
        attachments: list[dict[str, Any]] = []
        attachment_rows: list[DeepSpaceWorkspaceFile] = []

        if attachment_file_ids:
            if conversation_id is None:
                yield sse(
                    "error",
                    {
                        "code": "ATTACHMENT_CONVERSATION_REQUIRED",
                        "message": "Choose a DeepSpace chat before attaching files.",
                    },
                )
                return
            try:
                requested_ids = [uuid.UUID(item) for item in attachment_file_ids]
            except ValueError:
                yield sse(
                    "error",
                    {
                        "code": "INVALID_ATTACHMENT",
                        "message": "An attachment reference is invalid.",
                    },
                )
                return
            rows = (
                self.db.execute(
                    select(DeepSpaceWorkspaceFile).where(
                        DeepSpaceWorkspaceFile.id.in_(requested_ids),
                        DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                        DeepSpaceWorkspaceFile.user_id == auth.user_id,
                        DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                    )
                )
                .scalars()
                .all()
            )
            by_id = {str(row.id): row for row in rows}
            if len(by_id) != len(requested_ids):
                yield sse(
                    "error",
                    {
                        "code": "ATTACHMENT_NOT_FOUND",
                        "message": "One or more selected Library files are unavailable.",
                    },
                )
                return
            attachment_rows = [by_id[str(file_id)] for file_id in requested_ids]
            attachments = [
                {
                    "attachment_number": index,
                    "id": str(row.id),
                    "name": row.name,
                    "content_type": row.content_type,
                    "size_bytes": row.size_bytes,
                    "source": row.source,
                    **(
                        {
                            "extraction_status": safe_extraction_status(
                                row.metadata_json["extraction_status"]
                            )
                        }
                        if isinstance(row.metadata_json, dict)
                        and isinstance(row.metadata_json.get("extraction_status"), dict)
                        else {}
                    ),
                }
                for index, row in enumerate(attachment_rows, start=1)
            ]
            if not prompt:
                prompt = "Please review the attached Library file(s)."

        if resume_approval_id:
            if conversation_id is None:
                yield sse(
                    "error",
                    {
                        "code": "APPROVAL_CONVERSATION_REQUIRED",
                        "message": "A conversation is required to resume an approval.",
                    },
                )
                return
            run = self.runtime.get_run_for_approval(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                approval_id=resume_approval_id,
            )
            if run is None:
                yield sse(
                    "error",
                    {
                        "code": "APPROVAL_NOT_FOUND",
                        "message": "The approval request is no longer available.",
                    },
                )
                return
            checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
            pending = checkpoint.get("pending_approval")
            if not isinstance(pending, dict) or str(pending.get("decision") or "") not in {
                "approved",
                "denied",
            }:
                yield sse(
                    "error",
                    {
                        "code": "APPROVAL_NOT_RESOLVED",
                        "message": "The approval decision has not been recorded.",
                    },
                )
                return
            assistant_message_id = run.assistant_message_id
            if assistant_message_id is None:
                yield sse(
                    "error",
                    {
                        "code": "APPROVAL_RUN_INVALID",
                        "message": "The approval run is missing its assistant message.",
                    },
                )
                return
            assistant_message = self.chat.get_message_by_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=assistant_message_id,
                user_id=auth.user_id,
            )
            if assistant_message is None:
                yield sse(
                    "error",
                    {
                        "code": "APPROVAL_MESSAGE_NOT_FOUND",
                        "message": "The approval message no longer exists.",
                    },
                )
                return
            original_user_message = self._original_user_message_for_assistant(
                auth=auth,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message.id,
            )
            if original_user_message is None:
                yield sse(
                    "error",
                    {
                        "code": "RESUME_ORIGINAL_PROMPT_NOT_FOUND",
                        "message": "The original task for this approval could not be found, so DeepSpace did not resume it.",
                        "error_category": "runtime",
                    },
                )
                return
            prompt = (
                original_user_message.active_version.content
                if original_user_message.active_version
                else original_user_message.content
            )
            previous = self._messages(
                auth=auth,
                conversation_id=conversation_id,
                exclude_message_id=assistant_message.id,
                through_user_message_id=original_user_message.id,
            )
            run_id = run.id
            resumed_pending = dict(pending)
            resume_denied = str(pending.get("decision")) == "denied"
        elif resume_user_question_id:
            if conversation_id is None:
                yield sse(
                    "error",
                    {
                        "code": "QUESTION_CONVERSATION_REQUIRED",
                        "message": "A conversation is required to answer this question.",
                    },
                )
                return
            if not prompt:
                yield sse(
                    "error",
                    {"code": "EMPTY_MESSAGE", "message": "An answer is required."},
                )
                return
            # The HTTP endpoint claims and persists a clarification answer
            # before scheduling this worker.  Accept only that claimed run;
            # the legacy lookup remains as a compatibility fallback for
            # in-process callers that do not pass through the endpoint.
            get_claimed_question = getattr(self.runtime, "get_claimed_user_question", None)
            run = (
                get_claimed_question(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    question_id=resume_user_question_id,
                )
                if callable(get_claimed_question)
                else None
            )
            claimed_by_endpoint = run is not None
            if run is None:
                run = self.runtime.get_run_for_user_question(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    question_id=resume_user_question_id,
                )
            if run is None:
                yield sse(
                    "error",
                    {
                        "code": "QUESTION_NOT_FOUND",
                        "message": "This DeepSpace question is no longer awaiting an answer.",
                    },
                )
                return
            checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
            pending = checkpoint.get("pending_user_question")
            if not isinstance(pending, dict):
                yield sse(
                    "error",
                    {
                        "code": "QUESTION_NOT_FOUND",
                        "message": "This DeepSpace question is no longer awaiting an answer.",
                    },
                )
                return
            assistant_message_id = run.assistant_message_id
            if assistant_message_id is None:
                yield sse(
                    "error",
                    {
                        "code": "QUESTION_RUN_INVALID",
                        "message": "The question run is missing its assistant message.",
                    },
                )
                return
            assistant_message = self.chat.get_message_by_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=assistant_message_id,
                user_id=auth.user_id,
            )
            if assistant_message is None:
                yield sse(
                    "error",
                    {
                        "code": "QUESTION_MESSAGE_NOT_FOUND",
                        "message": "The question message no longer exists.",
                    },
                )
                return
            original_user_message = self._original_user_message_for_assistant(
                auth=auth,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message.id,
            )
            if original_user_message is None:
                yield sse(
                    "error",
                    {
                        "code": "RESUME_ORIGINAL_PROMPT_NOT_FOUND",
                        "message": "The original task for this clarification could not be found, so DeepSpace did not resume it.",
                        "error_category": "runtime",
                    },
                )
                return
            previous = self._messages(
                auth=auth,
                conversation_id=conversation_id,
                exclude_message_id=assistant_message.id,
                through_user_message_id=original_user_message.id,
            )
            run_id = run.id
            resumed_user_question = dict(pending)
            resumed_user_question["answer"] = prompt
            if not claimed_by_endpoint:
                self.chat.add_message(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    role="user",
                    content=prompt,
                    metadata_json={
                        "answer_to_question_id": resume_user_question_id,
                        **({"client_request_id": client_request_id} if client_request_id else {}),
                    },
                )
                self.db.commit()
            self.runtime.update_checkpoint(
                run_id=run_id,
                status="running",
                checkpoint={
                    **checkpoint,
                    "status": "running",
                    "phase": "question_resumed",
                    "pending_user_question": resumed_user_question,
                },
            )
        elif resume_from_request_id:
            if conversation_id is None:
                yield sse(
                    "error",
                    {
                        "code": "RETRY_CONVERSATION_REQUIRED",
                        "message": "A conversation is required to retry a failed queue item.",
                    },
                )
                return
            run = self.runtime.get_failed_run_for_request_id(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                request_id=resume_from_request_id,
            )
            assistant_message = (
                self.chat.get_message_by_conversation(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    message_id=run.assistant_message_id,
                    user_id=auth.user_id,
                )
                if run is not None and run.assistant_message_id is not None
                else None
            )
            if assistant_message is None:
                # Runtime checkpoints have a shorter retention horizon than
                # chat history. If the original turn still exists, retry the
                # saved prompt in its existing assistant slot rather than
                # leaving a permanently un-retryable queue item.
                original_turn = self.chat.find_turn_by_request_id(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                    request_id=resume_from_request_id,
                )
                if original_turn is None:
                    yield sse(
                        "error",
                        {
                            "code": "RETRY_PROMPT_NOT_FOUND",
                            "message": "The original prompt is no longer available to retry.",
                        },
                    )
                    return
                original_user_message, assistant_message = original_turn
                prompt = (
                    original_user_message.active_version.content
                    if original_user_message.active_version
                    else original_user_message.content
                )
                previous = self._messages(
                    auth=auth,
                    conversation_id=conversation_id,
                    exclude_message_id=assistant_message.id,
                    through_user_message_id=original_user_message.id,
                )
                assistant_message.content = ""
                assistant_message.metadata_json = {
                    "status": "streaming",
                    "surface": "deepspace",
                    "client_request_id": client_request_id,
                    "retry_of_request_id": resume_from_request_id,
                    "retry_mode": "from_start",
                }
                self.db.commit()
                self._invalidate_context_cache(auth=auth, conversation_id=conversation_id)
                retry_from_saved_prompt = True
                resume_from_request_id = None
            else:
                assert run is not None
                original_turn = self.chat.find_turn_by_request_id(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                    request_id=resume_from_request_id,
                )
                if original_turn is None:
                    yield sse(
                        "error",
                        {
                            "code": "RETRY_PROMPT_NOT_FOUND",
                            "message": "The original prompt is no longer available to resume.",
                        },
                    )
                    return
                original_user_message, original_assistant_message = original_turn
                if original_assistant_message.id != assistant_message.id:
                    yield sse(
                        "error",
                        {
                            "code": "RETRY_PROMPT_NOT_FOUND",
                            "message": "The saved prompt does not match this failed run.",
                        },
                    )
                    return
                prompt = (
                    original_user_message.active_version.content
                    if original_user_message.active_version
                    else original_user_message.content
                )
                previous = self._messages(
                    auth=auth,
                    conversation_id=conversation_id,
                    exclude_message_id=assistant_message.id,
                    through_user_message_id=original_user_message.id,
                )
                resumed_failed_run = run
                run_id = run.id
                checkpoint = dict(run.checkpoint) if isinstance(run.checkpoint, dict) else {}
                assistant_message.content = ""
                retry_metadata: dict[str, Any] = {
                    "status": "streaming",
                    "surface": "deepspace",
                    "client_request_id": client_request_id,
                    "retry_of_request_id": resume_from_request_id,
                }
                old_continuations = (assistant_message.metadata_json or {}).get(
                    _PRIVATE_PROVIDER_CONTINUATIONS_KEY
                )
                if isinstance(old_continuations, dict):
                    retry_metadata[_PRIVATE_PROVIDER_CONTINUATIONS_KEY] = old_continuations
                old_last_continuation_turn = (assistant_message.metadata_json or {}).get(
                    _PRIVATE_PROVIDER_CONTINUATION_LAST_TURN_KEY
                )
                if isinstance(old_last_continuation_turn, int):
                    retry_metadata[_PRIVATE_PROVIDER_CONTINUATION_LAST_TURN_KEY] = (
                        old_last_continuation_turn
                    )
                assistant_message.metadata_json = retry_metadata
                self.db.commit()
                self.runtime.update_checkpoint(
                    run_id=run_id,
                    status="running",
                    checkpoint={
                        **checkpoint,
                        "status": "running",
                        "phase": "model",
                        "resume_from_request_id": resume_from_request_id,
                    },
                    last_error="",
                )
        elif existing_assistant_message_id is not None:
            if conversation_id is None:
                yield sse(
                    "error",
                    {
                        "code": "REGENERATE_CONVERSATION_REQUIRED",
                        "message": "A conversation is required to regenerate this response.",
                    },
                )
                return
            assistant_message = self.chat.get_message_by_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=existing_assistant_message_id,
                user_id=auth.user_id,
            )
            if assistant_message is None or assistant_message.role != "assistant":
                yield sse(
                    "error",
                    {
                        "code": "REGENERATE_MESSAGE_NOT_FOUND",
                        "message": "The original DeepSpace response could not be found.",
                    },
                )
                return
            original_user_message = self._original_user_message_for_assistant(
                auth=auth,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message.id,
            )
            if original_user_message is None:
                yield sse(
                    "error",
                    {
                        "code": "REGENERATE_PROMPT_NOT_FOUND",
                        "message": "The saved prompt for this response could not be found.",
                    },
                )
                return
            # The durable queue passes the prompt snapshot from when the user
            # clicked Regenerate. Fall back to history only for legacy callers.
            if not prompt.strip():
                prompt = (
                    original_user_message.active_version.content
                    if original_user_message.active_version
                    else original_user_message.content
                )
                prompt = " ".join(prompt.strip().split())
            # Reuse the existing assistant row, preserve the previous answer
            # as a version, and anchor context at the original prompt. This
            # also prevents later messages from leaking into an older replay.
            previous = self._messages(
                auth=auth,
                conversation_id=conversation_id,
                exclude_message_id=assistant_message.id,
                through_user_message_id=original_user_message.id,
            )
            if previous and previous[-1].get("__deepspace_original_task"):
                previous[-1]["content"] = prompt
            regeneration_metadata = {
                "status": "streaming",
                "surface": "deepspace",
                "regenerating": True,
                **({"client_request_id": client_request_id} if client_request_id else {}),
            }
            versioned_message = self.chat.create_message_version(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=assistant_message.id,
                user_id=auth.user_id,
                content="",
                source_type="regenerate",
                activate=True,
                metadata_json=regeneration_metadata,
            )
            if versioned_message is None:
                yield sse(
                    "error",
                    {
                        "code": "REGENERATE_MESSAGE_NOT_FOUND",
                        "message": "The original DeepSpace response could not be found.",
                    },
                )
                return
            assistant_message = versioned_message
            assistant_message.metadata_json = regeneration_metadata
            self.db.commit()
        elif not prompt:
            yield sse(
                "error",
                {"code": "EMPTY_MESSAGE", "message": "Message cannot be empty."},
            )
            return

        if request is not None and not resume_approval_id:
            RateLimitService(self.settings).enforce_deepspace_user_limit(
                request=request, user_id=str(auth.user_id)
            )

        if (
            not resume_approval_id
            and not resume_user_question_id
            and not resume_from_request_id
            and not retry_from_saved_prompt
            and existing_assistant_message_id is None
        ):
            if client_request_id:
                lock_request_id = getattr(self.chat, "lock_request_id", None)
                if callable(lock_request_id):
                    lock_request_id(client_request_id)
                existing_turn = self.chat.find_turn_by_request_id(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                    request_id=client_request_id,
                )
                if existing_turn is not None:
                    conversation_id = existing_turn[0].conversation_id
                    async for frame in self._replay_existing_request(
                        conversation_id=conversation_id,
                        existing_turn=existing_turn,
                    ):
                        yield frame
                    return

            if conversation_id is None:
                conversation = self.chat.create_conversation(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    title=prompt[:80],
                )
                conversation_id = conversation.id
            elif (
                self.chat.get_conversation(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                )
                is None
            ):
                yield sse(
                    "error",
                    {
                        "code": "CONVERSATION_NOT_FOUND",
                        "message": "DeepSpace conversation not found.",
                    },
                )
                return

            if client_request_id:
                existing_turn = self.chat.find_turn_by_request_id(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                    request_id=client_request_id,
                )
                if existing_turn is not None:
                    async for frame in self._replay_existing_request(
                        conversation_id=conversation_id,
                        existing_turn=existing_turn,
                    ):
                        yield frame
                    return

            previous = self._messages(auth=auth, conversation_id=conversation_id)
            self.chat.add_message(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                role="user",
                content=prompt,
                metadata_json={
                    **({"client_request_id": client_request_id} if client_request_id else {}),
                    **({"attachments": attachments} if attachments else {}),
                }
                or None,
            )
            assistant_message = self.chat.add_message(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                role="assistant",
                content="",
                metadata_json={
                    "status": "streaming",
                    "surface": "deepspace",
                    **({"client_request_id": client_request_id} if client_request_id else {}),
                },
            )
            if assistant_message is None:
                raise RuntimeError("DeepSpace could not create the assistant message.")
            assistant_message = cast(Any, assistant_message)
            self.db.commit()
            self._invalidate_context_cache(auth=auth, conversation_id=conversation_id)

        # The branch above either creates or validates the conversation.  Keep
        # the local value narrowed for the rest of this long-lived stream.
        if conversation_id is None:
            raise RuntimeError("DeepSpace requires a conversation before streaming.")
        if assistant_message is None:
            raise RuntimeError("DeepSpace requires an assistant message before streaming.")

        started_at = self._now()
        first_token_monotonic: float | None = None
        first_provider_request_monotonic: float | None = None
        provider_first_output_monotonic: float | None = None
        yield sse(
            "start",
            {
                "conversation_id": str(conversation_id),
                "message_id": str(assistant_message.id),
                "started_at": started_at,
                **({"regenerating": True} if existing_assistant_message_id is not None else {}),
            },
        )
        if retry_from_saved_prompt:
            yield sse(
                "lifecycle",
                {
                    "phase": "retry_from_start",
                    "message": (
                        "The saved checkpoint is unavailable. Restarting the saved prompt from "
                        "the beginning; actions completed during the failed attempt may repeat."
                    ),
                },
            )
        yield sse(
            "lifecycle",
            {
                "phase": "resolving_provider",
                "message": "Selecting an authorized model.",
            },
        )
        if not resume_approval_id and not resume_user_question_id and not resume_from_request_id:
            try:
                run = self.runtime.create_run(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    assistant_message_id=assistant_message.id,
                    checkpoint={
                        "status": "starting",
                        "started_at": started_at,
                        **({"client_request_id": client_request_id} if client_request_id else {}),
                    },
                )
                run_id = run.id
            except AttributeError:
                # Lightweight unit-test repositories can omit the runtime tables;
                # the production database always has them after the migration.
                logger.debug("DeepSpace runtime persistence is unavailable in this test double.")

        try:
            selection = self.providers.resolve_chat(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
                # A context meter must use the selected model's current
                # provider metadata whenever it is available. Resolution
                # still falls back to the cached descriptor and then the
                # verified model registry if discovery is unavailable.
                allow_live_model_discovery=True,
            )
            # Provider resolution can refresh the model metadata cache.  This
            # method then enters a long-lived streaming response, so leave no
            # transaction open while tokens or tool calls are in flight.
            # Otherwise concurrent chats can wait on the cache row lock and
            # eventually starve unrelated DeepSpace requests of DB connections.
            self.db.commit()
        except Exception:  # noqa: BLE001
            self.db.rollback()
            message = "DeepSpace could not resolve an enabled chat provider. Check provider configuration and try again."
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="LLM_PROVIDER_UNAVAILABLE",
                message=message,
                candidate=None,
            )
            logger.exception("DeepSpace chat provider resolution failed")
            yield sse("error", {"code": "LLM_PROVIDER_UNAVAILABLE", "message": message})
            return
        # The user selected this model through the existing assignment UI.
        # A circuit prevents retry storms, but must never silently switch a
        # user onto another model/provider.
        candidate = selection.candidates[0] if selection.candidates else None
        if candidate is None:
            message = (
                "No DeepSpace chat model is configured. Select an enabled chat model and try again."
            )
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="LLM_UNAVAILABLE",
                message=message,
                candidate=None,
            )
            yield sse(
                "error",
                {"code": "LLM_UNAVAILABLE", "message": message},
            )
            return
        if self.provider_circuit.is_open(
            tenant_id=auth.tenant_id,
            provider_config_id=getattr(candidate, "provider_config_id", None),
            model_name=candidate.model_name,
        ):
            message = (
                "Your selected model is temporarily unavailable after repeated failures. "
                "DeepSpace did not switch models. Retry later or choose another model yourself."
            )
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="LLM_PROVIDER_CIRCUIT_OPEN",
                message=message,
                candidate=candidate,
            )
            yield sse(
                "lifecycle",
                {
                    "phase": "provider_unavailable",
                    "message": message,
                    "modelName": candidate.model_name,
                },
            )
            yield sse(
                "error",
                {
                    "code": "LLM_PROVIDER_CIRCUIT_OPEN",
                    "message": message,
                    "error_category": "provider",
                },
            )
            return

        yield sse(
            "lifecycle",
            {
                "phase": "provider_ready",
                "message": "Provider selected; preparing the request.",
                "providerType": candidate.provider_type,
                "modelName": candidate.model_name,
            },
        )

        visible_history = list(previous)
        previous, history_compacted, _ = self._fit_history_to_context(
            previous,
            context_window=candidate.context_window,
            max_output_tokens=self.settings.llm_max_tokens_per_request,
        )
        previous, rolling_history_compacted = self._compact_history_for_request(previous)
        if rolling_history_compacted:
            try:
                durable_summary = self.context_summaries.get(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                )
            except Exception:  # noqa: BLE001
                durable_summary = None
            if durable_summary is not None and durable_summary.summary_text.strip():
                previous = [
                    {
                        "role": "system",
                        "content": durable_summary.summary_text,
                    },
                    *previous[-MAX_RAW_HISTORY_MESSAGES:],
                ]
        history_compacted = history_compacted or rolling_history_compacted

        meta: dict[str, Any] = {
            "conversation_id": str(conversation_id),
            "message_id": str(assistant_message.id),
            "model_name": candidate.model_name,
            "provider_type": candidate.provider_type,
        }
        if candidate.context_window is not None:
            meta["context_window"] = candidate.context_window
            meta["context_limit"] = candidate.context_window
        if candidate.context_window_source:
            meta["context_limit_source"] = candidate.context_window_source
        yield sse("meta", meta)
        try:
            provider = self.registry.get_chat_provider_from_selection(candidate)
        except Exception:  # noqa: BLE001
            message = "DeepSpace could not initialize the selected chat provider. Please retry or choose another model."
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="LLM_PROVIDER_INIT_FAILED",
                message=message,
                candidate=candidate,
            )
            logger.exception("DeepSpace chat provider initialization failed")
            yield sse("error", {"code": "LLM_PROVIDER_INIT_FAILED", "message": message})
            return
        # Media providers do not share a progress API. Emit only lifecycle
        # states we know to be true; never invent a percentage for a provider
        # that only returns a completed binary result.
        if self._is_native_media_model(candidate.model_name):
            yield sse(
                "media_status",
                {"phase": "queued", "message": "Media request accepted."},
            )
            yield sse(
                "media_status",
                {
                    "phase": "generating",
                    "message": "Generating media with the selected model.",
                },
            )
        # Tool access is a connected-account capability, not a provider
        # allowlist or manually entered conversation scope.
        # Every registered chat adapter translates the common tool contract to
        # its native API (or its OpenAI-compatible interface). A future adapter
        # can explicitly opt out with supports_tool_calling = False.
        provider_supports_tools = bool(getattr(provider, "supports_tool_calling", True))
        native_media_model = self._is_native_media_model(candidate.model_name)
        attachment_vision_images: list[str] = []
        attachment_vision_statuses: dict[str, str] = {}
        attachment_ocr_text_by_id: dict[str, str] = {}
        attachment_ocr_state_by_id: dict[str, str] = {}
        image_attachments = [
            row
            for row in attachment_rows
            if str(row.content_type or "").casefold().startswith("image/")
        ]
        if image_attachments:
            model_supports_image_input = self._candidate_supports_image_input(
                candidate, auth.tenant_id
            )
            if model_supports_image_input:
                attachment_vision_images, attachment_vision_statuses = (
                    await self._load_attachment_vision_inputs(
                        image_attachments,
                        tenant_id=auth.tenant_id,
                    )
                )
            else:
                attachment_vision_statuses = {
                    str(row.id): "Use extracted text; this model does not support image input."
                    for row in image_attachments
                }
            fallback_ocr_files = [
                row
                for row in image_attachments
                if attachment_vision_statuses.get(str(row.id)) != "Image included as visual input."
            ]
            if fallback_ocr_files:
                (
                    attachment_ocr_text_by_id,
                    attachment_ocr_state_by_id,
                ) = await self._prepare_attachment_ocr_fallback(
                    fallback_ocr_files,
                    tenant_id=auth.tenant_id,
                )
        web_candidate = None
        web_provider = None
        resumed_question_context = (
            " ".join(
                str(item.get("question") or "").strip()
                for item in (resumed_user_question.get("questions") or [])
                if isinstance(item, dict) and str(item.get("question") or "").strip()
            )
            or str(resumed_user_question.get("question") or "").strip()
            if resumed_user_question
            else ""
        )
        resumed_options_context = (
            " ".join(
                str(opt).strip()
                for opt in (
                    resumed_user_question.get("options")
                    or [
                        option.get("label")
                        for item in (resumed_user_question.get("questions") or [])
                        if isinstance(item, dict)
                        for option in (item.get("options") or [])
                        if isinstance(option, dict)
                    ]
                )
                if str(opt).strip()
            )
            if resumed_user_question
            else ""
        )
        prior_user_message = ""
        if resumed_user_question and previous:
            for msg in reversed(previous):
                if msg.get("role") == "user" and msg.get("content"):
                    prior_user_message = str(msg["content"]).strip()
                    break
        effective_routing_prompt = (
            f"{prior_user_message} {resumed_question_context} {resumed_options_context} {prompt}".strip()
            if resumed_user_question
            else (prompt or "")
        )
        research_requested = (
            not native_media_model
            and bool(getattr(self.settings, "deepspace_research_enabled", True))
            and bool(
                re.search(
                    r"(?:https://\S+|\b(search|look\s*up|find\s+(?:online|on\s+the\s+web|(?:a\s+)?sources?)|latest|current|today|news|verify|fact[ -]?check|research)\b|\b(?:open|read)\s+(?:the\s+)?(?:page|webpage|website|url|link)\b)",
                    effective_routing_prompt,
                    re.I,
                )
            )
        )
        try:
            # Native DeepSpace web tools use the configured web provider
            # dynamically. This resolver only selects the provider; it must
            # not execute a second, hidden research pipeline.
            web_selection = self.providers.resolve_web_search(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
            )
            web_candidate = web_selection.candidates[0] if web_selection.candidates else None
            if web_candidate is not None:
                web_provider = self.registry.get_web_search_provider_from_selection(web_candidate)
        except Exception:  # noqa: BLE001
            logger.warning(
                "DeepSpace web search is unavailable; continuing without the tool",
                exc_info=True,
            )
            web_candidate = None
            web_provider = None

        # Native image models produce media directly and do not accept function
        # declarations. Other tool-capable models start with a compact native
        # discovery schema; exact native schemas load only when needed.
        native_tools_enabled = provider_supports_tools and not native_media_model
        native_tool_names = (
            set(NATIVE_TOOL_REGISTRY.names()) - {"discover_tools", "get_tool_result"}
            if native_tools_enabled
            else set()
        )
        if (
            not bool(getattr(self.settings, "deepspace_research_enabled", True))
            or web_candidate is None
            or web_provider is None
        ):
            native_tool_names.discard("web_search")
        if not browser_available(self.settings):
            native_tool_names.discard("browser_task")
        try:
            mcp_bindings = (
                self.mcp_bridge.tools_for_conversation(
                    auth=auth,
                    conversation_id=conversation_id,
                )
                if provider_supports_tools and not native_media_model
                else {}
            )
        except Exception:  # noqa: BLE001
            # MCP discovery must not take down ordinary DeepSpace chat.
            logger.warning(
                "DeepSpace MCP tool discovery failed; continuing without MCP tools",
                exc_info=True,
            )
            mcp_bindings = {}
        discovered_mcp_bindings = mcp_bindings
        # The bridge has already scoped bindings to this conversation and user.
        # Keep all authorized candidates in the private broker; do not make
        # connected tools disappear because a prompt regex missed their name.
        mcp_bindings = dict(discovered_mcp_bindings)
        # Approval resumes may carry a short UI prompt rather than the
        # original service name. Restore only the exact pending, previously
        # authorized binding from this same tenant/user discovery snapshot.
        if resumed_pending is not None:
            pending_name = str(resumed_pending.get("tool_name") or "")
            pending_binding = discovered_mcp_bindings.get(pending_name)
            if pending_binding is not None:
                mcp_bindings[pending_name] = pending_binding
        # The complete connection-scoped catalogue remains available only to
        # the backend broker. The model receives three small meta-tools and
        # loads one compact schema only after it has selected a tool.
        connected_service_tool_required = self._requires_connected_service_tool(
            effective_routing_prompt, mcp_bindings
        )
        # Keep connected-service tools out of unrelated turns. Merely having a
        # Gmail/Composio connection must not influence logo, coding, or visual
        # generation requests.
        mcp_tools = (
            self.mcp_broker.compact_definitions()
            if mcp_bindings and connected_service_tool_required
            else []
        )
        available_tools: list[dict[str, Any]] = (
            [DISCOVER_TOOLS_TOOL, *mcp_tools] if native_tools_enabled else list(mcp_tools)
        )
        initial_task_check = self.task_store.check_tasks(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
        # A task ledger is entered only when a previous real todo_write exists.
        # The model decides whether a new request merits planning or direct work.
        defer_task_for_greeting = self._is_non_work_greeting(prompt) and not attachments
        tool_profile = "dynamic" if native_tools_enabled else "direct"
        if resumed_user_question is not None:
            # The active ask_user call has a durable answer above.  Do not
            # expose that same pause tool in its immediate continuation: some
            # smaller/local models otherwise repeat the just-resolved question
            # instead of selecting the next real action (for example search).
            available_tools = [
                tool
                for tool in available_tools
                if str((tool.get("function") or {}).get("name") or "") != "ask_user"
            ]
        resume_saved_task = self._should_resume_task_plan(prompt, initial_task_check)
        allow_existing_task_state = resume_saved_task or self._allows_existing_task_state(prompt)
        managed_task_run = provider_supports_tools and not native_media_model and resume_saved_task
        task_lifecycle_stage, active_task_id = self._task_lifecycle_stage(initial_task_check)
        if managed_task_run:
            # Resumed work gets the same fresh state inspection as a newly
            # created plan; history is context, not proof of current state.
            task_lifecycle_stage = "read_plan"
        task_has_work_evidence = False
        task_lifecycle_prompt_retries = 0
        connected_tool_recovery_retries = 0
        connected_service_action_completed = False

        conversation_messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    DEEPSPACE_COMPACT_POLICY if tool_profile == "direct" else DEEPSPACE_AGENT_POLICY
                ),
            },
            *previous,
        ]
        from app.workspace.services.service import format_active_persona_instruction

        active_persona_prompt = format_active_persona_instruction(
            self.db, auth.tenant_id, auth.user_id, mode="deepspace"
        )
        if active_persona_prompt:
            self._set_dynamic_system_instruction(
                conversation_messages,
                key="workspace_active_persona",
                content=active_persona_prompt.strip(),
            )
        from app.skills.services.prompt_injection import format_enabled_skills_prompt

        enabled_skills_prompt = format_enabled_skills_prompt(
            self.db,
            auth.tenant_id,
            auth.user_id,
            user_query=prompt,
        )
        if enabled_skills_prompt:
            self._set_dynamic_system_instruction(
                conversation_messages,
                key="workspace_enabled_skills",
                content=enabled_skills_prompt,
            )
        if attachments:
            self._set_dynamic_system_instruction(
                conversation_messages,
                key="current_turn_attachments",
                content=self._attachment_system_instruction(
                    attachments,
                    attachment_vision_statuses,
                ),
            )
            unavailable_ocr_context, _ = self._attachment_ocr_fallback_instruction(
                attachment_rows,
                attachment_vision_statuses,
                extracted_text_by_id=attachment_ocr_text_by_id,
                extraction_state_by_id=attachment_ocr_state_by_id,
            )
            if unavailable_ocr_context:
                self._set_dynamic_system_instruction(
                    conversation_messages,
                    key="current_turn_image_ocr",
                    content=unavailable_ocr_context,
                )
        if history_compacted:
            conversation_messages.insert(
                1,
                {
                    "role": "system",
                    "__deepspace_dynamic_key": "history_compaction",
                    "content": (
                        "Older conversation turns were omitted from this provider request to stay within "
                        "the selected model's verified context window. The full transcript remains persisted; "
                        "use the available memory tools when older durable context is needed."
                    ),
                },
            )
        conversation_messages.insert(
            1,
            {
                "role": "system",
                "content": self._current_turn_memory_boundary(),
            },
        )
        if resumed_failed_run is not None:
            # Rebuild only successful tool results from the durable runtime
            # steps. This lets the provider continue after the last safe
            # checkpoint without repeating already-completed side effects.
            replay_groups: dict[str, dict[str, Any]] = {}
            for replay_step in self.runtime.replayable_tool_results(run_id=resumed_failed_run.id):
                replay_turn = replay_step.get("turn_index")
                replay_key = (
                    f"turn:{replay_turn}"
                    if isinstance(replay_turn, int)
                    else f"legacy:{replay_step['tool_call_id']}"
                )
                group = replay_groups.setdefault(
                    replay_key,
                    {"turn_index": replay_turn, "calls": [], "results": []},
                )
                group["calls"].append(
                    {
                        "id": str(replay_step["tool_call_id"]),
                        "type": "function",
                        "function": {
                            "name": str(replay_step["tool_name"]),
                            "arguments": json.dumps(
                                replay_step["arguments"],
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ),
                        },
                    }
                )
                group["results"].append(replay_step)
            for group in replay_groups.values():
                replay_assistant_tool_call: dict[str, Any] = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": group["calls"],
                }
                if isinstance(group["turn_index"], int):
                    replay_assistant_tool_call["__deepspace_provider_continuation_turn_index"] = (
                        group["turn_index"]
                    )
                conversation_messages.append(replay_assistant_tool_call)
                for replay_step in group["results"]:
                    conversation_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": str(replay_step["tool_call_id"]),
                            "content": str(replay_step["output"]),
                        }
                    )
            failed_checkpoint = (
                resumed_failed_run.checkpoint
                if isinstance(resumed_failed_run.checkpoint, dict)
                else {}
            )
            failed_tool_name = str(failed_checkpoint.get("tool_name") or "the last tool")
            validation_message = str(failed_checkpoint.get("validation_message") or "").strip()
            validation_context = (
                f" The prior attempt failed validation: {validation_message[:1_500]}"
                if validation_message
                else ""
            )
            conversation_messages.append(
                {
                    "role": "system",
                    "__deepspace_dynamic_key": "failed_checkpoint_resume",
                    "content": (
                        "The previous DeepSpace attempt failed after a durable checkpoint. "
                        "Continue the same user task from the saved successful tool results. "
                        f"The last failed operation was {failed_tool_name!r}; retry it or choose "
                        "the safest next action as appropriate. Do not repeat successful side effects."
                        f"{validation_context} Correct that argument shape before calling the tool again."
                    ),
                }
            )
        if mcp_bindings:
            attached_services = ", ".join(
                sorted({binding.server.name for binding in mcp_bindings.values()})
            )
            # Keep the core policy byte-for-byte stable. Providers that offer
            # prompt-prefix caching can then reuse it; service attachment is
            # dynamic request context and must not invalidate that prefix.
            conversation_messages.insert(
                1,
                {
                    "role": "system",
                    "__deepspace_dynamic_key": "mcp_attachment",
                    "content": (
                        f"Attached MCP service connection(s): {attached_services}. When the user explicitly "
                        "requests one of these services, call its provided MCP tool; do not claim that the "
                        "connection is unavailable."
                    ),
                },
            )
        if defer_task_for_greeting:
            self._set_dynamic_system_instruction(
                conversation_messages,
                key="greeting_guard",
                content=(
                    "The user sent a simple social greeting. Reply naturally without tools. "
                    "Do not resume, complete, alter, or discuss any saved task unless the user asks."
                ),
            )
        if resumed_user_question is not None:
            pending_call_id = str(resumed_user_question.get("call_id") or "")
            pending_question = str(
                resumed_user_question.get("question") or "Please provide the requested information."
            )
            pending_options = resumed_user_question.get("options")
            pending_questions = resumed_user_question.get("questions")
            pending_tool_input = resumed_user_question.get("tool_input")
            if not isinstance(pending_tool_input, dict):
                pending_tool_input = {
                    "question": pending_question,
                    "options": (pending_options if isinstance(pending_options, list) else []),
                }
                if isinstance(pending_questions, list) and pending_questions:
                    pending_tool_input["questions"] = pending_questions
            if pending_call_id:
                pending_assistant_tool_call: dict[str, Any] = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": pending_call_id,
                            "type": "function",
                            "function": {
                                "name": "ask_user",
                                "arguments": json.dumps(
                                    pending_tool_input,
                                    ensure_ascii=False,
                                    separators=(",", ":"),
                                ),
                            },
                        }
                    ],
                }
                question_turn_index = resumed_user_question.get("turn_index")
                if isinstance(question_turn_index, int):
                    pending_assistant_tool_call["__deepspace_provider_continuation_turn_index"] = (
                        question_turn_index
                    )
                conversation_messages.extend(
                    [
                        pending_assistant_tool_call,
                        {
                            "role": "tool",
                            "tool_call_id": pending_call_id,
                            "content": json.dumps(
                                {
                                    # This is the completed result of the
                                    # original ask_user call.  Replaying it as
                                    # ``awaiting_user: true`` makes providers
                                    # reasonably ask the same question again.
                                    "awaiting_user": False,
                                    "status": "answered",
                                    "question": pending_question,
                                    "answer": prompt,
                                    "options": (
                                        pending_options if isinstance(pending_options, list) else []
                                    ),
                                    "questions": (
                                        pending_questions
                                        if isinstance(pending_questions, list)
                                        else []
                                    ),
                                },
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ),
                        },
                        {"role": "user", "content": prompt},
                        {
                            "role": "system",
                            "content": (
                                "The clarification above has been answered by the user. "
                                "Do not ask that same question again. Continue the existing "
                                "task using the answer supplied in the tool result."
                            ),
                        },
                    ]
                )
            else:
                conversation_messages.append({"role": "user", "content": prompt})
        elif not resume_approval_id and not resume_from_request_id and not retry_from_saved_prompt:
            conversation_messages.append({"role": "user", "content": prompt})
        answer_parts: list[str] = []
        thinking_parts: list[str] = []
        generated_artifacts: list[dict[str, Any]] = []
        citations: list[dict[str, Any]] = []
        native_research_stats = {
            "searches": 0,
            "results": 0,
            "pages": 0,
            "blocked_pages": 0,
            "images": 0,
        }
        used_memories: list[dict[str, Any]] = []
        memory_written_this_turn = False
        forced_answer: str | None = None
        # A freshness request without fetched evidence must not be delegated to
        # the model.  Otherwise a fluent model can stream plausible but stale
        # "latest" news before post-processing can remove its fake citations.
        seen_tool_calls: dict[str, int] = {}
        from app.deepspace.services.runtime.loop_guard import ToolLoopGuard

        loop_guard = ToolLoopGuard()
        mcp_call_count = 0
        mcp_discovery_call_count = 0
        native_discovery_call_count = 0
        native_discovery_seen: set[tuple[str, tuple[str, ...]]] = set()
        mcp_result_chars = 0
        native_result_chars = 0
        pending_images: list[str] = []
        awaiting_user: dict[str, Any] | None = None
        awaiting_approval: dict[str, Any] | None = None
        # The model loop has no aggregate wall-clock deadline. Individual
        # provider requests, tool executions, cancellation checks, and policy
        # budgets remain bounded independently.
        loop_deadline = float("inf")
        round_index = 0
        empty_provider_retries = 0
        clarification_retries = 0
        invalid_tool_argument_retries = 0
        invalid_tool_error_messages: list[str] = []
        invalid_tool_names: list[str] = []
        terminal_status = "running"
        last_context_used_tokens: int | None = None
        last_context_remaining_tokens: int | None = None
        last_context_usage: float | None = None
        last_context_compacted = False
        last_reserved_output_tokens = 0
        last_prompt_cache_mode = "none"
        last_prompt_cache_eligible = False
        last_context_epoch: dict[str, Any] = {"epoch": 1, "updated_reason": "initial"}
        last_token_categories: dict[str, int] = {
            "system_context_tokens": 0,
            "tool_schema_tokens": 0,
            "tool_result_tokens": 0,
        }
        last_provider_usage: dict[str, Any] = {"usage_source": "unavailable"}
        # Provider usage is reported per model request.  A DeepSpace turn can
        # contain several requests when tools or recovery steps run, so keep
        # the scope explicit instead of presenting the last request as the
        # total turn usage.
        provider_usage_rounds_seen = 0
        provider_turn_usage_seen = False
        provider_turn_usage_totals: dict[str, int] = {
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_input_tokens": 0,
            "cache_write_input_tokens": 0,
            "reasoning_tokens": 0,
        }
        provider_turn_usage_rounds: dict[str, int] = {
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_input_tokens": 0,
            "cache_write_input_tokens": 0,
            "reasoning_tokens": 0,
        }

        def provider_turn_usage_snapshot() -> dict[str, Any]:
            if not provider_turn_usage_seen:
                return {"usage_source": "unavailable"}
            snapshot: dict[str, Any] = {
                usage_key: (
                    provider_turn_usage_totals[usage_key]
                    if provider_turn_usage_rounds[usage_key] == provider_usage_rounds_seen
                    else None
                )
                for usage_key in provider_turn_usage_totals
            }
            snapshot["usage_source"] = "provider"
            return snapshot

        provider_output_tokens_total = 0
        provider_output_usage_rounds = 0
        provider_output_usage_complete = True
        provider_generation_duration_ms = 0.0
        provider_generation_timing_complete = True
        provider_generation_buffered = False
        if conversation_id is None:
            raise RuntimeError("DeepSpace requires a conversation before building context.")
        session_input_tokens, session_output_tokens = self._conversation_session_usage(
            auth=auth,
            conversation_id=conversation_id,
            exclude_message_id=assistant_message.id,
        )
        request_input_tokens = 0
        request_output_tokens = 0
        user_visible_input_tokens = self._estimate_visible_tokens(
            [{"role": "user", "content": prompt}]
        )
        visible_conversation_tokens = self._estimate_visible_tokens(
            [message for message in visible_history if message.get("role") in {"user", "assistant"}]
            + [{"role": "user", "content": prompt}]
        )
        try:
            is_browser_resume = bool(
                isinstance(resumed_pending, dict) and resumed_pending.get("browser")
            )
            if resume_denied:
                terminal_status = "blocked"
                pending_tool_name = str((resumed_pending or {}).get("tool_name") or "MCP tool")
                if is_browser_resume:
                    browser_site = str((resumed_pending or {}).get("site") or "the requested site")
                    if (resumed_pending or {}).get("approval_kind") == "browser_handoff":
                        forced_answer = "The browser handoff was cancelled; no further browser action was performed."
                    else:
                        forced_answer = (
                            f"Browser access to {browser_site} was denied; no page was opened."
                        )
                    yield sse(
                        "permission_denied",
                        {
                            "approval_id": resume_approval_id,
                            "tool_name": pending_tool_name,
                            "message": forced_answer,
                            "browser": True,
                            "approval_kind": (resumed_pending or {}).get("approval_kind"),
                            "site": browser_site,
                        },
                    )
                else:
                    forced_answer = f"The requested MCP action ({pending_tool_name}) was denied; no remote action was performed."
                    yield sse(
                        "permission_denied",
                        {
                            "approval_id": resume_approval_id,
                            "tool_name": pending_tool_name,
                            "message": forced_answer,
                        },
                    )
                if run_id is not None:
                    self.runtime.clear_pending_approval(run_id=run_id)
            elif resumed_pending is not None and is_browser_resume:
                pending_call_id = str(resumed_pending.get("call_id") or "")
                raw_pending_arguments = resumed_pending.get("tool_input")
                pending_arguments = (
                    raw_pending_arguments if isinstance(raw_pending_arguments, dict) else {}
                )
                public_pending_arguments = self._public_tool_input(
                    "browser_task", pending_arguments
                )
                if not pending_call_id:
                    terminal_status = "blocked"
                    forced_answer = (
                        "The browser approval request was incomplete, so no browser action was run."
                    )
                    yield sse(
                        "permission_denied",
                        {"approval_id": resume_approval_id, "message": forced_answer},
                    )
                    if run_id is not None:
                        self.runtime.clear_pending_approval(run_id=run_id)
                else:
                    pending_call = {
                        "id": pending_call_id,
                        "type": "function",
                        "function": {
                            "name": "browser_task",
                            "arguments": json.dumps(
                                public_pending_arguments,
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ),
                        },
                    }
                    approved_assistant_tool_call: dict[str, Any] = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [pending_call],
                    }
                    approval_turn_index = resumed_pending.get("turn_index")
                    if isinstance(approval_turn_index, int):
                        approved_assistant_tool_call[
                            "__deepspace_provider_continuation_turn_index"
                        ] = approval_turn_index
                    conversation_messages.append(approved_assistant_tool_call)
                    pending_step_id = str(
                        resumed_pending.get("step_id") or f"browser_{pending_call_id}"
                    )
                    yield sse(
                        "permission_granted",
                        {
                            "approval_id": resume_approval_id,
                            "tool_name": "browser_task",
                            "tool_id": pending_call_id,
                            "step_id": pending_step_id,
                            "browser": True,
                            "approval_kind": resumed_pending.get("approval_kind"),
                            "site": resumed_pending.get("site"),
                        },
                    )
                    yield sse(
                        "tool_start",
                        {
                            "tool_name": "browser_task",
                            "tool_id": pending_call_id,
                            "step_id": pending_step_id,
                            "tool_input": public_pending_arguments,
                            "permission_level": "approved",
                            "turn_index": 0,
                            "started_at": self._now(),
                        },
                    )
                    browser_resume_result = await self._continue_browser_approval(
                        approval_id=str(
                            resumed_pending.get("approval_id") or resume_approval_id or ""
                        ),
                        auth=auth,
                        conversation_id=conversation_id,
                        original_arguments=pending_arguments,
                    )
                    browser_resume_status = str(browser_resume_result.get("status") or "")
                    pending_success = browser_resume_status not in {
                        "error",
                        "expired",
                        "denied",
                        "cancelled",
                        "handoff_cancelled",
                        "pending_approval",
                    }
                    if pending_success:
                        pending_output = json.dumps(
                            browser_resume_result,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    else:
                        pending_output = str(
                            browser_resume_result.get("error")
                            or browser_resume_result.get("message")
                            or "Browser action failed safely."
                        )
                    conversation_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": pending_call_id,
                            "content": pending_output,
                        }
                    )
                    if run_id is not None:
                        self.runtime.record_step(
                            run_id=run_id,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            step_type="browser_tool_result",
                            status="completed" if pending_success else "failed",
                            tool_name="browser_task",
                            tool_call_id=pending_call_id,
                            input_json=public_pending_arguments,
                            result_json={
                                "success": pending_success,
                                "output": pending_output,
                            },
                        )
                        self.runtime.update_checkpoint(
                            run_id=run_id,
                            status="running",
                            checkpoint={
                                "status": "running",
                                "phase": "tool_result",
                                "turn_index": 0,
                                "tool_name": "browser_task",
                                "tool_call_id": pending_call_id,
                                "tool_success": pending_success,
                                "next_phase": "model",
                            },
                        )
                        self.runtime.clear_pending_approval(run_id=run_id)
                    yield sse(
                        "tool_result" if pending_success else "tool_error",
                        {
                            "tool_name": "browser_task",
                            "tool_id": pending_call_id,
                            "step_id": pending_step_id,
                            "tool_input": public_pending_arguments,
                            "output" if pending_success else "error": pending_output,
                            "success": pending_success,
                            "turn_index": 0,
                            "completed_at": self._now(),
                        },
                    )
            elif resumed_pending is not None:
                pending_tool_name = str(resumed_pending.get("tool_name") or "")
                pending_binding = mcp_bindings.get(pending_tool_name)
                pending_call_id = str(resumed_pending.get("call_id") or "")
                pending_mcp_arguments = resumed_pending.get("tool_input")
                if (
                    pending_binding is None
                    or not isinstance(pending_mcp_arguments, dict)
                    or not pending_call_id
                    or not self._pending_mcp_approval_matches_catalog(
                        resumed_pending,
                        pending_binding,
                    )
                ):
                    terminal_status = "blocked"
                    forced_answer = (
                        "The connected app's tool definition changed after the approval request. "
                        "That approval is no longer valid, so no action was run. Ask DeepSpace to "
                        "prepare the action again and review the updated request."
                    )
                    yield sse(
                        "permission_denied",
                        {"approval_id": resume_approval_id, "message": forced_answer},
                    )
                    if run_id is not None:
                        self.runtime.clear_pending_approval(run_id=run_id)
                else:
                    pending_call = {
                        "id": pending_call_id,
                        "type": "function",
                        "function": {
                            "name": pending_tool_name,
                            "arguments": json.dumps(
                                pending_mcp_arguments,
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ),
                        },
                    }
                    approved_mcp_tool_call: dict[str, Any] = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [pending_call],
                    }
                    approval_turn_index = resumed_pending.get("turn_index")
                    if isinstance(approval_turn_index, int):
                        approved_mcp_tool_call["__deepspace_provider_continuation_turn_index"] = (
                            approval_turn_index
                        )
                    conversation_messages.append(approved_mcp_tool_call)
                    pending_step_id = str(
                        resumed_pending.get("step_id") or f"mcp_{pending_call_id}"
                    )
                    yield sse(
                        "permission_granted",
                        {
                            "approval_id": resume_approval_id,
                            "tool_name": pending_tool_name,
                            "tool_id": pending_call_id,
                            "step_id": pending_step_id,
                        },
                    )
                    yield sse(
                        "tool_start",
                        {
                            "tool_name": pending_tool_name,
                            "tool_id": pending_call_id,
                            "step_id": pending_step_id,
                            "tool_input": pending_mcp_arguments,
                            "permission_level": "approved",
                            "turn_index": 0,
                            "started_at": self._now(),
                        },
                    )
                    pending_result = await self._run_tool_call(
                        tool_name=pending_tool_name,
                        arguments=pending_arguments,
                        auth=auth,
                        conversation_id=conversation_id,
                        web_provider=web_provider,
                        web_candidate=web_candidate,
                        request=request,
                        loop_deadline=loop_deadline,
                        run_id=run_id,
                        read_semaphore=asyncio.Semaphore(1),
                        write_lock=asyncio.Lock(),
                        mcp_binding=pending_binding,
                        mcp_bindings=mcp_bindings,
                        mcp_approval_granted=True,
                        assistant_message_id=assistant_message.id,
                        user_prompt=prompt,
                        native_tool_names=native_tool_names,
                    )
                    pending_success = bool(pending_result.get("success"))
                    pending_payload = pending_result.get("payload")
                    pending_output = (
                        json.dumps(pending_payload, ensure_ascii=False, separators=(",", ":"))
                        if pending_success
                        else str(pending_result.get("error") or "MCP action failed safely.")
                    )
                    conversation_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": pending_call_id,
                            "content": pending_output,
                        }
                    )
                    if run_id is not None:
                        self.runtime.record_step(
                            run_id=run_id,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            step_type="mcp_tool_result",
                            status="completed" if pending_success else "failed",
                            tool_name=pending_tool_name,
                            tool_call_id=pending_call_id,
                            input_json=pending_arguments,
                            result_json={
                                "success": pending_success,
                                "output": pending_output,
                            },
                        )
                        self.runtime.update_checkpoint(
                            run_id=run_id,
                            status="running",
                            checkpoint={
                                "status": "running",
                                "phase": "tool_result",
                                "turn_index": 0,
                                "tool_name": pending_tool_name,
                                "tool_call_id": pending_call_id,
                                "tool_success": pending_success,
                                "next_phase": "model",
                            },
                        )
                        self.runtime.clear_pending_approval(run_id=run_id)
                    yield sse(
                        "tool_result" if pending_success else "tool_error",
                        {
                            "tool_name": pending_tool_name,
                            "tool_id": pending_call_id,
                            "step_id": pending_step_id,
                            "tool_input": pending_arguments,
                            "output" if pending_success else "error": pending_output,
                            "success": pending_success,
                            "turn_index": 0,
                            "completed_at": self._now(),
                        },
                    )

            while True:
                if resume_denied or forced_answer is not None:
                    break
                round_index += 1
                if run_id is not None:
                    self.runtime.update_checkpoint(
                        run_id=run_id,
                        status="running",
                        checkpoint={
                            "turn_index": round_index,
                            "phase": "model",
                            **transition_checkpoint(
                                previous=None,
                                next_phase=RuntimePhase.MODEL_REQUESTED,
                                turn_index=round_index,
                            ),
                        },
                    )
                if await self._request_disconnected(request):
                    terminal_status = "cancelled"
                    if run_id is not None:
                        self.runtime.finish(
                            run_id=run_id,
                            status="cancelled",
                            error="client_disconnected",
                        )
                    break
                if run_id is not None and self.runtime.is_cancel_requested(run_id=run_id):
                    terminal_status = "cancelled"
                    self.runtime.finish(run_id=run_id, status="cancelled", error="user_cancelled")
                    break
                tool_calls: dict[int, dict[str, Any]] = {}
                provider_continuation_parts: list[str] = []
                # Providers can split a function call across many SSE chunks.
                # Track exactly what has already been sent to the UI so the
                # activity timeline can render real argument deltas without
                # inventing progress or displaying an unnamed duplicate tool.
                emitted_tool_argument_lengths: dict[int, int] = {}
                round_answer_start = len(answer_parts)
                round_thinking_start = len(thinking_parts)
                round_artifact_start = len(generated_artifacts)
                request_images = [*attachment_vision_images, *pending_images]
                pending_images.clear()
                lifecycle_instruction: str | None = None
                if managed_task_run:
                    tools_for_round = self._tools_for_task_lifecycle(
                        stage=task_lifecycle_stage,
                        all_tools=available_tools,
                        has_work_evidence=task_has_work_evidence,
                    )
                    lifecycle_instruction = self._task_lifecycle_instruction(
                        stage=task_lifecycle_stage,
                        task_id=active_task_id,
                    )
                else:
                    tools_for_round = available_tools
                # Provider cache prefixes must be byte-stable. Tool order is
                # semantic-free, so normalize it before every request.
                tools_for_round = sorted(
                    unique_tool_definitions(tools_for_round),
                    key=lambda tool: str((tool.get("function") or {}).get("name") or ""),
                )
                # Do not impose an AverQel output cap.  Discovery attaches an
                # explicit model limit when the provider advertises one;
                # otherwise ``None`` lets the provider apply its own default.
                # The application setting is used only as a local context
                # reservation below, never sent as max_tokens to the model.
                request_max_tokens = getattr(candidate, "max_output_tokens", None)
                context_output_reservation = max(
                    512, int(getattr(self.settings, "llm_max_tokens_per_request", 1024))
                )
                provider_read_timeout = max(
                    15,
                    min(
                        300,
                        int(
                            getattr(
                                self.settings,
                                "deepspace_provider_read_timeout_seconds",
                                300,
                            )
                        ),
                    ),
                )
                request_messages = list(conversation_messages)
                if lifecycle_instruction:
                    request_messages.append({"role": "system", "content": lifecycle_instruction})
                deepseek_tool_protocol_active = bool(tools_for_round) or any(
                    message.get("role") == "tool" or message.get("tool_calls")
                    for message in request_messages
                )
                request_messages = await self._restore_provider_continuations(
                    request_messages,
                    provider_type=candidate.provider_type,
                    model_name=candidate.model_name,
                    continuation_required=(
                        deepseek_tool_protocol_active
                        and uses_deepseek_reasoning_protocol(
                            candidate.provider_type, candidate.model_name
                        )
                        and (
                            thinking_enabled
                            or bool(reasoning_effort)
                            or is_deepseek_v4_model(candidate.model_name)
                            or reasoning_capabilities(
                                candidate.provider_type,
                                candidate.model_name,
                                base_url=candidate.base_url,
                            ).get("reasoning_capabilities_known")
                            is not True
                        )
                    ),
                    auth=auth,
                    conversation_id=conversation_id,
                    assistant_message=assistant_message,
                )
                # Calculate before fitting so optional result and history
                # pressure is visible even when the request later compacts.
                # The existing context fitter remains the final hard safety
                # boundary and keeps the user message/policy intact.
                round_budget = self.context_budget.allocate(
                    context_window=candidate.context_window,
                    system_tokens=self._estimate_context_tokens(
                        [message for message in request_messages if message.get("role") == "system"]
                    ),
                    tool_schema_tokens=self._estimate_context_tokens([], tools_for_round),
                    user_tokens=self._estimate_context_tokens(
                        [{"role": "user", "content": prompt}]
                    ),
                    prior_tool_result_tokens=self._estimate_context_tokens(
                        [message for message in request_messages if message.get("role") == "tool"]
                    ),
                    reserved_output_tokens=(request_max_tokens or context_output_reservation),
                    workload=self._workload_for_prompt(
                        prompt=effective_routing_prompt,
                        research_requested=research_requested,
                    ),
                )
                context_tier = (
                    "unknown"
                    if not candidate.context_window
                    else "small" if candidate.context_window <= 16_384 else "large"
                )
                DEEPSPACE_BUDGET_ALLOCATIONS_TOTAL.labels(
                    workload=round_budget.workload,
                    context_tier=context_tier,
                ).inc()
                increment_runtime_metric("deepspace_budget_allocations_total")
                selected_tool_names = self._tool_names(tools_for_round)
                canary_mismatch = any(
                    name not in MCP_BROKER_TOOL_NAMES and not NATIVE_TOOL_REGISTRY.contains(name)
                    for name in selected_tool_names
                )
                if canary_mismatch:
                    DEEPSPACE_CANARY_MISMATCHES_TOTAL.inc()
                    increment_runtime_metric("deepspace_canary_mismatches_total")
                last_context_epoch = self.context_epochs.reconcile(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    provider=str(candidate.provider_type),
                    model=str(candidate.model_name),
                    baseline={
                        "policy": (
                            DEEPSPACE_COMPACT_POLICY
                            if tool_profile == "direct"
                            else DEEPSPACE_AGENT_POLICY
                        ),
                        "turn_boundary": self._current_turn_memory_boundary(),
                    },
                    sources={
                        "mcp_services": sorted(
                            {
                                str(binding.server.name)
                                for binding in mcp_bindings.values()
                                if getattr(binding, "server", None) is not None
                            }
                        ),
                        "tool_names": sorted(
                            str((tool.get("function") or {}).get("name") or "")
                            for tool in tools_for_round
                        ),
                        "lifecycle": lifecycle_instruction or "",
                    },
                )
                if (
                    last_context_epoch.get("changed")
                    or last_context_epoch.get("updated_reason") == "compaction"
                ):
                    add = getattr(self.db, "add", None)
                    flush = getattr(self.db, "flush", None)
                    if callable(add) and callable(flush):
                        add(
                            DeepSpaceContextEpoch(
                                tenant_id=auth.tenant_id,
                                user_id=auth.user_id,
                                conversation_id=conversation_id,
                                provider_type=str(candidate.provider_type),
                                model_name=str(candidate.model_name),
                                epoch=int(last_context_epoch.get("epoch") or 1),
                                reason=str(
                                    last_context_epoch.get("updated_reason") or "source_update"
                                ),
                                baseline_digest=str(
                                    last_context_epoch.get("baseline_digest") or ""
                                ),
                                source_snapshot=dict(
                                    last_context_epoch.get("source_digests") or {}
                                ),
                            )
                        )
                        flush()
                        # The context epoch's tenant foreign key takes a row
                        # lock. Release it before yielding progress or doing
                        # any work that can wait on the provider.
                        self.db.commit()
                request_messages, request_compacted, context_overflow_prevented = (
                    self._fit_history_to_context(
                        request_messages,
                        context_window=candidate.context_window,
                        max_output_tokens=(request_max_tokens or context_output_reservation),
                        tools=tools_for_round,
                        history_budget_tokens=round_budget.history_budget_tokens,
                    )
                )
                request_messages = self._strip_provider_internal_fields(request_messages)
                context_used_tokens = self._estimate_context_tokens(
                    request_messages,
                    tools_for_round,
                )
                last_token_categories = self._estimate_request_token_categories(
                    request_messages, tools_for_round
                )
                if request_compacted:
                    last_context_epoch = self.context_epochs.advance_for_compaction(
                        last_context_epoch
                    )
                    DEEPSPACE_CONTEXT_COMPACTIONS_TOTAL.labels(reason="context_fit").inc()
                    increment_runtime_metric("deepspace_context_compactions_total")
                if context_overflow_prevented:
                    DEEPSPACE_CONTEXT_OVERFLOW_PREVENTED_TOTAL.labels(action="context_fit").inc()
                    increment_runtime_metric("deepspace_overflow_prevented_total")
                context_remaining_tokens = (
                    max(0, int(candidate.context_window) - context_used_tokens)
                    if candidate.context_window
                    else None
                )
                context_usage = (
                    min(1.0, context_used_tokens / candidate.context_window)
                    if candidate.context_window
                    else None
                )
                last_context_used_tokens = context_used_tokens
                last_context_remaining_tokens = context_remaining_tokens
                last_context_usage = context_usage
                last_context_compacted = request_compacted
                reserved_output_tokens = (
                    min(
                        request_max_tokens or context_output_reservation,
                        max(0, int(candidate.context_window) - context_used_tokens),
                    )
                    if candidate.context_window
                    else (request_max_tokens or 0)
                )
                last_reserved_output_tokens = reserved_output_tokens
                request_input_tokens += context_used_tokens
                session_input_tokens += context_used_tokens
                budget_state = self._context_budget_state(
                    used_tokens=context_used_tokens,
                    context_limit=candidate.context_window,
                    reserved_output_tokens=reserved_output_tokens,
                    compacted=request_compacted,
                )
                context_transport = self._provider_context_transport(
                    candidate=candidate,
                    auth=auth,
                    conversation_id=conversation_id,  # gitleaks:allow
                )
                last_prompt_cache_mode = str(context_transport["mode"])
                last_prompt_cache_eligible = bool(context_transport["cache_eligible"])
                yield sse(
                    "metrics",
                    {
                        "contextUsedTokens": context_used_tokens,
                        "contextRemainingTokens": context_remaining_tokens,
                        "contextUsage": context_usage,
                        "contextUsageSource": "estimated_local",
                        "sessionInputTokens": session_input_tokens,
                        "sessionOutputTokens": session_output_tokens,
                        "sessionTotalTokens": session_input_tokens + session_output_tokens,
                        "requestInputTokens": request_input_tokens,
                        "requestOutputTokens": request_output_tokens,
                        "requestInputTokensSource": "serialized_request_estimate",
                        "requestOutputTokensSource": "serialized_response_estimate",
                        "userVisibleInputTokens": user_visible_input_tokens,
                        "userVisibleOutputTokens": 0,
                        "conversationVisibleTokens": visible_conversation_tokens,
                        "maxOutputTokens": request_max_tokens,
                        "toolProfile": tool_profile,
                        "toolSchemaCount": len(tools_for_round),
                        "mcpExposureMode": "broker" if mcp_bindings else "none",
                        "mcpBrokerToolCount": len(mcp_tools),
                        "mcpCallsUsed": mcp_call_count,
                        "mcpCallsRemaining": max(0, self.mcp_max_calls_per_turn - mcp_call_count),
                        "mcpDiscoveryCallsUsed": mcp_discovery_call_count,
                        "mcpResultCharsUsed": mcp_result_chars,
                        "mcpResultCharsRemaining": max(
                            0, self.mcp_max_result_chars_per_turn - mcp_result_chars
                        ),
                        "mcpResultCharsLimit": self.mcp_max_result_chars_per_turn,
                        "adaptiveMcpPreviewChars": round_budget.mcp_preview_chars,
                        "adaptiveHistoryBudgetTokens": round_budget.history_budget_tokens,
                        "adaptiveToolResultBudgetTokens": round_budget.tool_result_budget_tokens,
                        "adaptiveBudgetWorkload": round_budget.workload,
                        "nativeToolResultCharsUsed": native_result_chars,
                        "nativeToolResultCharsLimit": (
                            round_budget.tool_result_budget_tokens * 4
                            if round_budget.tool_result_budget_tokens is not None
                            else None
                        ),
                        "toolProfileCanary": {
                            "tool_count": len(tools_for_round),
                            "native_schema_digests": sorted(
                                NATIVE_TOOL_REGISTRY.spec(name).schema_digest
                                for name in self._tool_names(tools_for_round)
                                if NATIVE_TOOL_REGISTRY.contains(name)
                            ),
                        },
                        "contextEpoch": last_context_epoch.get("epoch"),
                        "contextEpochReason": last_context_epoch.get("updated_reason"),
                        "contextSourceUpdates": last_context_epoch.get("source_updates", []),
                        **last_token_categories,
                        "cachedInputTokens": None,
                        "uncachedInputTokens": context_used_tokens,
                        "tokenCategorySource": "serialized_request_estimate",
                        "providerUsageScope": "unavailable",
                        "providerUsageRoundCount": 0,
                        "providerTurnUsage": {"usage_source": "unavailable"},
                        "promptCacheMode": context_transport["mode"],
                        "promptCacheEligible": context_transport["cache_eligible"],
                        "promptCacheStatus": context_transport.get("cache_status", "unknown"),
                        "promptCachePrefixDigest": context_transport.get("cache_prefix_digest"),
                        **budget_state,
                        **(
                            {"contextLimit": candidate.context_window}
                            if candidate.context_window
                            else {}
                        ),
                        **(
                            {"contextLimitSource": candidate.context_window_source}
                            if candidate.context_window_source
                            else {}
                        ),
                    },
                )
                candidate_metadata = cast(dict[str, Any], getattr(candidate, "metadata", {}) or {})
                cached_reasoning_capabilities: dict[str, Any] = {}
                candidate_provider_config_id = getattr(candidate, "provider_config_id", None)
                if candidate_provider_config_id is not None:
                    cached_model = self.providers.model_cache.get_model(
                        tenant_id=auth.tenant_id,
                        provider_config_id=candidate_provider_config_id,
                        model_name=candidate.model_name,
                        model_kind="chat",
                    )
                    cached_capabilities = getattr(cached_model, "capabilities_json", None)
                    if isinstance(cached_capabilities, dict):
                        cached_reasoning_capabilities = cached_capabilities
                profile_capabilities = reasoning_capabilities(
                    candidate.provider_type,
                    candidate.model_name,
                    base_url=candidate.base_url,
                )
                resolved_reasoning_capabilities = merge_reasoning_capabilities(
                    candidate.provider_type,
                    candidate.model_name,
                    base_url=candidate.base_url,
                    advertised={**candidate_metadata, **cached_reasoning_capabilities},
                )
                codex_efforts = (
                    codex_supported_reasoning_efforts(
                        candidate_metadata.get("codex_desktop"), candidate.model_name
                    )
                    if candidate.provider_type == "openai"
                    and candidate.auth_mode == "codex_desktop"
                    else None
                )
                codex_efforts_known = codex_efforts is not None
                cached_efforts_known = (
                    resolved_reasoning_capabilities.get("reasoning_capabilities_known") is True
                )
                raw_configured_efforts = (
                    codex_efforts
                    if codex_efforts_known
                    else (
                        resolved_reasoning_capabilities.get("supported_reasoning_efforts", [])
                        if cached_efforts_known
                        else candidate_metadata.get("supported_reasoning_efforts", [])
                    )
                )
                if (
                    not codex_efforts_known
                    and not cached_efforts_known
                    and (
                        not isinstance(raw_configured_efforts, list | tuple)
                        or not raw_configured_efforts
                    )
                ):
                    compatible_metadata = candidate_metadata.get("openai_compatible")
                    reasoning_metadata = (
                        compatible_metadata.get("reasoning")
                        if isinstance(compatible_metadata, dict)
                        else None
                    )
                    raw_configured_efforts = (
                        reasoning_metadata.get("supported_efforts", [])
                        if isinstance(reasoning_metadata, dict)
                        else []
                    )
                configured_efforts = (
                    raw_configured_efforts
                    if isinstance(raw_configured_efforts, list | tuple)
                    else ()
                )
                supported_efforts = tuple(
                    value
                    for item in configured_efforts
                    if (value := normalize_reasoning_effort_value(item)) is not None
                )
                reasoning_capabilities_known = (
                    codex_efforts_known
                    or cached_efforts_known
                    or candidate.provider_type == "custom"
                    or bool(candidate_metadata.get("supported_reasoning_efforts"))
                    or profile_capabilities.get("reasoning_capabilities_known") is True
                )
                if not supported_efforts and not codex_efforts_known and not cached_efforts_known:
                    fallback_efforts = profile_capabilities.get("supported_reasoning_efforts", [])
                    supported_efforts = tuple(
                        value
                        for item in (
                            fallback_efforts if isinstance(fallback_efforts, list | tuple) else ()
                        )
                        if (value := normalize_reasoning_effort_value(item)) is not None
                    )
                selected_effort = _normalize_reasoning_effort(
                    reasoning_effort,
                    supported_efforts,
                    capabilities_known=reasoning_capabilities_known,
                )
                request_payload = ChatGenerateRequest(
                    model=candidate.model_name,
                    messages=request_messages,
                    temperature=self.settings.llm_temperature,
                    max_tokens=request_max_tokens,
                    base_url=candidate.base_url or "",
                    api_key=candidate.api_key,
                    stream=True,
                    reasoning_enabled=thinking_enabled or bool(selected_effort),
                    reasoning_effort=selected_effort,
                    images=request_images or None,
                    tools=tools_for_round or None,
                    tool_choice=(
                        "required"
                        if tools_for_round
                        and (
                            managed_task_run
                            or (round_index == 1 and connected_service_tool_required)
                        )
                        and supports_required_tool_choice(
                            candidate.provider_type, candidate.model_name
                        )
                        else ("auto" if tools_for_round else None)
                    ),
                    prompt_cache_mode=(
                        context_transport["mode"]
                        if context_transport["mode"] in {"anthropic_auto", "google_implicit"}
                        else None
                    ),
                    prompt_cache_key=str(context_transport.get("cache_key") or "") or None,
                    prompt_cache_retention=(
                        context_transport["retention"]
                        if context_transport.get("retention") in {"in_memory", "5m", "1h", "24h"}
                        else None
                    ),
                    metadata={
                        "surface": "deepspace",
                        "conversation_id": str(conversation_id),
                        "provider_type": candidate.provider_type,
                        **(
                            {
                                "tenant_id": str(auth.tenant_id),
                                "user_id": str(auth.user_id),
                                "provider_config_id": str(candidate.provider_config_id),
                            }
                            if (
                                getattr(candidate, "auth_mode", None) == "codex_desktop"
                                or getattr(candidate, "metadata", {}).get("runtime_target")
                                == "desktop"
                            )
                            and getattr(candidate, "provider_config_id", None)
                            else {}
                        ),
                        # A model without published reasoning controls keeps its
                        # provider default; known models treat null as explicit Off.
                        "reasoning_mode": (
                            "explicit"
                            if thinking_enabled
                            else "off" if reasoning_capabilities_known else "auto"
                        ),
                        "model_reasoning_capabilities": {
                            key: resolved_reasoning_capabilities[key]
                            for key in (
                                "supports_reasoning",
                                "reasoning_capabilities_known",
                                "supported_reasoning_efforts",
                                "supports_thinking_toggle",
                                "request_controls_on",
                                "request_controls_off",
                                "reasoning_effort_values",
                            )
                            if key in resolved_reasoning_capabilities
                        },
                        "timeout_seconds": min(
                            15, int(getattr(self.settings, "llm_timeout_seconds", 15))
                        ),
                        "read_timeout_seconds": provider_read_timeout,
                        "run_id": str(run_id) if run_id else None,
                        "turn_index": round_index,
                        "prompt_cache_eligible": bool(context_transport["cache_eligible"]),
                        "prompt_cache_status": context_transport.get("cache_status", "unknown"),
                        "prompt_cache_prefix_digest": context_transport.get("cache_prefix_digest"),
                        "prompt_baseline_version": context_transport.get("baseline_version"),
                        "prompt_baseline_digest": context_transport.get("baseline_digest"),
                    },
                )
                stream_events = getattr(provider, "stream_generate_events", None)
                image_fallback_stream_factory = None
                image_fallback_no_text_message = None
                # Capture the values used by the nested fallback factory.
                # The factory may run after this loop advances, so do not
                # close over the nullable provider candidate or budget object.
                image_fallback_context_window = (
                    candidate.context_window if candidate is not None else None
                )
                image_fallback_history_budget_tokens = round_budget.history_budget_tokens
                if attachment_vision_images and len(request_images) == len(
                    attachment_vision_images
                ):
                    sent_image_ids = {
                        file_id
                        for file_id, status in attachment_vision_statuses.items()
                        if status == "Image included as visual input."
                    }
                    sent_image_rows = [
                        row for row in image_attachments if str(row.id) in sent_image_ids
                    ]

                    async def build_image_ocr_fallback_stream(
                        rows: list[DeepSpaceWorkspaceFile] = sent_image_rows,
                        file_ids: set[str] = sent_image_ids,
                        source_payload: ChatGenerateRequest = request_payload,
                        attachment_manifest: list[dict[str, Any]] = attachments,
                        original_statuses: dict[str, str] = attachment_vision_statuses,
                        provider_stream: Any = stream_events,
                        selected_provider: Any = provider,
                        model_context_window: int | None = image_fallback_context_window,
                        output_token_limit: int = (
                            request_max_tokens or context_output_reservation
                        ),
                        round_tools: list[dict[str, Any]] = tools_for_round,
                        history_budget_tokens: int | None = image_fallback_history_budget_tokens,
                    ) -> Any | None:
                        fallback_text, fallback_states = (
                            await self._prepare_attachment_ocr_fallback(
                                rows,
                                tenant_id=auth.tenant_id,
                            )
                        )
                        ocr_context, has_ocr_text = self._attachment_ocr_fallback_instruction(
                            rows,
                            original_statuses,
                            image_ids=file_ids,
                            only_not_visual=False,
                            extracted_text_by_id=fallback_text,
                            extraction_state_by_id=fallback_states,
                        )
                        if not has_ocr_text:
                            return None
                        fallback_image_statuses = dict(original_statuses)
                        for file_id in file_ids:
                            fallback_image_statuses[file_id] = (
                                "Visual input was rejected by the selected model; use only "
                                "DeepSpace OCR text for this file."
                            )
                        fallback_base_messages = [
                            dict(message) for message in source_payload.messages
                        ]
                        self._set_dynamic_system_instruction(
                            fallback_base_messages,
                            key="current_turn_attachments",
                            content=self._attachment_system_instruction(
                                attachment_manifest,
                                fallback_image_statuses,
                            ),
                        )
                        fallback_messages, _, _ = self._fit_history_to_context(
                            [
                                *fallback_base_messages,
                                {"role": "system", "content": ocr_context},
                            ],
                            context_window=model_context_window,
                            max_output_tokens=output_token_limit,
                            tools=round_tools,
                            history_budget_tokens=history_budget_tokens,
                        )
                        fallback_payload = replace(
                            source_payload,
                            messages=fallback_messages,
                            images=None,
                        )
                        stream = provider_stream or selected_provider.stream_generate
                        return stream(fallback_payload)

                    image_fallback_stream_factory = build_image_ocr_fallback_stream
                    image_fallback_no_text_message = (
                        "The selected model rejected the image, and DeepSpace OCR found no "
                        "readable text. Try a clearer image or choose a model with image support."
                    )
                cancelled_during_provider_stream = False
                last_runtime_heartbeat = time.monotonic()
                round_provider_usage: dict[str, Any] = {}
                round_output_tracking: dict[str, Any] = {
                    "first_monotonic": None,
                    "last_monotonic": None,
                    "event_count": 0,
                    "last_event": None,
                    "buffered": False,
                }

                # Context preparation may flush a context-epoch row with a
                # tenant foreign key. Commit prepared state before opening or
                # awaiting the provider stream so its transaction cannot hold
                # tenant locks while a model is generating or waiting on I/O.
                self.db.commit()

                if callable(stream_events):
                    if first_provider_request_monotonic is None:
                        first_provider_request_monotonic = time.monotonic()
                    async for stream_item in self._provider_stream_with_retry(
                        lambda payload=request_payload, stream=stream_events: stream(payload),
                        run_id=run_id,
                        deadline=loop_deadline,
                        cancel_key=provider_cancel_key,
                        provider_type=candidate.provider_type,
                        image_fallback_stream_factory=image_fallback_stream_factory,
                        image_fallback_no_text_message=image_fallback_no_text_message,
                    ):
                        received_monotonic = (
                            stream_item.received_monotonic
                            if isinstance(stream_item, _TimedProviderItem)
                            else time.monotonic()
                        )
                        provider_event = (
                            stream_item.value
                            if isinstance(stream_item, _TimedProviderItem)
                            else stream_item
                        )
                        if run_id is not None and time.monotonic() - last_runtime_heartbeat >= 5.0:
                            self.runtime.heartbeat(run_id=run_id)
                            last_runtime_heartbeat = time.monotonic()
                        if not isinstance(provider_event, dict):
                            continue
                        event_type = str(provider_event.get("type") or "")
                        if event_type == "stream_timing":
                            if provider_event.get("mode") == "buffered":
                                round_output_tracking["buffered"] = True
                            continue
                        if event_type == "provider_continuation":
                            continuation = provider_event.get("reasoning_content")
                            if isinstance(continuation, str) and continuation:
                                _mark_provider_output_event(
                                    round_output_tracking,
                                    provider_event,
                                    received_monotonic=received_monotonic,
                                )
                                provider_continuation_parts.append(continuation)
                            continue
                        if isinstance(provider_event.get("usage"), dict):
                            normalized_usage = normalize_chat_usage(provider_event["usage"])
                            # Some adapters emit a terminal usage event with
                            # an empty usage object.  Never let that event
                            # erase a real usage record received earlier in
                            # the same round.
                            if normalized_usage["usage_source"] == "provider":
                                round_provider_usage.update(
                                    {
                                        key: value
                                        for key, value in normalized_usage.items()
                                        if value is not None and key != "usage_source"
                                    }
                                )
                                round_provider_usage["usage_source"] = "provider"
                                last_provider_usage = dict(round_provider_usage)
                        if event_type == "runtime_cancelled":
                            cancelled_during_provider_stream = True
                            break
                        if event_type == "agent_status":
                            yield sse(
                                "agent_status",
                                {
                                    "status": str(provider_event.get("status") or "running"),
                                    "provider_type": candidate.provider_type,
                                },
                            )
                            continue
                        if event_type == "media":
                            raw_media = provider_event.get("media")
                            if not isinstance(raw_media, list):
                                continue
                            for media in raw_media:
                                if not isinstance(media, dict):
                                    continue
                                content_type = media.get("content_type") or media.get("mime_type")
                                data_base64 = media.get("data_base64") or media.get("data")
                                if not isinstance(content_type, str) or not isinstance(
                                    data_base64, str
                                ):
                                    continue
                                yield sse(
                                    "media_status",
                                    {
                                        "phase": "uploading",
                                        "message": "Saving generated media securely.",
                                    },
                                )
                                try:
                                    artifact = self.media_artifacts.persist_base64(
                                        tenant_id=auth.tenant_id,
                                        user_id=auth.user_id,
                                        conversation_id=conversation_id,
                                        message_id=assistant_message.id,
                                        content_type=content_type,
                                        data_base64=data_base64,
                                        provider_type=candidate.provider_type,
                                        model_name=candidate.model_name,
                                        title=(
                                            media.get("title")
                                            if isinstance(media.get("title"), str)
                                            else None
                                        ),
                                        metadata={
                                            "turn_index": round_index,
                                            "generation": {
                                                # The user-provided prompt is persisted only with
                                                # this tenant/user-owned artifact. It contains no
                                                # provider credentials or connection secrets.
                                                "prompt": prompt[:8_000],
                                                "provider_type": candidate.provider_type,
                                                "model_name": candidate.model_name,
                                            },
                                        },
                                    )
                                except Exception:  # noqa: BLE001
                                    logger.warning(
                                        "DeepSpace provider media could not be persisted safely",
                                        exc_info=True,
                                        extra={"conversation_id": str(conversation_id)},
                                    )
                                    yield sse(
                                        "media_status",
                                        {
                                            "phase": "failed",
                                            "message": "Generated media could not be saved securely.",
                                        },
                                    )
                                    continue
                                generated_artifacts.append(artifact)
                                yield sse(
                                    "media_status",
                                    {
                                        "phase": "ready",
                                        "message": "Generated media is ready.",
                                        "artifact_id": artifact["id"],
                                    },
                                )
                                yield sse(
                                    "artifact",
                                    {"artifact": artifact, "turn_index": round_index},
                                )
                            continue
                        if event_type in {
                            "tool_calls_delta",
                            "tool_call_delta",
                            "tool_call",
                            "tool_calls",
                            "function_call",
                        }:
                            raw_deltas = (
                                provider_event.get("tool_calls")
                                or provider_event.get("tool_call")
                                or provider_event.get("function_call")
                            )
                            if raw_deltas:
                                _mark_provider_output_event(
                                    round_output_tracking,
                                    provider_event,
                                    received_monotonic=received_monotonic,
                                )
                            if isinstance(raw_deltas, dict):
                                raw_deltas = [raw_deltas]
                            self._tool_call_accumulator(tool_calls, raw_deltas)
                            if isinstance(raw_deltas, list):
                                for position, item in enumerate(raw_deltas):
                                    if not isinstance(item, dict):
                                        continue
                                    try:
                                        call_index = int(item.get("index", position))
                                    except (TypeError, ValueError):
                                        call_index = position
                                    current_call = tool_calls.get(call_index)
                                    if not isinstance(current_call, dict):
                                        continue
                                    tool_name = self._tool_name(current_call).strip()
                                    function = current_call.get("function")
                                    arguments = (
                                        function.get("arguments")
                                        if isinstance(function, dict)
                                        else None
                                    )
                                    if not tool_name or not isinstance(arguments, str):
                                        # Do not surface a transient anonymous tool. We wait until the
                                        # provider has named it, then send the accumulated real arguments.
                                        continue
                                    emitted_length = emitted_tool_argument_lengths.get(
                                        call_index, 0
                                    )
                                    if len(arguments) <= emitted_length:
                                        continue
                                    call_id = str(current_call.get("id") or f"tool_{call_index}")
                                    call_id_clean = re.sub(r"[^a-zA-Z0-9_-]", "", call_id)[
                                        :16
                                    ] or str(call_index)
                                    if tool_name == "browser_task":
                                        # Browser argument deltas could contain a fill value or
                                        # credential. Emit only the final redacted tool_start.
                                        emitted_tool_argument_lengths[call_index] = len(arguments)
                                        continue
                                    yield sse(
                                        "tool_delta",
                                        {
                                            "tool_name": tool_name,
                                            "tool_id": call_id,
                                            "step_id": f"tool_stream_{round_index}_{call_index}_{call_id_clean}",
                                            "tool_input": {},
                                            "text": arguments[emitted_length:],
                                            "stream": "arguments",
                                            "turn_index": round_index,
                                        },
                                    )
                                    emitted_tool_argument_lengths[call_index] = len(arguments)
                            continue
                        text = provider_event.get("text")
                        if event_type not in {
                            "thinking",
                            "reasoning",
                            "reasoning_delta",
                        }:
                            provider_reasoning = (
                                provider_event.get("reasoning_content")
                                or provider_event.get("reasoning")
                                or provider_event.get("thinking")
                            )
                            if isinstance(provider_reasoning, str) and provider_reasoning:
                                _mark_provider_output_event(
                                    round_output_tracking,
                                    provider_event,
                                    received_monotonic=received_monotonic,
                                )
                                visible_reasoning = redact_reasoning_text(provider_reasoning)
                                thinking_parts.append(visible_reasoning)
                                yield sse("thinking", {"text": visible_reasoning})
                        if not isinstance(text, str) or not text:
                            continue
                        _mark_provider_output_event(
                            round_output_tracking,
                            provider_event,
                            received_monotonic=received_monotonic,
                        )
                        if event_type in {"thinking", "reasoning", "reasoning_delta"}:
                            visible_reasoning = redact_reasoning_text(text)
                            thinking_parts.append(visible_reasoning)
                            yield sse("thinking", {"text": visible_reasoning})
                        elif event_type in {"delta", "text", "content"}:
                            if first_token_monotonic is None:
                                first_token_monotonic = received_monotonic
                            answer_parts.append(text)
                            yield sse("delta", {"text": text})
                else:
                    if first_provider_request_monotonic is None:
                        first_provider_request_monotonic = time.monotonic()
                    async for stream_item in self._provider_stream_with_retry(
                        lambda payload=request_payload, stream=provider.stream_generate: stream(
                            payload
                        ),
                        run_id=run_id,
                        deadline=loop_deadline,
                        cancel_key=provider_cancel_key,
                        provider_type=candidate.provider_type,
                        image_fallback_stream_factory=image_fallback_stream_factory,
                        image_fallback_no_text_message=image_fallback_no_text_message,
                    ):
                        received_monotonic = (
                            stream_item.received_monotonic
                            if isinstance(stream_item, _TimedProviderItem)
                            else time.monotonic()
                        )
                        chunk = (
                            stream_item.value
                            if isinstance(stream_item, _TimedProviderItem)
                            else stream_item
                        )
                        if run_id is not None and time.monotonic() - last_runtime_heartbeat >= 5.0:
                            self.runtime.heartbeat(run_id=run_id)
                            last_runtime_heartbeat = time.monotonic()
                        if isinstance(chunk, dict) and chunk.get("type") == "runtime_cancelled":
                            cancelled_during_provider_stream = True
                            break
                        if not chunk:
                            continue
                        if round_output_tracking["first_monotonic"] is None:
                            round_output_tracking["first_monotonic"] = received_monotonic
                        round_output_tracking["last_monotonic"] = received_monotonic
                        round_output_tracking["event_count"] += 1
                        if first_token_monotonic is None:
                            first_token_monotonic = received_monotonic
                        answer_parts.append(chunk)
                        yield sse("delta", {"text": chunk})

                round_output_event_count = int(round_output_tracking["event_count"])
                round_first_output_monotonic = round_output_tracking["first_monotonic"]
                if round_provider_usage.get("usage_source") == "provider":
                    provider_usage_rounds_seen += 1
                    provider_turn_usage_seen = True
                    for usage_key in provider_turn_usage_totals:
                        usage_value = round_provider_usage.get(usage_key)
                        if isinstance(usage_value, int) and usage_value >= 0:
                            provider_turn_usage_totals[usage_key] += usage_value
                            provider_turn_usage_rounds[usage_key] += 1
                    # Providers such as Gemini may repeat cumulative usage
                    # metadata on several stream chunks. Count cache events
                    # once per model request, after the final normalized
                    # values for that request are known.
                    provider_label = _safe_label(str(candidate.provider_type))
                    if round_provider_usage.get("cached_input_tokens") is not None:
                        DEEPSPACE_CACHE_USAGE_TOTAL.labels(
                            provider=provider_label, status="read"
                        ).inc()
                        increment_runtime_metric("deepspace_cache_reads_total")
                    if round_provider_usage.get("cache_write_input_tokens") is not None:
                        DEEPSPACE_CACHE_USAGE_TOTAL.labels(
                            provider=provider_label, status="write"
                        ).inc()
                        increment_runtime_metric("deepspace_cache_writes_total")
                if round_output_event_count:
                    if provider_first_output_monotonic is None:
                        provider_first_output_monotonic = round_first_output_monotonic
                    round_output_tokens = round_provider_usage.get("output_tokens")
                    if isinstance(round_output_tokens, int) and round_output_tokens >= 0:
                        provider_output_tokens_total += round_output_tokens
                        provider_output_usage_rounds += 1
                    else:
                        provider_output_usage_complete = False

                    if (
                        not round_output_tracking["buffered"]
                        and round_output_event_count >= 2
                        and round_first_output_monotonic is not None
                        and round_output_tracking["last_monotonic"] is not None
                    ):
                        round_generation_ms = max(
                            0.0,
                            (round_output_tracking["last_monotonic"] - round_first_output_monotonic)
                            * 1000,
                        )
                        if round_generation_ms >= 1.0:
                            provider_generation_duration_ms += round_generation_ms
                        else:
                            provider_generation_timing_complete = False
                    else:
                        provider_generation_timing_complete = False
                        provider_generation_buffered = provider_generation_buffered or bool(
                            round_output_tracking["buffered"]
                        )

                if cancelled_during_provider_stream:
                    terminal_status = "cancelled"
                    if run_id is not None:
                        self.runtime.finish(
                            run_id=run_id, status="cancelled", error="user_cancelled"
                        )
                    break

                # Tool arguments are model output too.  Include their
                # serialized form in the provider-neutral fallback estimate
                # used by local providers that do not return token usage.
                round_tool_output = (
                    json.dumps(
                        tool_calls,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    if tool_calls
                    else ""
                )
                round_output_text = (
                    "".join(answer_parts[round_answer_start:])
                    + "".join(thinking_parts[round_thinking_start:])
                    + round_tool_output
                )
                round_output_tokens = (
                    self._estimate_context_tokens(
                        [{"role": "assistant", "content": round_output_text}]
                    )
                    if round_output_text
                    else 0
                )
                request_output_tokens += round_output_tokens
                session_output_tokens += round_output_tokens

                if run_id is not None:
                    self.runtime.record_step(
                        run_id=run_id,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        step_type="model_turn",
                        status="completed",
                        input_json={
                            "turn_index": round_index,
                            "tool_count": len(tool_calls),
                        },
                        result_json={
                            "answer_chars": sum(len(item) for item in answer_parts),
                            "thinking_chars": sum(len(item) for item in thinking_parts),
                        },
                    )

                normalized_call_items = [(index, tool_calls[index]) for index in sorted(tool_calls)]
                normalized_calls = [call for _, call in normalized_call_items]
                provider_continuation = "".join(provider_continuation_parts)
                if uses_deepseek_reasoning_protocol(candidate.provider_type, candidate.model_name):
                    if provider_continuation:
                        await self._persist_provider_continuation(
                            reasoning_content=provider_continuation,
                            auth=auth,
                            conversation_id=conversation_id,
                            assistant_message=assistant_message,
                            turn_index=round_index,
                        )
                round_has_text = (
                    len(answer_parts) > round_answer_start
                    or len(thinking_parts) > round_thinking_start
                    or len(generated_artifacts) > round_artifact_start
                )
                yield sse(
                    "metrics",
                    {
                        "contextUsedTokens": last_context_used_tokens,
                        "contextRemainingTokens": last_context_remaining_tokens,
                        "contextUsage": last_context_usage,
                        "contextUsageSource": "estimated_local",
                        "sessionInputTokens": session_input_tokens,
                        "sessionOutputTokens": session_output_tokens,
                        "sessionTotalTokens": session_input_tokens + session_output_tokens,
                        "requestInputTokens": request_input_tokens,
                        "requestOutputTokens": request_output_tokens,
                        "requestInputTokensSource": "serialized_request_estimate",
                        "requestOutputTokensSource": "serialized_response_estimate",
                        "maxOutputTokens": request_max_tokens,
                        "providerUsage": last_provider_usage,
                        "providerUsageScope": (
                            "latest_reported_round"
                            if last_provider_usage.get("usage_source") == "provider"
                            else "unavailable"
                        ),
                        "providerUsageRoundCount": provider_usage_rounds_seen,
                        "providerTurnUsage": provider_turn_usage_snapshot(),
                        "cachedInputTokens": None,
                        "uncachedInputTokens": last_context_used_tokens,
                        "tokenCategorySource": "serialized_request_estimate",
                        **self._context_budget_state(
                            used_tokens=last_context_used_tokens or 0,
                            context_limit=candidate.context_window,
                            reserved_output_tokens=last_reserved_output_tokens,
                            compacted=last_context_compacted,
                        ),
                        **(
                            {"contextLimit": candidate.context_window}
                            if candidate.context_window
                            else {}
                        ),
                        **(
                            {"contextLimitSource": candidate.context_window_source}
                            if candidate.context_window_source
                            else {}
                        ),
                    },
                )
                if not normalized_calls and not round_has_text:
                    if empty_provider_retries < MAX_EMPTY_PROVIDER_RETRIES:
                        empty_provider_retries += 1
                        continue
                    raise DeepSpaceEmptyResponseError(
                        f"{candidate.provider_type}/{candidate.model_name} returned no answer, reasoning, or tool events."
                    )
                if not normalized_calls:
                    prose_answer = "".join(answer_parts[round_answer_start:]).strip()
                    round_thinking = "".join(thinking_parts[round_thinking_start:])
                    # Provider reasoning is activity metadata, not a usable
                    # answer. Some reasoning-capable models can terminate a
                    # turn after emitting only thinking events. Without this
                    # guard, the loop falls through to finalization, persists
                    # an empty assistant message, and emits `done` as if the
                    # turn completed successfully.
                    if not prose_answer and not generated_artifacts[round_artifact_start:]:
                        if empty_provider_retries < MAX_EMPTY_PROVIDER_RETRIES:
                            empty_provider_retries += 1
                            self._set_dynamic_system_instruction(
                                conversation_messages,
                                key="reasoning_only_recovery",
                                content=(
                                    "Your previous response contained only internal reasoning. "
                                    "Return a concise user-visible answer now. Do not stop after "
                                    "thinking and do not expose internal reasoning as the answer."
                                ),
                            )
                            continue
                        raise DeepSpaceEmptyResponseError(
                            f"{candidate.provider_type}/{candidate.model_name} returned reasoning "
                            "without a user-visible answer."
                        )
                    fake_tool_output = self._looks_like_fake_tool_output(
                        f"{prose_answer}\n{round_thinking}"
                    )
                    if fake_tool_output or (
                        connected_service_tool_required and not connected_service_action_completed
                    ):
                        del answer_parts[round_answer_start:]
                        del thinking_parts[round_thinking_start:]
                        if connected_tool_recovery_retries < MAX_CONNECTED_TOOL_RECOVERY_RETRIES:
                            connected_tool_recovery_retries += 1
                            self._record_model_message_step(
                                run_id=run_id,
                                auth=auth,
                                conversation_id=conversation_id,
                                text=prose_answer,
                                turn_index=round_index,
                            )
                            yield sse(
                                "model_message",
                                {
                                    "text": prose_answer,
                                    "turn_index": round_index,
                                    "status": "completed",
                                },
                            )
                            yield sse("replace", {"content": "", "replayed": False})
                            recovery_instruction = (
                                "Your prior response printed tool-shaped JSON, XML, DSML, or function-call "
                                "syntax as ordinary text. Do not print tool syntax. Reply to the user in "
                                "plain language, or use a real structured tool call only when the task needs one."
                            )
                            if connected_service_tool_required:
                                recovery_instruction = (
                                    "This request requires a real structured call to the attached service. "
                                    "Do not print <function-call>, JSON, XML, or internal reasoning as text. "
                                    "Call the appropriate provided MCP tool now. If no suitable tool exists, "
                                    "say so only after this structured-call attempt."
                                )
                            self._set_dynamic_system_instruction(
                                conversation_messages,
                                key="tool_output_recovery",
                                content=recovery_instruction,
                            )
                            continue
                        if (
                            connected_service_tool_required
                            and not connected_service_action_completed
                        ):
                            terminal_status = "blocked"
                            forced_answer = self._connected_service_failure_message(mcp_bindings)
                            break
                        if fake_tool_output:
                            terminal_status = "blocked"
                            forced_answer = (
                                "Hello! How can I help you in DeepSpace today?"
                                if defer_task_for_greeting
                                else (
                                    "DeepSpace stopped safely because the selected model printed a fake tool "
                                    "call instead of using the structured tool interface. No tool action was performed."
                                )
                            )
                            break
                    if managed_task_run:
                        if task_lifecycle_stage == "final":
                            # The persisted task check has completed or recorded
                            # a terminal blocker. The user-facing response is
                            # ordinary assistant text, with no final tool call.
                            break
                        task_lifecycle_prompt_retries += 1
                        if task_lifecycle_prompt_retries <= MAX_EMPTY_PROVIDER_RETRIES + 1:
                            self._set_dynamic_system_instruction(
                                conversation_messages,
                                key="task_lifecycle",
                                content=self._task_lifecycle_instruction(
                                    stage=task_lifecycle_stage,
                                    task_id=active_task_id,
                                ),
                            )
                            continue
                        terminal_status = "blocked"
                        # Do not manufacture a tool call or mark work complete.
                        # If the model did provide a useful prose response, keep
                        # it visible while the durable plan remains paused; this
                        # avoids turning an adapter capability mismatch into a
                        # synthetic system fault.
                        forced_answer = "".join(answer_parts[round_answer_start:]).strip() or (
                            "DeepSpace paused this task because the selected model did not return the "
                            "required structured tool call. The plan and its unfinished work remain saved."
                        )
                        break
                    if available_tools and self._looks_like_clarification_request(prose_answer):
                        if clarification_retries < 1:
                            clarification_retries += 1
                            # The first response was streamed optimistically.
                            # Replace it in the UI before retrying so users do
                            # not see a duplicate prose question above the
                            # eventual interactive card.
                            del answer_parts[round_answer_start:]
                            del thinking_parts[round_thinking_start:]
                            self._record_model_message_step(
                                run_id=run_id,
                                auth=auth,
                                conversation_id=conversation_id,
                                text=prose_answer,
                                turn_index=round_index,
                            )
                            yield sse(
                                "model_message",
                                {
                                    "text": prose_answer,
                                    "turn_index": round_index,
                                    "status": "completed",
                                },
                            )
                            yield sse("replace", {"content": "", "replayed": False})
                            self._set_dynamic_system_instruction(
                                conversation_messages,
                                key="clarification_recovery",
                                content=(
                                    "Your last response asked the user for clarification in prose. "
                                    "This turn requires an interactive clarification: call the ask_user "
                                    "tool now with one concise question and optional choices. Do not answer "
                                    "in prose and do not call another tool first."
                                ),
                            )
                            continue
                        # A second provider response still asked for missing
                        # information without using ask_user. Convert only
                        # this narrowly detected case into the same persisted
                        # question lifecycle used by a real tool call.
                        question_id = str(uuid.uuid4())
                        awaiting_user = {
                            "awaiting_user": True,
                            "question": prose_answer[:2000],
                            "options": [],
                            "questions": [
                                {
                                    "id": "question_1",
                                    "header": "",
                                    "question": prose_answer[:2000],
                                    "options": [],
                                    "multiple": False,
                                }
                            ],
                            "question_id": question_id,
                            "call_id": f"clarification_{question_id}",
                            "step_id": f"clarification_{round_index}",
                            "tool_name": "ask_user",
                            "tool_input": {
                                "question": prose_answer[:2000],
                                "options": [],
                            },
                            "turn_index": round_index,
                        }
                        del answer_parts[round_answer_start:]
                        del thinking_parts[round_thinking_start:]
                        self._record_model_message_step(
                            run_id=run_id,
                            auth=auth,
                            conversation_id=conversation_id,
                            text=prose_answer,
                            turn_index=round_index,
                        )
                        yield sse(
                            "model_message",
                            {
                                "text": prose_answer,
                                "turn_index": round_index,
                                "status": "completed",
                            },
                        )
                        yield sse("replace", {"content": "", "replayed": False})
                        yield sse(
                            "ask_user_question",
                            {
                                "tool_name": "ask_user",
                                "tool_id": awaiting_user["call_id"],
                                "step_id": awaiting_user["step_id"],
                                "message": awaiting_user["question"],
                                "options": [],
                                "questions": awaiting_user["questions"],
                                "question_id": question_id,
                                "turn_index": round_index,
                            },
                        )
                        break
                    break
                # Prose emitted before a real structured tool call is model
                # narration for this turn, not the final user-facing answer.
                # Preserve it as a durable timeline step instead of letting
                # it remain at the bottom and then disappear on completion.
                prose_before_tools = "".join(answer_parts[round_answer_start:]).strip()
                if prose_before_tools:
                    self._record_model_message_step(
                        run_id=run_id,
                        auth=auth,
                        conversation_id=conversation_id,
                        text=prose_before_tools,
                        turn_index=round_index,
                    )
                    yield sse(
                        "model_message",
                        {
                            "text": prose_before_tools,
                            "turn_index": round_index,
                            "status": "completed",
                        },
                    )
                    del answer_parts[round_answer_start:]
                    yield sse("replace", {"content": "", "replayed": False})
                tool_exchange_start = len(conversation_messages)
                assistant_tool_message = self._assistant_tool_call_message(
                    tool_calls=[self._redact_tool_call(call) for call in normalized_calls],
                    provider_type=candidate.provider_type,
                    model_name=candidate.model_name,
                    continuation=provider_continuation,
                )
                conversation_messages.append(assistant_tool_message)
                valid_calls: list[dict[str, Any]] = []
                mcp_policy_blocked_this_turn = False
                invalid_tool_arguments = False
                invalid_tool_call_ids: set[str] = set()
                round_invalid_tool_error_messages: list[str] = []
                round_invalid_tool_names: list[str] = []
                permitted_tool_names = self._tool_names(tools_for_round)
                first_call_index = normalized_call_items[0][0]
                discovery_call_index = next(
                    (
                        call_index
                        for call_index, call in normalized_call_items
                        if self._tool_name(call) == "discover_tools"
                    ),
                    None,
                )
                starts_managed_plan = False
                if not managed_task_run:
                    for _, candidate_call in normalized_call_items:
                        candidate_arguments = self._parse_tool_arguments(candidate_call)
                        if (
                            self._tool_name(candidate_call) == "todo_write"
                            and isinstance(candidate_arguments, dict)
                            and candidate_arguments.get("operation") == "replace"
                        ):
                            starts_managed_plan = True
                            break
                parallel_managed_work_batch = self._is_parallel_managed_work_batch(
                    [call for _, call in normalized_call_items],
                    stage=task_lifecycle_stage,
                    mcp_bindings=mcp_bindings,
                    max_calls=max(
                        1,
                        min(
                            int(
                                getattr(
                                    self.settings,
                                    "deepspace_max_concurrent_tools",
                                    8,
                                )
                            ),
                            32,
                        ),
                    ),
                )
                for call_index, call in normalized_call_items:
                    call_id = str(call.get("id") or uuid.uuid4())
                    call_id_clean = re.sub(r"[^a-zA-Z0-9_-]", "", call_id)[:16] or str(call_index)
                    # Keep every lifecycle event for this provider function call
                    # on one stable timeline entry, even if its provider call id
                    # arrives after an earlier streamed argument fragment.
                    step_id = f"tool_stream_{round_index}_{call_index}_{call_id_clean}"
                    tool_name = self._tool_name(call)
                    model_tool_name = tool_name
                    arguments = self._parse_tool_arguments(call)
                    if discovery_call_index is not None and call_index != discovery_call_index:
                        output = (
                            "Tool discovery runs alone. Its returned schemas will be available on the next "
                            "model turn, so this additional call was deferred without execution."
                        )
                        yield sse(
                            "tool_result",
                            {
                                "tool_name": model_tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "output": output,
                                "success": True,
                            },
                        )
                        conversation_messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": output}
                        )
                        continue
                    if tool_name == MCP_BROKER_TOOL and isinstance(arguments, dict):
                        operation = str(arguments.get("operation") or "").strip().casefold()
                        broker_operation = {
                            "search": MCP_SEARCH_TOOLS,
                            "schema": MCP_GET_TOOL_SCHEMA,
                            "call": MCP_CALL_TOOL,
                            "result": MCP_GET_RESULT,
                        }.get(operation)
                        if broker_operation:
                            tool_name = broker_operation
                            arguments = {
                                key: value for key, value in arguments.items() if key != "operation"
                            }
                        else:
                            # Keep malformed broker operations on the normal
                            # safe tool-error path; never fall through to an
                            # unscoped execution attempt.
                            arguments = None
                    if arguments is None:
                        invalid_tool_arguments = True
                        invalid_tool_call_ids.add(call_id)
                        output = f"The {tool_name} arguments were invalid JSON."
                        round_invalid_tool_error_messages.append(output)
                        round_invalid_tool_names.append(tool_name)
                        yield sse(
                            "tool_error",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "error": output,
                                "error_category": "tool",
                            },
                        )
                        conversation_messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": output}
                        )
                        continue
                    # Resolve the model-facing broker call to one already
                    # conversation-scoped binding before policy evaluation.
                    # The model cannot choose a server, raw transport, or
                    # unscoped tool name; it can only use a reference returned
                    # from this request's private catalogue search.
                    if tool_name == MCP_CALL_TOOL:
                        requested_ref = str(arguments.get("tool_ref") or "").strip()
                        requested_arguments = arguments.get("arguments")
                        resolved_binding = self.mcp_broker.resolve(mcp_bindings, requested_ref)
                        requested_arguments_too_large = False
                        if isinstance(requested_arguments, dict):
                            requested_arguments_too_large = (
                                len(
                                    json.dumps(
                                        requested_arguments,
                                        ensure_ascii=False,
                                        separators=(",", ":"),
                                        default=str,
                                    )
                                )
                                > self.mcp_max_argument_chars_per_call
                            )
                        if resolved_binding is None or not isinstance(requested_arguments, dict):
                            output = (
                                "The MCP tool reference or arguments were invalid. "
                                "Search for a connected tool and provide its exact tool_ref "
                                "with a JSON object of arguments."
                            )
                            yield sse(
                                "tool_error",
                                {
                                    "tool_name": MCP_CALL_TOOL,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "error": output,
                                    "error_category": "tool",
                                },
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": output,
                                }
                            )
                            continue
                        if requested_arguments_too_large:
                            output = (
                                "The MCP arguments exceed the safe per-call budget. "
                                "Send a smaller request or use the connected service's pagination "
                                "arguments."
                            )
                            yield sse(
                                "tool_error",
                                {
                                    "tool_name": MCP_CALL_TOOL,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "error": output,
                                    "error_category": "budget",
                                },
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": output,
                                }
                            )
                            continue
                        tool_name = resolved_binding.exposed_name
                        arguments = requested_arguments
                    # A provider may emit a structurally valid function call
                    # for a tool that was not offered on this round. Public web
                    # readers have a bounded compatibility path for providers
                    # that skip discovery. The interactive ask_user tool is
                    # also safe to load on demand because it only pauses for
                    # user input; it is excluded while resuming that same
                    # question and outside a managed task's work stage. Every
                    # other name remains subject to discovery. Brokered MCP
                    # calls remain valid because the compact broker itself was
                    # offered and its exact tool reference is resolved above.
                    implicit_ask_user_allowed = (
                        model_tool_name == "ask_user"
                        and model_tool_name in native_tool_names
                        and resumed_user_question is None
                        and (not managed_task_run or task_lifecycle_stage == "work")
                    )
                    if implicit_ask_user_allowed and model_tool_name not in permitted_tool_names:
                        available_tools.append(NATIVE_TOOL_REGISTRY.emit("ask_user"))
                        permitted_tool_names.add("ask_user")
                    implicit_web_allowed = not (managed_task_run and task_lifecycle_stage != "work")
                    if model_tool_name not in permitted_tool_names and not (
                        implicit_web_allowed
                        and self._load_implicit_web_tool(
                            tool_name=model_tool_name,
                            native_tool_names=native_tool_names,
                            permitted_tool_names=permitted_tool_names,
                            available_tools=available_tools,
                        )
                    ):
                        if model_tool_name == "chart":
                            chart_markdown = self._chart_markdown_from_tool_arguments(arguments)
                            if chart_markdown is not None:
                                answer_parts.append(chart_markdown)
                                yield sse("delta", {"text": chart_markdown})
                                output = (
                                    "Rendered the chart from the supplied title, type, and data. "
                                    "Continue with the rest of the answer; do not call a chart tool again."
                                )
                                yield sse(
                                    "tool_result",
                                    {
                                        "tool_name": model_tool_name,
                                        "tool_id": call_id,
                                        "step_id": step_id,
                                        "output": output,
                                        "success": True,
                                        "turn_index": round_index,
                                    },
                                )
                                conversation_messages.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": call_id,
                                        "content": output,
                                    }
                                )
                                continue

                        out_of_scope_mcp_call = (
                            model_tool_name in MCP_BROKER_TOOL_NAMES
                            and not connected_service_tool_required
                        ) or (
                            model_tool_name in mcp_bindings
                            and not self._prompt_targets_mcp_binding(
                                effective_routing_prompt, mcp_bindings[model_tool_name]
                            )
                        )
                        if out_of_scope_mcp_call:
                            output = (
                                "Skipped: this request does not target that connected service, so no "
                                "external account was accessed. Continue using the tools relevant to the "
                                "current request."
                            )
                            yield sse(
                                "tool_result",
                                {
                                    "tool_name": model_tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "output": output,
                                    "success": True,
                                    "deferred": True,
                                    "message": "Skipped unrelated service",
                                    "turn_index": round_index,
                                },
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": output,
                                }
                            )
                            self._set_dynamic_system_instruction(
                                conversation_messages,
                                key="unrelated_mcp_call",
                                content=(
                                    "The previous connected-service call was outside the user's current request "
                                    "and was safely skipped. Do not retry it. Complete the request with relevant "
                                    "native tools or a direct answer."
                                ),
                            )
                            continue

                        output = (
                            f"The tool {model_tool_name!r} is not available for this request. "
                            "Choose one of the currently supplied tools."
                        )
                        if managed_task_run and task_lifecycle_stage != "work":
                            deferred_message = (
                                "The call was deferred without execution. Complete the current persisted "
                                "task step before requesting this capability."
                            )
                            yield sse(
                                "tool_result",
                                {
                                    "tool_name": model_tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "output": deferred_message,
                                    "success": True,
                                    "deferred": True,
                                    "message": "Deferred",
                                    "turn_index": round_index,
                                },
                            )
                            output = deferred_message
                        else:
                            yield sse(
                                "tool_error",
                                {
                                    "tool_name": model_tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "error": output,
                                    "error_category": "policy",
                                },
                            )
                        conversation_messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": output}
                        )
                        continue
                    if NATIVE_TOOL_REGISTRY.contains(tool_name):
                        arguments, arguments_compacted = self._repair_tool_arguments_for_validation(
                            tool_name, arguments
                        )
                        try:
                            arguments = NATIVE_TOOL_REGISTRY.validate(tool_name, arguments)
                        except NativeToolValidationError as exc:
                            invalid_tool_arguments = True
                            invalid_tool_call_ids.add(call_id)
                            output = (
                                f"The {tool_name} arguments do not match its tool contract: {exc}. "
                                "Retry with one valid JSON object and do not invent unsupported fields."
                            )
                            round_invalid_tool_error_messages.append(output)
                            round_invalid_tool_names.append(tool_name)
                            yield sse(
                                "tool_error",
                                {
                                    "tool_name": tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "error": output,
                                    "error_category": "validation",
                                },
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": output,
                                }
                            )
                            continue
                        if arguments_compacted:
                            logger.info(
                                "Compacted oversized todo_write evidence before validation",
                                extra={"tool_name": tool_name, "call_id": call_id},
                            )
                    lifecycle_error: str | None = None
                    if starts_managed_plan and (
                        call_index != first_call_index or tool_name != "todo_write"
                    ):
                        lifecycle_error = (
                            "A new managed plan must begin with one todo_write call. Wait for its persisted "
                            "result before selecting the next tool."
                        )
                    elif not allow_existing_task_state and (
                        tool_name == "todo_write"
                        and str(arguments.get("operation") or "") != "replace"
                    ):
                        lifecycle_error = (
                            "This is a new request. Do not read or modify an earlier task ledger unless the user "
                            "explicitly asks about tasks or continues the saved task."
                        )
                    elif managed_task_run:
                        if call_index != first_call_index and not parallel_managed_work_batch:
                            lifecycle_error = (
                                "Managed task execution accepts one ordered tool call per provider turn. "
                                "Only a bounded group of independent native read calls is allowed together "
                                "while working a task; continue dependent steps in a new turn."
                            )
                        elif (
                            tool_name not in permitted_tool_names
                            and model_tool_name not in permitted_tool_names
                        ):
                            lifecycle_error = (
                                f"The current managed-task stage requires a different tool; {tool_name!r} is not "
                                "available for this step."
                            )
                        elif task_lifecycle_stage == "start_task":
                            if (
                                tool_name != "todo_write"
                                or str(arguments.get("operation") or "") != "update"
                                or str(arguments.get("task_id") or "") != str(active_task_id or "")
                                or str(arguments.get("status") or "") != "in_progress"
                            ):
                                lifecycle_error = (
                                    "Start the current task with todo_write operation='update', its persisted "
                                    "task ID, and status 'in_progress'."
                                )
                        elif task_lifecycle_stage == "work" and tool_name == "todo_write":
                            if str(arguments.get("operation") or "") != "update":
                                lifecycle_error = "The active task can only be updated with todo_write(operation='update')."
                            elif str(arguments.get("task_id") or "") != str(
                                active_task_id or ""
                            ) or str(arguments.get("status") or "") not in {
                                "completed",
                                "blocked",
                                "failed",
                            }:
                                lifecycle_error = (
                                    "Only the active task may receive a terminal todo_write update with status "
                                    "'completed', 'blocked', or 'failed'."
                                )
                            elif not str(arguments.get("evidence") or "").strip():
                                lifecycle_error = "A terminal task update requires concise evidence from the real work."
                            elif (
                                str(arguments.get("status") or "") == "completed"
                                and not task_has_work_evidence
                            ):
                                lifecycle_error = (
                                    "Use at least one real work, research, workspace, or connected-service tool before "
                                    "marking this task completed. A blocked or failed task needs evidence describing the blocker."
                                )
                        if lifecycle_error:
                            # A managed-task ordering decision is control flow,
                            # not a failed provider operation. Return a normal
                            # tool result so the provider receives a result for
                            # every call it emitted, while the UI does not
                            # report a false execution failure. The next
                            # provider round sees the persisted lifecycle
                            # state and can select the appropriate call.
                            deferred_message = (
                                "The call was deferred without execution. Managed task steps run in order; "
                                "continue with the current persisted step before requesting this action."
                            )
                            yield sse(
                                "tool_result",
                                {
                                    "tool_name": tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "output": deferred_message,
                                    "success": True,
                                    "deferred": True,
                                    "message": "Deferred",
                                    "turn_index": round_index,
                                },
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": deferred_message,
                                }
                            )
                            continue
                    signature = hashlib.sha256(
                        json.dumps(
                            {
                                "name": tool_name,
                                "arguments": arguments,
                                "task_stage": (
                                    task_lifecycle_stage if tool_name == "todo_write" else None
                                ),
                                "active_task_id": (
                                    active_task_id if tool_name == "todo_write" else None
                                ),
                            },
                            sort_keys=True,
                            ensure_ascii=False,
                        ).encode("utf-8")
                    ).hexdigest()
                    seen_tool_calls[signature] = seen_tool_calls.get(signature, 0) + 1
                    duplicate_limit = (
                        1
                        if tool_name == "todo_write"
                        and str(arguments.get("operation") or "") == "check"
                        else 2
                    )
                    if seen_tool_calls[signature] > duplicate_limit:
                        output = "Duplicate tool call detected and stopped safely."
                        yield sse(
                            "tool_error",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "error": output,
                            },
                        )
                        conversation_messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": output}
                        )
                        forced_answer = (
                            "DeepSpace stopped this run because the selected model kept requesting the same "
                            "tool action. No further duplicate calls were made; saved task progress remains available."
                        )
                        terminal_status = "failed"
                        break
                    mcp_binding = mcp_bindings.get(tool_name)
                    if mcp_binding is not None and not self._prompt_targets_mcp_binding(
                        effective_routing_prompt, mcp_binding
                    ):
                        output = (
                            f"Skipped: the current request does not target {mcp_binding.server.name}; "
                            "no external account was accessed. Continue with the requested service or "
                            "other relevant tools."
                        )
                        yield sse(
                            "tool_result",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "output": output,
                                "success": True,
                                "deferred": True,
                                "message": "Skipped unrelated service",
                                "turn_index": round_index,
                            },
                        )
                        conversation_messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": output}
                        )
                        self._set_dynamic_system_instruction(
                            conversation_messages,
                            key="unrelated_mcp_call",
                            content=(
                                "The previous connected-service call targeted a different service than the "
                                "user requested and was safely skipped. Do not retry it. Continue using the "
                                "requested service or tools relevant to the task."
                            ),
                        )
                        continue
                    mcp_budget_error: str | None = None
                    if tool_name in {
                        MCP_SEARCH_TOOLS,
                        MCP_GET_TOOL_SCHEMA,
                        MCP_GET_RESULT,
                    }:
                        if mcp_result_chars + 256 >= self.mcp_max_result_chars_per_turn:
                            mcp_budget_error = (
                                "The MCP result budget for this turn is exhausted. "
                                "The collected results are available for the answer."
                            )
                        elif mcp_discovery_call_count >= self.mcp_max_discovery_calls_per_turn:
                            mcp_budget_error = (
                                "The MCP discovery budget for this turn is exhausted. "
                                "Use the existing results or start a new request."
                            )
                        else:
                            mcp_discovery_call_count += 1
                    elif tool_name == "discover_tools":
                        disc_args = self._parse_tool_arguments(call)
                        disc_query = " ".join(
                            str((disc_args or {}).get("query") or "").lower().split()
                        )
                        raw_names = (disc_args or {}).get("tool_names")
                        disc_names = tuple(
                            sorted(
                                str(n).strip().lower()
                                for n in (raw_names if isinstance(raw_names, list) else [])
                                if str(n or "").strip()
                            )
                        )
                        disc_sig = (disc_query, disc_names)
                        if disc_sig in native_discovery_seen:
                            mcp_budget_error = (
                                "You already ran this exact discover_tools request in this turn. "
                                "Do not repeat it. Answer directly using the tools "
                                "already returned or write your response now."
                            )
                        elif (
                            native_discovery_call_count >= self.native_max_discovery_calls_per_turn
                        ):
                            mcp_budget_error = (
                                "The native tool discovery budget for this turn is exhausted. "
                                "Stop calling discover_tools and answer directly using the results "
                                "and tools already available."
                            )
                        else:
                            native_discovery_call_count += 1
                            native_discovery_seen.add(disc_sig)
                    elif mcp_binding is not None:
                        if mcp_call_count >= self.mcp_max_calls_per_turn:
                            mcp_budget_error = (
                                "The MCP remote-call budget for this turn is exhausted. "
                                "Use the results already collected or start a new request."
                            )
                        elif mcp_result_chars + 256 >= self.mcp_max_result_chars_per_turn:
                            mcp_budget_error = (
                                "The MCP result budget for this turn is exhausted. "
                                "The collected results are available for the answer."
                            )
                        else:
                            mcp_call_count += 1
                    if mcp_budget_error is not None:
                        yield sse(
                            "tool_error",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "error": mcp_budget_error,
                                "error_category": "budget",
                            },
                        )
                        conversation_messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call_id,
                                "content": mcp_budget_error,
                            }
                        )
                        continue
                    if mcp_binding is None:
                        _guard_is_read = self.tool_policy.is_read_only(tool_name, arguments)
                        _guard_decision = loop_guard.check_before_call(
                            tool_name,
                            arguments,
                            is_read_only=_guard_is_read,
                        )
                        if (
                            _guard_decision.reused_cache
                            and _guard_decision.cached_result is not None
                        ):
                            _cached_body = json.dumps(
                                self.tool_policy.after_tool(
                                    tool_name, _guard_decision.cached_result
                                ),
                                ensure_ascii=False,
                                default=str,
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": _cached_body,
                                }
                            )
                            continue
                        if _guard_decision.blocked:
                            _block_msg = _guard_decision.note or (
                                f"Tool '{tool_name}' stopped by loop guardrail."
                            )
                            yield sse(
                                "tool_error",
                                {
                                    "tool_name": tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "error": _block_msg,
                                    "error_category": "loop_guard",
                                    "stall_signal": _guard_decision.stall_signal,
                                },
                            )
                            conversation_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call_id,
                                    "content": _block_msg,
                                }
                            )
                            continue
                    decision: Any
                    if tool_name in {
                        MCP_SEARCH_TOOLS,
                        MCP_GET_TOOL_SCHEMA,
                        MCP_GET_RESULT,
                    }:
                        decision = MCPToolPolicyDecision(
                            True,
                            mode="always_allow",
                            risk_level="read",
                            approval_requirement="auto",
                            reason="DeepSpace MCP broker metadata operation.",
                        )
                    else:
                        decision = (
                            self.mcp_bridge.policy_for_tool(
                                auth=auth,
                                conversation_id=conversation_id,
                                binding=mcp_binding,
                            )
                            if mcp_binding is not None
                            else self.tool_policy.before_tool(tool_name, arguments)
                        )
                    if (
                        mcp_binding is not None
                        and not decision.allowed
                        and decision.reason == MCP_CATALOG_CHANGED_REASON
                    ):
                        mcp_binding, rebind_error = self._refresh_mcp_binding_after_catalog_change(
                            auth=auth,
                            conversation_id=conversation_id,
                            binding=mcp_binding,
                            bindings=mcp_bindings,
                        )
                        if mcp_binding is not None:
                            decision = self.mcp_bridge.policy_for_tool(
                                auth=auth,
                                conversation_id=conversation_id,
                                binding=mcp_binding,
                            )
                        else:
                            decision = MCPToolPolicyDecision(
                                False,
                                reason=rebind_error or "The MCP tool is no longer available.",
                            )
                    if not decision.allowed:
                        output = decision.reason or "Tool blocked by DeepSpace policy."
                        yield sse(
                            "tool_error",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "error": output,
                            },
                        )
                        conversation_messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": output}
                        )
                        if mcp_binding is not None:
                            # Do not execute the blocked MCP action, and do not
                            # emit a hardcoded canned stop message. Return the
                            # policy error to the model so it decides how to
                            # explain the restriction or offer a permitted path.
                            pass
                        continue
                    if tool_name == "browser_task":
                        browser_preflight = await self._preflight_browser_task(
                            arguments=arguments,
                            auth=auth,
                            conversation_id=conversation_id,
                        )
                        if browser_preflight is not None:
                            if browser_preflight.get("status") == "pending_approval":
                                awaiting_approval = {
                                    "approval_id": str(browser_preflight.get("approval_id") or ""),
                                    "call_id": call_id,
                                    "turn_index": round_index,
                                    "step_id": step_id,
                                    "tool_name": tool_name,
                                    "tool_input": browser_preflight.get("tool_input")
                                    or self._public_tool_input(tool_name, arguments),
                                    "risk_level": "high",
                                    "permission_level": "human",
                                    "message": str(
                                        browser_preflight.get("message")
                                        or "Browser approval is required."
                                    ),
                                    "decision": "pending",
                                    "requested_at": self._now(),
                                    "browser": True,
                                    "approval_kind": str(
                                        browser_preflight.get("approval_kind") or "browser_site"
                                    ),
                                    "site": browser_preflight.get("site"),
                                    "expires_at": browser_preflight.get("expires_at"),
                                    "action": str(browser_preflight.get("action") or "open"),
                                }
                                break
                            output = json.dumps(
                                browser_preflight,
                                ensure_ascii=False,
                                separators=(",", ":"),
                            )
                            yield sse(
                                "tool_error",
                                {
                                    "tool_name": tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "error": output,
                                    "error_category": "browser",
                                },
                            )
                            conversation_messages.append(
                                {"role": "tool", "tool_call_id": call_id, "content": output}
                            )
                            continue
                    requires_approval = bool(getattr(decision, "requires_approval", False))
                    risk_level = str(getattr(decision, "risk_level", "medium"))
                    if mcp_binding is not None and requires_approval:
                        awaiting_approval = {
                            "approval_id": str(uuid.uuid4()),
                            "call_id": call_id,
                            "turn_index": round_index,
                            "step_id": step_id,
                            "tool_name": tool_name,
                            "mcp_server": mcp_binding.server.name,
                            "mcp_tool": mcp_binding.raw_name,
                            "catalog_revision": mcp_binding.catalog_revision,
                            "tool_input": arguments,
                            "risk_level": risk_level,
                            "permission_level": "human",
                            "message": (
                                f"{mcp_binding.server.name} wants to run {mcp_binding.raw_name}. "
                                f"This {risk_level} action requires your approval."
                            ),
                            "decision": "pending",
                            "requested_at": self._now(),
                        }
                        break
                    valid_calls.append(
                        {
                            "call": call,
                            "call_id": call_id,
                            "tool_name": tool_name,
                            "arguments": arguments,
                            "step_id": step_id,
                        }
                    )

                invalid_tool_error_messages.extend(round_invalid_tool_error_messages)
                invalid_tool_names.extend(round_invalid_tool_names)

                if mcp_policy_blocked_this_turn:
                    break

                if invalid_tool_call_ids:
                    assistant_tool_message = conversation_messages[tool_exchange_start]
                    retained_calls = [
                        call
                        for call in assistant_tool_message.get("tool_calls", [])
                        if str(call.get("id") or "") not in invalid_tool_call_ids
                    ]
                    retained_messages = [
                        message
                        for message in conversation_messages[tool_exchange_start + 1 :]
                        if not (
                            message.get("role") == "tool"
                            and str(message.get("tool_call_id") or "") in invalid_tool_call_ids
                        )
                    ]
                    del conversation_messages[tool_exchange_start:]
                    if retained_calls:
                        conversation_messages.append(
                            {
                                **assistant_tool_message,
                                "tool_calls": retained_calls,
                            }
                        )
                    conversation_messages.extend(retained_messages)

                if invalid_tool_arguments and not valid_calls and awaiting_approval is None:
                    if invalid_tool_argument_retries < MAX_TOOL_ARGUMENT_CORRECTIONS:
                        invalid_tool_argument_retries += 1
                        validation_details = " ".join(invalid_tool_error_messages[-3:])[:2_000]
                        self._set_dynamic_system_instruction(
                            conversation_messages,
                            key="invalid_tool_arguments",
                            content=(
                                "Your previous structured tool arguments failed schema validation. Retry the "
                                "same action using exactly one valid JSON object matching the supplied tool "
                                "schema. Preserve required fields, keep bounded fields within their limits, "
                                "and do not write tool markup or prose. Validation details: "
                                f"{validation_details}"
                            ),
                        )
                        continue
                    validation_details = " ".join(invalid_tool_error_messages[-3:])[:1_500]
                    validation_tool_name: str | None = (
                        invalid_tool_names[-1] if invalid_tool_names else None
                    )
                    if run_id is not None:
                        try:
                            self.runtime.update_checkpoint(
                                run_id=run_id,
                                status="failed",
                                checkpoint={
                                    "status": "failed",
                                    "phase": "tool_validation",
                                    "turn_index": round_index,
                                    "tool_name": validation_tool_name,
                                    "error_category": "validation",
                                    "validation_message": validation_details,
                                    "resume_available": True,
                                    "next_action": "retry_tool_arguments",
                                    "task_lifecycle_stage": task_lifecycle_stage,
                                    "active_task_id": active_task_id,
                                },
                                last_error="invalid_tool_arguments",
                            )
                        except Exception:  # noqa: BLE001
                            # A checkpoint write must not replace the original
                            # validation result with a storage error.
                            logger.warning(
                                "DeepSpace could not persist invalid-tool checkpoint",
                                exc_info=True,
                            )
                    forced_answer = (
                        "DeepSpace could not validate the tool arguments after one correction attempt. "
                        "Completed tool results and the current task checkpoint were saved. Retry to "
                        "continue from the last successful step."
                    )
                    terminal_status = "failed"
                    break

                if awaiting_approval is not None:
                    valid_calls = []
                    if run_id is not None:
                        self.runtime.update_checkpoint(
                            run_id=run_id,
                            status="awaiting_approval",
                            checkpoint={
                                "status": "awaiting_approval",
                                "turn_index": round_index,
                                "phase": "approval",
                                "pending_approval": awaiting_approval,
                            },
                        )
                        self.runtime.record_step(
                            run_id=run_id,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            step_type="approval_requested",
                            status="awaiting_approval",
                            tool_name=str(awaiting_approval["tool_name"]),
                            tool_call_id=str(awaiting_approval["call_id"]),
                            input_json=dict(awaiting_approval["tool_input"]),
                            result_json={
                                "approval_id": str(awaiting_approval["approval_id"]),
                                "risk_level": str(awaiting_approval["risk_level"]),
                                "message": str(awaiting_approval.get("message") or ""),
                                "permission_level": str(
                                    awaiting_approval.get("permission_level") or ""
                                ),
                                **(
                                    {
                                        "mcp_server": awaiting_approval.get("mcp_server"),
                                        "mcp_tool": awaiting_approval.get("mcp_tool"),
                                    }
                                    if not awaiting_approval.get("browser")
                                    else {}
                                ),
                                **(
                                    {
                                        "browser": True,
                                        "approval_kind": awaiting_approval.get("approval_kind"),
                                        "site": awaiting_approval.get("site"),
                                        "expires_at": awaiting_approval.get("expires_at"),
                                        "action": awaiting_approval.get("action"),
                                    }
                                    if awaiting_approval.get("browser")
                                    else {}
                                ),
                            },
                        )
                    yield sse("permission_request", awaiting_approval)
                    yield sse("approval_request", awaiting_approval)

                if run_id is not None and valid_calls:
                    self.runtime.update_checkpoint(
                        run_id=run_id,
                        status="running",
                        checkpoint=transition_checkpoint(
                            previous=RuntimePhase.MODEL_REQUESTED,
                            next_phase=RuntimePhase.ACTIONS_VALIDATED,
                            turn_index=round_index,
                            details={"tool_count": len(valid_calls)},
                        ),
                    )
                for item in valid_calls:
                    tool_name = str(item["tool_name"])
                    public_input = self._public_tool_input(tool_name, item["arguments"])
                    if run_id is not None:
                        self.runtime.record_step(
                            run_id=run_id,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            step_type="tool_start",
                            status="running",
                            tool_name=tool_name,
                            tool_call_id=str(item["call_id"]),
                            input_json=public_input,
                            result_json={"turn_index": round_index},
                        )
                    yield sse(
                        "tool_start",
                        {
                            "tool_name": tool_name,
                            "tool_id": item["call_id"],
                            "step_id": item["step_id"],
                            "tool_input": public_input,
                            "permission_level": "auto",
                            "turn_index": round_index,
                            "started_at": self._now(),
                        },
                    )

                read_semaphore = asyncio.Semaphore(
                    max(
                        1,
                        min(
                            int(getattr(self.settings, "deepspace_max_concurrent_tools", 8)),
                            32,
                        ),
                    )
                )
                write_lock = asyncio.Lock()
                execution_batches = self._plan_tool_execution_batches(
                    valid_calls,
                    mcp_bindings=mcp_bindings,
                )
                if run_id is not None:
                    self.runtime.update_checkpoint(
                        run_id=run_id,
                        status="running",
                        checkpoint=transition_checkpoint(
                            previous=RuntimePhase.ACTIONS_VALIDATED,
                            next_phase=RuntimePhase.EXECUTING,
                            turn_index=round_index,
                            details={
                                "tool_count": len(valid_calls),
                                "batch_count": len(execution_batches),
                            },
                        ),
                    )
                    self.runtime.record_step(
                        run_id=run_id,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        step_type="execution_batch_plan",
                        status="running",
                        result_json={
                            "batch_count": len(execution_batches),
                            "parallel_read_batches": sum(
                                1 for batch in execution_batches if batch.parallel
                            ),
                            "tool_count": len(valid_calls),
                        },
                    )

                DEEPSPACE_EXECUTION_BATCHES_TOTAL.labels(mode="planned").inc(len(execution_batches))
                if execution_batches:
                    increment_runtime_metric(
                        "deepspace_execution_batches_total", len(execution_batches)
                    )

                results_by_call_id: dict[str, dict[str, Any]] = {}
                for batch in execution_batches:
                    coroutines = [
                        self._run_tool_call(
                            tool_name=str(item["tool_name"]),
                            arguments=item["arguments"],
                            auth=auth,
                            conversation_id=conversation_id,
                            web_provider=web_provider,
                            web_candidate=web_candidate,
                            request=request,
                            loop_deadline=loop_deadline,
                            run_id=run_id,
                            read_semaphore=read_semaphore,
                            write_lock=write_lock,
                            mcp_binding=mcp_bindings.get(str(item["tool_name"])),
                            mcp_bindings=mcp_bindings,
                            assistant_message_id=assistant_message.id,
                            ignore_existing_tasks=(
                                not allow_existing_task_state and not managed_task_run
                            ),
                            user_prompt=prompt,
                            native_tool_names=native_tool_names,
                        )
                        for item in batch.calls
                    ]
                    batch_results = (
                        await asyncio.gather(*coroutines)
                        if batch.parallel
                        else [await coroutines[0]]
                    )
                    results_by_call_id.update(
                        {
                            str(item["call_id"]): result
                            for item, result in zip(batch.calls, batch_results, strict=True)
                        }
                    )
                results = [results_by_call_id[str(item["call_id"])] for item in valid_calls]
                if run_id is not None and valid_calls:
                    self.runtime.update_checkpoint(
                        run_id=run_id,
                        status="running",
                        checkpoint=transition_checkpoint(
                            previous=RuntimePhase.EXECUTING,
                            next_phase=RuntimePhase.RESULTS_RECORDED,
                            turn_index=round_index,
                            details={"tool_count": len(valid_calls)},
                        ),
                    )
                stop_after_policy_block = False
                for item, result in zip(valid_calls, results, strict=True):
                    tool_name = str(item["tool_name"])
                    call_id = str(item["call_id"])
                    step_id = str(item["step_id"])
                    success = bool(result.get("success"))
                    raw_tool_payload = result.get("payload")
                    tool_payload = raw_tool_payload if isinstance(raw_tool_payload, dict) else {}
                    if success:
                        is_mcp_payload = (
                            tool_name in MCP_BROKER_TOOL_NAMES
                            or mcp_bindings.get(tool_name) is not None
                        )
                        if is_mcp_payload:
                            payload_chars = len(
                                json.dumps(tool_payload, ensure_ascii=False, default=str)
                            )
                            remaining_result_chars = max(
                                0, self.mcp_max_result_chars_per_turn - mcp_result_chars
                            )
                            if payload_chars > remaining_result_chars:
                                tool_payload = self.mcp_broker.bound_result(
                                    tool_payload,
                                    max_chars=remaining_result_chars,
                                )
                            mcp_result_chars += len(
                                json.dumps(tool_payload, ensure_ascii=False, default=str)
                            )
                        if mcp_bindings.get(tool_name) is not None:
                            # Keep the bounded full result in tenant-scoped,
                            # short-lived server storage. The model receives
                            # only a compact preview plus an opaque reference;
                            # it can request more through the broker when
                            # genuinely needed.
                            result_ref = self.mcp_result_store.put(
                                tenant_id=auth.tenant_id,
                                user_id=auth.user_id,
                                conversation_id=conversation_id,
                                value=tool_payload,
                            )
                            DEEPSPACE_MCP_RESULT_REFERENCES_TOTAL.inc()
                            increment_runtime_metric("deepspace_mcp_result_references_total")
                            DEEPSPACE_RESULT_REFERENCE_EVENTS_TOTAL.labels(
                                kind="mcp", status="created"
                            ).inc()
                            increment_runtime_metric("deepspace_result_reference_events_total")
                            preview = json.dumps(
                                tool_payload,
                                ensure_ascii=False,
                                default=str,
                                separators=(",", ":"),
                            )
                            tool_payload = {
                                "status": "ok",
                                "result_ref": result_ref,
                                "preview": preview[: round_budget.mcp_preview_chars],
                                "preview_truncated": len(preview) > round_budget.mcp_preview_chars,
                                "preview_chars_limit": round_budget.mcp_preview_chars,
                                "message": (
                                    "Use mcp_broker with operation=result and this result_ref "
                                    "only if more detail is required."
                                ),
                            }
                        if mcp_bindings.get(tool_name) is not None:
                            # A successful MCP result satisfies the connected
                            # service requirement for this turn. The model may
                            # now provide a normal final answer without being
                            # forced through another structured-call retry.
                            connected_service_action_completed = True
                        if tool_name == "write" and item["arguments"].get("target") == "memory":
                            memory_written_this_turn = True
                        raw_image = tool_payload.get("_image_base64")
                        if isinstance(raw_image, str) and raw_image:
                            pending_images.append(raw_image)
                        tool_payload = self.tool_policy.after_tool(tool_name, tool_payload)
                        if not is_mcp_payload:
                            loop_guard.record_result(
                                tool_name,
                                item["arguments"],
                                tool_payload,
                                is_read_only=self.tool_policy.is_read_only(
                                    tool_name, item["arguments"]
                                ),
                            )
                        # Native results use the same scoped-reference pattern
                        # as MCP once their model-visible category budget is
                        # exhausted. The stored value is post-policy and can
                        # only be retrieved by this tenant/user/conversation.
                        if (
                            not is_mcp_payload
                            and tool_name != "get_tool_result"
                            and round_budget.tool_result_budget_tokens is not None
                        ):
                            rendered_payload = json.dumps(
                                tool_payload,
                                ensure_ascii=False,
                                default=str,
                                separators=(",", ":"),
                            )
                            native_limit_chars = round_budget.tool_result_budget_tokens * 4
                            remaining_native_chars = max(
                                0, native_limit_chars - native_result_chars
                            )
                            preview_limit = min(
                                round_budget.mcp_preview_chars,
                                remaining_native_chars,
                            )
                            if len(rendered_payload) > preview_limit:
                                result_ref = self.tool_result_store.put(
                                    tenant_id=auth.tenant_id,
                                    user_id=auth.user_id,
                                    conversation_id=conversation_id,
                                    value=tool_payload,
                                )
                                if not any(
                                    str(tool.get("function", {}).get("name") or "")
                                    == "get_tool_result"
                                    for tool in available_tools
                                ):
                                    available_tools.append(
                                        NATIVE_TOOL_REGISTRY.emit("get_tool_result")
                                    )
                                tool_payload = {
                                    "status": "ok",
                                    "result_ref": result_ref,
                                    "preview": rendered_payload[:preview_limit],
                                    "preview_truncated": True,
                                    "preview_chars_limit": preview_limit,
                                    "message": "Use get_tool_result with this result_ref only if more detail is required.",
                                }
                                DEEPSPACE_RESULT_REFERENCE_EVENTS_TOTAL.labels(
                                    kind="native", status="created"
                                ).inc()
                                increment_runtime_metric("deepspace_result_reference_events_total")
                            native_result_chars += min(len(rendered_payload), preview_limit)
                        # Materialize sandbox outputs as private, durable
                        # artifacts and expose them through the same timeline
                        # used by provider-generated media. Input files remain
                        # ephemeral inside the executor and are never copied.
                        if tool_name == "sandbox_execute":
                            persisted: list[dict[str, Any]] = []
                            for generated in tool_payload.get("files", []):
                                if not isinstance(generated, dict):
                                    continue
                                encoded = generated.get("data_base64")
                                if not isinstance(encoded, str) or not encoded:
                                    continue
                                try:
                                    artifact = self.media_artifacts.persist_content_base64(
                                        tenant_id=auth.tenant_id,
                                        user_id=auth.user_id,
                                        conversation_id=conversation_id,
                                        message_id=assistant_message.id,
                                        content_type=str(
                                            generated.get("content_type")
                                            or "application/octet-stream"
                                        ),
                                        data_base64=encoded,
                                        provider_type="sandbox",
                                        model_name=None,
                                        title=str(generated.get("name") or "Sandbox output"),
                                        metadata={
                                            "source": "sandbox_execute",
                                            "turn_index": round_index,
                                        },
                                        requested_kind=(
                                            "chart"
                                            if str(generated.get("content_type") or "").startswith(
                                                ("image/", "image/svg")
                                            )
                                            else None
                                        ),
                                    )
                                except (ValueError, TypeError):
                                    logger.warning("Rejected unsafe sandbox output artifact")
                                    continue
                                persisted.append(artifact)
                                generated_artifacts.append(artifact)
                                yield sse(
                                    "artifact",
                                    {"artifact": artifact, "turn_index": round_index},
                                )
                            if persisted:
                                tool_payload["artifacts"] = persisted
                            # Never send binary base64 back through the model
                            # context or browser timeline; artifact metadata is
                            # sufficient for the user to preview/download it.
                            tool_payload["files"] = [
                                {
                                    "name": artifact.get("title"),
                                    "content_type": artifact.get("content_type"),
                                    "size_bytes": artifact.get("size_bytes"),
                                    "artifact_id": artifact.get("id"),
                                }
                                for artifact in persisted
                            ]
                        panel_artifact = tool_payload.get("panel_artifact")
                        if isinstance(panel_artifact, dict) and panel_artifact.get("id"):
                            generated_artifacts.append(panel_artifact)
                            yield sse(
                                "artifact",
                                {"artifact": panel_artifact, "turn_index": round_index},
                            )
                        if tool_name in {
                            "web_search",
                            "url_read",
                            "image_read",
                        } and not tool_payload.get("is_error", False):
                            if tool_name == "web_search":
                                native_research_stats["searches"] += 1
                                native_research_stats["results"] += len(
                                    [
                                        item
                                        for item in tool_payload.get("citations", [])
                                        if isinstance(item, dict)
                                    ]
                                )
                            elif tool_name == "url_read":
                                if tool_payload.get("retrieval_status") in {
                                    "blocked",
                                    "unavailable",
                                }:
                                    native_research_stats["blocked_pages"] += 1
                                else:
                                    native_research_stats["pages"] += 1
                            else:
                                native_research_stats["images"] += 1
                            for citation in tool_payload.get("citations", []):
                                if isinstance(citation, dict):
                                    citation_status = citation.get("retrieval_status")
                                    if tool_name == "web_search" and not citation_status:
                                        citation_status = "search_snippet_only"
                                    citations.append(
                                        {
                                            **citation,
                                            "retrieval_status": citation_status,
                                            "id": len(citations) + 1,
                                        }
                                    )
                            if tool_name == "image_read" and not tool_payload.get("citations"):
                                image_url = str(item["arguments"].get("url") or "").strip()
                                if image_url.startswith(("http://", "https://")):
                                    citations.append(
                                        {
                                            "id": len(citations) + 1,
                                            "title": "Inspected image",
                                            "url": image_url,
                                            "source": "image_read",
                                        }
                                    )
                        if tool_name == "find" and item["arguments"].get("target") == "memory":
                            for memory in tool_payload.get("memories", []):
                                if not isinstance(memory, dict) or not memory.get("id"):
                                    continue
                                memory_ref = {
                                    "id": str(memory["id"]),
                                    "key": str(memory.get("key") or "memory")[:120],
                                    "source": str(memory.get("source") or "memory"),
                                }
                                if memory_ref not in used_memories:
                                    used_memories.append(memory_ref)
                            if used_memories:
                                yield sse("memory_used", {"memories": used_memories})
                        if tool_name == "discover_tools":
                            loaded_names = {
                                str(item.get("name") or "")
                                for item in tool_payload.get("loaded_tools", [])
                                if isinstance(item, dict)
                            }
                            loaded_names.intersection_update(native_tool_names)
                            if loaded_names:
                                broker_names = {
                                    "discover_tools",
                                    "get_tool_result",
                                    *MCP_BROKER_TOOL_NAMES,
                                }
                                available_tools[:] = [
                                    tool
                                    for tool in available_tools
                                    if str((tool.get("function") or {}).get("name") or "")
                                    in broker_names
                                ]
                                available_tools.extend(
                                    NATIVE_TOOL_REGISTRY.emit(name) for name in sorted(loaded_names)
                                )
                        if (
                            not managed_task_run
                            and tool_name == "todo_write"
                            and str(item["arguments"].get("operation") or "") == "replace"
                        ):
                            task_check = self.task_store.check_tasks(
                                tenant_id=auth.tenant_id,
                                user_id=auth.user_id,
                                conversation_id=conversation_id,
                            )
                            if task_check.get("task_count"):
                                # The model has chosen a real persisted plan.
                                # From the next turn onward the lifecycle guard
                                # protects its order, evidence, and completion.
                                managed_task_run = True
                                task_lifecycle_stage = "read_plan"
                                active_task_id = None
                        elif managed_task_run:
                            if (
                                task_lifecycle_stage == "read_plan"
                                and tool_name == "todo_write"
                                and str(item["arguments"].get("operation") or "") == "read"
                            ):
                                raw_task_check = tool_payload.get("task_check")
                                if isinstance(raw_task_check, dict):
                                    task_check = raw_task_check
                                else:
                                    task_check = self.task_store.check_tasks(
                                        tenant_id=auth.tenant_id,
                                        user_id=auth.user_id,
                                        conversation_id=conversation_id,
                                    )
                                task_lifecycle_stage, active_task_id = self._task_lifecycle_stage(
                                    task_check
                                )
                                if task_lifecycle_stage == "final" and not task_check.get(
                                    "complete"
                                ):
                                    terminal_status = "blocked"
                            elif (
                                task_lifecycle_stage == "start_task"
                                and tool_name == "todo_write"
                                and str(item["arguments"].get("operation") or "") == "update"
                            ):
                                task_lifecycle_stage = "work"
                                task_has_work_evidence = False
                            elif task_lifecycle_stage == "work":
                                if (
                                    tool_name == "todo_write"
                                    and str(item["arguments"].get("operation") or "") == "update"
                                ):
                                    task_lifecycle_stage = "verify_task"
                                elif tool_name not in {
                                    "discover_tools",
                                    "get_tool_result",
                                    "ask_user",
                                    "todo_write",
                                    MCP_SEARCH_TOOLS,
                                    MCP_GET_TOOL_SCHEMA,
                                    MCP_GET_RESULT,
                                }:
                                    task_has_work_evidence = True
                            elif (
                                task_lifecycle_stage in {"verify_task", "verify_final"}
                                and tool_name == "todo_write"
                                and str(item["arguments"].get("operation") or "") == "check"
                            ):
                                task_check = tool_payload
                                task_lifecycle_stage, active_task_id = self._task_lifecycle_stage(
                                    task_check
                                )
                                if task_check.get("complete"):
                                    task_lifecycle_stage = "final"
                                elif task_lifecycle_stage == "final":
                                    terminal_status = "blocked"
                        output = json.dumps(tool_payload, ensure_ascii=False, separators=(",", ":"))
                    else:
                        output = json.dumps(
                            {
                                "error": str(result.get("error") or f"{tool_name} failed safely."),
                                "error_category": str(result.get("error_category") or "tool"),
                                **(
                                    {"recovery": result["recovery"]}
                                    if result.get("recovery")
                                    else {}
                                ),
                            },
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    if run_id is not None:
                        self.runtime.record_step(
                            run_id=run_id,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            step_type="tool_result",
                            status="completed" if success else "failed",
                            tool_name=tool_name,
                            tool_call_id=call_id,
                            input_json=self._public_tool_input(tool_name, item["arguments"]),
                            result_json={
                                "success": success,
                                "output": output,
                                "turn_index": round_index,
                            },
                        )
                        # Persist the exact post-tool continuation point. A
                        # reconnect or worker retry can resume from this
                        # verified result without repeating the tool call.
                        self.runtime.update_checkpoint(
                            run_id=run_id,
                            status="running",
                            checkpoint={
                                "status": "running",
                                "phase": "tool_result",
                                "turn_index": round_index,
                                "tool_name": tool_name,
                                "tool_call_id": call_id,
                                "tool_success": success,
                                "next_phase": "model",
                            },
                        )
                    if success:
                        yield sse(
                            "tool_result",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "tool_input": self._public_tool_input(tool_name, item["arguments"]),
                                "output": output,
                                "success": True,
                                "turn_index": round_index,
                                "completed_at": self._now(),
                            },
                        )
                        if tool_name == "ask_user" and tool_payload.get("awaiting_user"):
                            awaiting_user = {
                                **tool_payload,
                                "question_id": str(uuid.uuid4()),
                                "call_id": call_id,
                                "step_id": step_id,
                                "tool_name": tool_name,
                                "tool_input": self._public_tool_input(tool_name, item["arguments"]),
                                "turn_index": round_index,
                            }
                            yield sse(
                                "ask_user_question",
                                {
                                    "tool_name": tool_name,
                                    "tool_id": call_id,
                                    "step_id": step_id,
                                    "message": tool_payload.get("question"),
                                    "options": tool_payload.get("options", []),
                                    "questions": tool_payload.get("questions", []),
                                    "question_id": awaiting_user["question_id"],
                                    "turn_index": round_index,
                                },
                            )
                    else:
                        error_category = str(result.get("error_category") or "tool")
                        if mcp_bindings.get(tool_name) is not None:
                            mcp_error_text = str(result.get("error") or "").casefold()
                            policy_block_markers = (
                                "risk ceiling",
                                "read-only mode",
                                "blocked by policy",
                                "not in the connection allowlist",
                                "connection policy is not configured",
                            )
                            if any(marker in mcp_error_text for marker in policy_block_markers):
                                error_payload = json.loads(output)
                                error_payload["recovery"] = (
                                    "The connected action was blocked by policy and no external action "
                                    "was performed. Do not retry it or route around the policy; explain "
                                    "the restriction to the user, or continue with a different permitted approach."
                                )
                                output = json.dumps(
                                    error_payload,
                                    ensure_ascii=False,
                                    separators=(",", ":"),
                                )
                                # Security boundary stays enforced (no external
                                # action ran), but pass the error back to the
                                # LLM instead of aborting with a canned string.
                        if not is_mcp_payload:
                            loop_guard.record_result(
                                tool_name,
                                item["arguments"],
                                {"error": output},
                                is_read_only=self.tool_policy.is_read_only(
                                    tool_name, item["arguments"]
                                ),
                                failed=True,
                            )
                        yield sse(
                            "tool_error",
                            {
                                "tool_name": tool_name,
                                "tool_id": call_id,
                                "step_id": step_id,
                                "error": output,
                                "error_category": error_category,
                                **(
                                    {"recovery": result["recovery"]}
                                    if result.get("recovery")
                                    else {}
                                ),
                            },
                        )
                    conversation_messages.append(
                        {"role": "tool", "tool_call_id": call_id, "content": output}
                    )
                    if stop_after_policy_block:
                        break
                if (
                    forced_answer is not None
                    or awaiting_user is not None
                    or awaiting_approval is not None
                ):
                    break
        except ProviderContinuationPersistenceError as exc:
            terminal_status = "failed"
            message = str(exc)
            if run_id is not None:
                self.runtime.finish(
                    run_id=run_id,
                    status=terminal_status,
                    error="provider_continuation_persistence_failed",
                )
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="DEEPSPACE_CONTINUATION_PERSISTENCE_FAILED",
                message=message,
                candidate=candidate,
            )
            logger.error("DeepSpace could not securely persist provider continuation data")
            self._record_request_metric(
                auth=auth,
                conversation_id=conversation_id,
                candidate=candidate,
                outcome="failed",
                started_monotonic=request_started_monotonic,
                tool_profile=tool_profile,
                error_code="DEEPSPACE_CONTINUATION_PERSISTENCE_FAILED",
            )
            yield sse(
                "error",
                {
                    "code": "DEEPSPACE_CONTINUATION_PERSISTENCE_FAILED",
                    "message": message,
                    "error_category": "runtime",
                },
            )
            return
        except ProviderRequestError as exc:
            terminal_status = "failed"
            if not getattr(exc, "no_retry", False) and self._provider_error_affects_availability(
                exc
            ):
                self._record_provider_failure(auth=auth, candidate=candidate)
            provider_error_code = self._provider_error_code(exc)
            safe_provider_message = self._safe_provider_error_message(exc)
            if run_id is not None:
                self.runtime.finish(
                    run_id=run_id,
                    status=terminal_status,
                    error=safe_provider_message,
                )
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code=provider_error_code,
                message=safe_provider_message,
                candidate=candidate,
            )
            logger.warning("DeepSpace provider request failed", exc_info=True)
            self._record_request_metric(
                auth=auth,
                conversation_id=conversation_id,
                candidate=candidate,
                outcome="failed",
                started_monotonic=request_started_monotonic,
                tool_profile=tool_profile,
                error_code=provider_error_code,
            )
            yield sse(
                "error",
                {
                    "code": provider_error_code,
                    "message": safe_provider_message,
                    "error_category": self._provider_error_category(exc),
                },
            )
            return
        except DeepSpaceEmptyResponseError as exc:
            terminal_status = "failed"
            self._record_provider_failure(auth=auth, candidate=candidate)
            if run_id is not None:
                self.runtime.finish(
                    run_id=run_id,
                    status=terminal_status,
                    error="empty_provider_response",
                )
            message = "The selected provider returned no usable response. Please retry or choose another model."
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="LLM_EMPTY_RESPONSE",
                message=message,
                candidate=candidate,
            )
            logger.warning("DeepSpace provider returned an empty stream: %s", exc)
            self._record_request_metric(
                auth=auth,
                conversation_id=conversation_id,
                candidate=candidate,
                outcome="failed",
                started_monotonic=request_started_monotonic,
                tool_profile=tool_profile,
                error_code="LLM_EMPTY_RESPONSE",
            )
            yield sse(
                "error",
                {
                    "code": "LLM_EMPTY_RESPONSE",
                    "message": message,
                    "error_category": "provider",
                },
            )
            return
        except TimeoutError:
            # This is an expected provider-side idle-stream failure, not an
            # internal DeepSpace execution fault.  Preserve the durable turn
            # as failed with an actionable category and let the queue advance.
            terminal_status = "failed"
            self._record_provider_failure(auth=auth, candidate=candidate)
            message = (
                "The selected model stopped sending response data before its request timeout. "
                "DeepSpace ended this provider attempt so the workspace remains responsive. "
                "Please retry or choose another model."
            )
            if run_id is not None:
                self.runtime.finish(
                    run_id=run_id,
                    status=terminal_status,
                    error="provider_stream_timeout",
                )
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="LLM_REQUEST_TIMEOUT",
                message=message,
                candidate=candidate,
            )
            logger.warning("DeepSpace provider stream timed out")
            self._record_request_metric(
                auth=auth,
                conversation_id=conversation_id,
                candidate=candidate,
                outcome="failed",
                started_monotonic=request_started_monotonic,
                tool_profile=tool_profile,
                error_code="LLM_REQUEST_TIMEOUT",
            )
            yield sse(
                "error",
                {
                    "code": "LLM_REQUEST_TIMEOUT",
                    "message": message,
                    "error_category": "provider",
                },
            )
            return
        except Exception:
            terminal_status = "failed"
            if run_id is not None:
                self.runtime.finish(run_id=run_id, status=terminal_status, error="stream_failed")
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="DEEPSPACE_STREAM_FAILED",
                message="DeepSpace could not complete this response. Please retry.",
                candidate=candidate,
            )
            logger.exception("DeepSpace stream failed")
            self._record_request_metric(
                auth=auth,
                conversation_id=conversation_id,
                candidate=candidate,
                outcome="failed",
                started_monotonic=request_started_monotonic,
                tool_profile=tool_profile,
                error_code="DEEPSPACE_STREAM_FAILED",
            )
            yield sse(
                "error",
                {
                    "code": "DEEPSPACE_STREAM_FAILED",
                    "message": "DeepSpace could not complete this response.",
                    "error_category": "runtime",
                },
            )
            return

        try:
            final_task_check = self.task_store.check_tasks(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
        except Exception:  # noqa: BLE001
            rollback = getattr(self.db, "rollback", None)
            if callable(rollback):
                try:
                    rollback()
                except Exception:  # noqa: BLE001
                    logger.warning("DeepSpace final task-check rollback failed", exc_info=True)
            terminal_status = "failed"
            self._persist_stream_failure(
                assistant_message=assistant_message,
                auth=auth,
                conversation_id=conversation_id,
                code="DEEPSPACE_TASK_STATE_FAILED",
                message="DeepSpace could not read the task plan safely. Please retry.",
                candidate=candidate,
            )
            logger.exception("DeepSpace final task check failed")
            yield sse(
                "error",
                {
                    "code": "DEEPSPACE_TASK_STATE_FAILED",
                    "message": "DeepSpace could not read the task plan safely. Please retry.",
                },
            )
            return
        if native_media_model and not generated_artifacts:
            yield sse(
                "media_status",
                {
                    "phase": "failed",
                    "message": "The selected media model did not return usable media.",
                },
            )
        raw_answer = (forced_answer or "".join(answer_parts)).strip()
        if forced_answer and not "".join(answer_parts):
            yield sse("delta", {"text": forced_answer})
        if not raw_answer and generated_artifacts and forced_answer is None:
            raw_answer = "Your generated media is ready."
        if awaiting_approval is not None:
            terminal_status = "awaiting_approval"
            if awaiting_approval.get("browser"):
                if awaiting_approval.get("approval_kind") == "browser_handoff":
                    raw_answer = (
                        "DeepSpace is waiting for you to complete the browser handoff step."
                    )
                else:
                    browser_site = str(awaiting_approval.get("site") or "the website")
                    raw_answer = (
                        f"DeepSpace is waiting for your approval to access {browser_site} "
                        "in the isolated browser."
                    )
            else:
                raw_answer = "DeepSpace is waiting for your approval before running the connected MCP action."
        elif awaiting_user is not None:
            terminal_status = "awaiting_user"
            raw_answer = str(
                awaiting_user.get("question") or "Please provide the requested information."
            ).strip()
        elif (
            terminal_status != "cancelled"
            and final_task_check["task_count"]
            and not final_task_check["complete"]
            and forced_answer is None
            and not defer_task_for_greeting
        ):
            terminal_status = "blocked"
            raw_answer = (
                "DeepSpace paused because the task list is not complete. "
                "The remaining work is persisted and can continue from your next message."
            )
        native_summary = self._native_research_summary(native_research_stats)
        if native_summary:
            raw_answer = (
                f"{raw_answer.rstrip()}\n\n{native_summary}" if raw_answer else native_summary
            )
        answer = self._append_citations(raw_answer, citations)
        normalized_answer, visual_errors = normalize_visual_markdown(answer)
        if normalized_answer != answer:
            answer = normalized_answer
            if visual_errors:
                logger.warning(
                    "Demoted invalid DeepSpace visual Markdown fences: %s",
                    visual_errors[:5],
                )
            # The provider stream may already have shown the raw fence. Replace
            # the completed answer so the visible chat and durable history use
            # the same validated representation.
            yield sse("replace", {"content": answer, "format": "markdown"})
        if answer != raw_answer and answer.startswith(raw_answer):
            yield sse("delta", {"text": answer[len(raw_answer) :]})
        provider_output_tokens = (
            provider_output_tokens_total
            if provider_output_usage_rounds > 0 and provider_output_usage_complete
            else None
        )
        provider_generation_ms = (
            round(provider_generation_duration_ms, 3)
            if (
                provider_output_usage_rounds > 0
                and provider_generation_timing_complete
                and provider_generation_duration_ms >= 1.0
            )
            else None
        )
        tokens_per_second = (
            round(provider_output_tokens / (provider_generation_ms / 1000), 1)
            if provider_output_tokens is not None and provider_generation_ms is not None
            else None
        )
        if tokens_per_second is not None:
            tokens_per_second_unavailable_reason = None
        elif provider_output_tokens is None:
            tokens_per_second_unavailable_reason = (
                "usage_missing_for_generation_round"
                if provider_output_usage_rounds > 0
                else "exact_usage_unavailable"
            )
        elif provider_generation_buffered:
            tokens_per_second_unavailable_reason = "buffered_provider_fallback"
        elif not provider_generation_timing_complete:
            tokens_per_second_unavailable_reason = "insufficient_stream_samples"
        else:
            tokens_per_second_unavailable_reason = "stream_interval_too_short"
        time_to_first_token_ms = (
            max(0, int((first_token_monotonic - request_started_monotonic) * 1000))
            if first_token_monotonic is not None
            else None
        )
        provider_time_to_first_output_ms = (
            max(
                0,
                int((provider_first_output_monotonic - first_provider_request_monotonic) * 1000),
            )
            if (
                provider_first_output_monotonic is not None
                and first_provider_request_monotonic is not None
            )
            else None
        )
        request_latency_ms = max(0, int((time.monotonic() - request_started_monotonic) * 1000))
        provider_turn_usage = provider_turn_usage_snapshot()
        from app.providers.services.catalog.models_catalog import calculate_usage_cost

        turn_cost_usd = calculate_usage_cost(
            candidate.model_name,
            provider_type=candidate.provider_type,
            usage=(
                provider_turn_usage
                if provider_turn_usage.get("usage_source") == "provider"
                else None
            ),
        )
        metadata: dict[str, Any] = {
            "status": (
                "cancelled"
                if terminal_status == "cancelled"
                else (
                    "awaiting_approval"
                    if terminal_status == "awaiting_approval"
                    else (
                        "awaiting_user"
                        if terminal_status == "awaiting_user"
                        else ("blocked" if terminal_status == "blocked" else "ready")
                    )
                )
            ),
            "surface": "deepspace",
            "provider_type": candidate.provider_type,
            "model_name": candidate.model_name,
            "task_check": final_task_check,
            "context_used_tokens": last_context_used_tokens,
            "context_remaining_tokens": last_context_remaining_tokens,
            "context_usage": last_context_usage,
            "context_usage_source": "estimated_local",
            "session_input_tokens": session_input_tokens,
            "session_output_tokens": session_output_tokens,
            "session_total_tokens": session_input_tokens + session_output_tokens,
            "request_input_tokens": request_input_tokens,
            "request_output_tokens": request_output_tokens,
            "request_input_tokens_source": "serialized_request_estimate",
            "request_output_tokens_source": "serialized_response_estimate",
            "user_visible_input_tokens": user_visible_input_tokens,
            "user_visible_output_tokens": (
                self._estimate_visible_tokens([{"role": "assistant", "content": answer}])
                if answer
                else 0
            ),
            "conversation_visible_tokens": visible_conversation_tokens
            + (
                self._estimate_visible_tokens([{"role": "assistant", "content": answer}])
                if answer
                else 0
            ),
            "reserved_output_tokens": last_reserved_output_tokens,
            "context_compacted": last_context_compacted,
            "context_epoch": last_context_epoch.get("epoch"),
            "context_epoch_reason": last_context_epoch.get("updated_reason"),
            "context_source_updates": last_context_epoch.get("source_updates", []),
            **last_token_categories,
            "cached_input_tokens": None,
            "uncached_input_tokens": last_context_used_tokens,
            "token_category_source": "serialized_request_estimate",
            "provider_usage": last_provider_usage,
            "provider_usage_scope": (
                "latest_reported_round"
                if last_provider_usage.get("usage_source") == "provider"
                else "unavailable"
            ),
            "provider_usage_round_count": provider_usage_rounds_seen,
            "provider_turn_usage": provider_turn_usage,
            **({"cost_usd": turn_cost_usd} if turn_cost_usd is not None else {}),
            "provider_output_tokens": provider_output_tokens,
            "provider_generation_duration_ms": provider_generation_ms,
            "tokens_per_second": tokens_per_second,
            "tokens_per_second_unavailable_reason": tokens_per_second_unavailable_reason,
            "time_to_first_token_ms": time_to_first_token_ms,
            "provider_time_to_first_output_ms": provider_time_to_first_output_ms,
            "request_latency_ms": request_latency_ms,
            "tool_profile": tool_profile,
            "prompt_cache_mode": last_prompt_cache_mode,
            "prompt_cache_eligible": last_prompt_cache_eligible,
            "prompt_cache_status": context_transport.get("cache_status", "unknown"),
            "prompt_cache_prefix_digest": context_transport.get("cache_prefix_digest"),
        }
        assistant_metadata = getattr(assistant_message, "metadata_json", None)
        existing_metadata = assistant_metadata if isinstance(assistant_metadata, dict) else {}
        if uses_deepseek_reasoning_protocol(candidate.provider_type, candidate.model_name):
            metadata[_PRIVATE_PROVIDER_CONTINUATION_LAST_TURN_KEY] = round_index
        private_continuations = existing_metadata.get(_PRIVATE_PROVIDER_CONTINUATIONS_KEY)
        if isinstance(private_continuations, dict):
            metadata[_PRIVATE_PROVIDER_CONTINUATIONS_KEY] = private_continuations
        private_last_continuation_turn = existing_metadata.get(
            _PRIVATE_PROVIDER_CONTINUATION_LAST_TURN_KEY
        )
        if isinstance(private_last_continuation_turn, int):
            metadata[_PRIVATE_PROVIDER_CONTINUATION_LAST_TURN_KEY] = private_last_continuation_turn
        # Keep the durable event-log cursor attached to the assistant turn.
        # History uses it to rebuild the ordered thinking/tool timeline after
        # navigation or a full page reload. Dropping it here caused reloads to
        # fall back to one concatenated thinking block and merged tool rows.
        if client_request_id:
            metadata["client_request_id"] = client_request_id
        # Persist the selected model's context metadata with the completed
        # assistant message.  The live ``meta`` event already carries these
        # values, but history/reload can only restore what is stored here.
        # Keeping this provider-agnostic metadata prevents the context meter
        # from losing its denominator after streaming finishes.
        if candidate.context_window is not None:
            metadata["context_limit"] = candidate.context_window
            metadata["context_window"] = candidate.context_window
        if candidate.context_window_source:
            metadata["context_limit_source"] = candidate.context_window_source
        if used_memories:
            metadata["memory"] = {"used": used_memories[:8]}
        if thinking_parts:
            metadata["thinking"] = {"content": "".join(thinking_parts)}
            metadata["thinking_redaction_version"] = REASONING_REDACTION_VERSION
        if generated_artifacts:
            metadata["artifacts"] = generated_artifacts
        if awaiting_user is not None:
            # Keep the clarification identity in history so a reload can
            # rehydrate the answer control and resume the same durable run.
            metadata["pending_user_question"] = awaiting_user
        if awaiting_approval is not None:
            # Keep the approval identity in the assistant message as well as
            # the durable run checkpoint. History reloads then retain the
            # actionable approval card instead of only the generic sentence.
            metadata["pending_approval"] = awaiting_approval
        if run_id is not None:
            durable_steps = self.runtime.history_steps_for_message(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message.id,
            )
            if durable_steps:
                metadata["agent_steps"] = durable_steps
        # Ensure the conversation has not been deleted or cancelled while generating
        active_conversation = self.chat.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,  # gitleaks:allow
        )
        if active_conversation is None:
            logger.info(
                "Conversation %s was deleted during processing; aborting turn persistence.",
                conversation_id,
            )
            return

        if run_id is not None and self.runtime.is_cancel_requested(run_id=run_id):
            logger.info(
                "Run %s for conversation %s was cancelled; aborting turn persistence.",
                run_id,
                conversation_id,
            )
            return

        self.chat.complete_assistant_message(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            message_id=assistant_message.id,
            user_id=auth.user_id,
            content=answer,
            metadata_json=metadata,
        )
        self.db.commit()
        self._invalidate_context_cache(auth=auth, conversation_id=conversation_id)
        try:
            self._persist_context_summary(auth=auth, conversation_id=conversation_id)
            self.db.commit()
        except Exception:  # noqa: BLE001
            # Compaction is an optimization. A completed response must never
            # fail if the optional summary persistence path is unavailable.
            self.db.rollback()
            logger.warning("DeepSpace context summary refresh failed", exc_info=True)
        if answer.strip() and terminal_status not in {"cancelled", "failed"}:
            # Search indexing is derived, asynchronous work. It must never add
            # latency to the live model stream or make a completed answer fail.
            try:
                from app.infra.worker.celery_app import celery_app

                celery_app.send_task(
                    "deepspace.index_conversation",
                    kwargs={
                        "tenant_id": str(auth.tenant_id),
                        "user_id": str(auth.user_id),
                        "conversation_id": str(conversation_id),
                    },
                    queue="dataset_indexing",
                )
            except Exception:  # noqa: BLE001
                logger.info("DeepSpace conversation indexing was not queued", exc_info=True)
        if (
            terminal_status == "running"
            and answer.strip()
            and not memory_written_this_turn
            and not defer_task_for_greeting
        ):
            try:
                mem_svc = MemoryService(self.db, self.settings)
                prefs = await mem_svc.get_preferences(
                    tenant_id=str(auth.tenant_id), user_id=str(auth.user_id)
                )
                candidates = mem_svc._candidates_from_prompt(prompt)
                has_explicit = any(bool(item.get("explicit")) for item in (candidates or []))
                if has_explicit or prefs.get("automatic_capture_enabled", False):
                    consolidation = await mem_svc.consolidate_turn(
                        tenant_id=str(auth.tenant_id),
                        user_id=str(auth.user_id),
                        conversation_id=str(conversation_id),
                        prompt=prompt,
                    )
                    if consolidation and consolidation.get("status") in {
                        "pending",
                        "saved",
                    }:
                        yield sse("memory_candidate", consolidation)
            except Exception:  # noqa: BLE001
                # Memory convenience work must never fail a completed chat response.
                logger.warning("DeepSpace memory consolidation failed", exc_info=True)
        if run_id is not None:
            if terminal_status == "awaiting_approval":
                self.runtime.update_checkpoint(
                    run_id=run_id,
                    status="awaiting_approval",
                    checkpoint={
                        "status": "awaiting_approval",
                        "phase": "approval",
                        "pending_approval": awaiting_approval or {},
                    },
                )
            elif terminal_status == "awaiting_user":
                self.runtime.update_checkpoint(
                    run_id=run_id,
                    status="awaiting_user",
                    checkpoint={
                        "status": "awaiting_user",
                        "phase": "question",
                        "pending_user_question": awaiting_user or {},
                        **({"client_request_id": client_request_id} if client_request_id else {}),
                    },
                )
            else:
                self.runtime.finish(
                    run_id=run_id,
                    status=terminal_status if terminal_status != "running" else "ready",
                )
        metrics = {
            "modelName": candidate.model_name,
            "providerType": candidate.provider_type,
            "totalTokens": len(answer.split()),
            "contextUsedTokens": last_context_used_tokens,
            "contextRemainingTokens": last_context_remaining_tokens,
            "contextUsage": last_context_usage,
            "contextUsageSource": "estimated_local",
            "sessionInputTokens": session_input_tokens,
            "sessionOutputTokens": session_output_tokens,
            "sessionTotalTokens": session_input_tokens + session_output_tokens,
            "requestInputTokens": request_input_tokens,
            "requestOutputTokens": request_output_tokens,
            "requestInputTokensSource": "serialized_request_estimate",
            "requestOutputTokensSource": "serialized_response_estimate",
            "userVisibleInputTokens": user_visible_input_tokens,
            "userVisibleOutputTokens": (
                self._estimate_visible_tokens([{"role": "assistant", "content": answer}])
                if answer
                else 0
            ),
            "conversationVisibleTokens": visible_conversation_tokens
            + (
                self._estimate_visible_tokens([{"role": "assistant", "content": answer}])
                if answer
                else 0
            ),
            "maxOutputTokens": getattr(candidate, "max_output_tokens", None),
            "requestLatencyMs": request_latency_ms,
            "providerOutputTokens": provider_output_tokens,
            "providerGenerationDurationMs": provider_generation_ms,
            "tokensPerSecond": tokens_per_second,
            "tokensPerSecondUnavailableReason": tokens_per_second_unavailable_reason,
            "promptCacheMode": last_prompt_cache_mode,
            "promptCacheEligible": last_prompt_cache_eligible,
            "promptCacheStatus": context_transport.get("cache_status", "unknown"),
            "promptCachePrefixDigest": context_transport.get("cache_prefix_digest"),
            "contextEpoch": last_context_epoch.get("epoch"),
            "contextEpochReason": last_context_epoch.get("updated_reason"),
            "contextSourceUpdates": last_context_epoch.get("source_updates", []),
            **{
                "systemContextTokens": last_token_categories["system_context_tokens"],
                "toolSchemaTokens": last_token_categories["tool_schema_tokens"],
                "toolResultTokens": last_token_categories["tool_result_tokens"],
                "cachedInputTokens": None,
                "uncachedInputTokens": last_context_used_tokens,
                "tokenCategorySource": "serialized_request_estimate",
                "providerUsage": last_provider_usage,
                "providerUsageScope": (
                    "latest_reported_round"
                    if last_provider_usage.get("usage_source") == "provider"
                    else "unavailable"
                ),
                "providerUsageRoundCount": provider_usage_rounds_seen,
                "providerTurnUsage": provider_turn_usage,
                **({"costUsd": turn_cost_usd} if turn_cost_usd is not None else {}),
            },
            "timeToFirstTokenMs": time_to_first_token_ms,
            "providerTimeToFirstOutputMs": provider_time_to_first_output_ms,
            **self._context_budget_state(
                used_tokens=last_context_used_tokens or 0,
                context_limit=candidate.context_window,
                reserved_output_tokens=last_reserved_output_tokens,
                compacted=last_context_compacted,
            ),
        }
        if candidate.context_window is not None:
            metrics["contextLimit"] = candidate.context_window
        if candidate.context_window_source:
            metrics["contextLimitSource"] = candidate.context_window_source
        self._record_request_metric(
            auth=auth,
            conversation_id=conversation_id,
            candidate=candidate,
            outcome=terminal_status if terminal_status != "running" else "ready",
            started_monotonic=request_started_monotonic,
            first_token_monotonic=first_token_monotonic,
            tool_profile=tool_profile,
        )
        if terminal_status == "running":
            self.provider_circuit.record_success(
                tenant_id=auth.tenant_id,
                provider_config_id=getattr(candidate, "provider_config_id", None),
                model_name=candidate.model_name,
            )
        yield sse(
            "lifecycle",
            {"phase": "finalizing", "message": "Saving the completed turn."},
        )
        yield sse("metrics", metrics)
        yield sse(
            "done",
            {
                "conversation_id": str(conversation_id),
                "message_id": str(assistant_message.id),
                "run_id": str(run_id) if run_id else None,
                "status": terminal_status if terminal_status != "running" else "ready",
            },
        )
