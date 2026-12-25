"""DeepSpace chats API — routes part 2 (13 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.deepspace.api.chats.shared import (
    CONVERSATION_KIND,
    UTC,
    Any,
    ApiError,
    ApprovalDecisionRequest,
    AuthContext,
    BrowserApprovalError,
    BrowserAutomationService,
    BulkDeleteRequest,
    DeepSpaceChatRepository,
    DeepSpaceRuntimeStore,
    DeepSpaceTurnQueueStore,
    OperationalError,
    QueuedTurnSchema,
    QueueStateSchema,
    QueueTurnEditConflictError,
    QueueTurnEditRequest,
    QueueTurnNotEditableError,
    QueueTurnRequest,
    RateLimitService,
    Request,
    Response,
    RetryFailedTurnRequest,
    Session,
    Settings,
    StorageQuotaExceededError,
    _dispatch_deepspace_queue,
    _publish_conversation_event,
    _record_cancellation_marker,
    _regeneration_source_snapshot,
    aioredis,
    cancellation_key,
    datetime,
    dispatch_deepspace_turn_queue,
    get_auth_context,
    get_db,
    get_settings,
    logger,
    require_permissions,
    router,
    time,
    uuid,
)


@router.post(
    "/{conversation_id}/cancel",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def cancel_deepspace_chat(
    conversation_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    request_id = ""
    try:
        payload = await request.json()
        request_id = str(payload.get("client_request_id") or "").strip()
    except Exception:  # noqa: BLE001, B110 - malformed optional JSON is treated as no request id
        request_id = ""
    cancelled = DeepSpaceRuntimeStore(db).request_cancel(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if request_id:
        cancelled = (
            DeepSpaceTurnQueueStore(db).request_cancel(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                client_request_id=request_id,
            )
            or cancelled
        )
    if request_id:
        await _record_cancellation_marker(
            settings=settings,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            client_request_id=request_id,
        )
    if cancelled:
        # This is harmless while a worker is still running (the active-run
        # guard prevents a second claim), but it is required when cancellation
        # releases a paused approval/question turn whose worker already ended.
        try:
            dispatch_deepspace_turn_queue.apply_async(
                kwargs={
                    "tenant_id": str(auth.tenant_id),
                    "user_id": str(auth.user_id),
                    "conversation_id": str(conversation_id),
                }
            )
        except Exception:  # noqa: BLE001 - persisted worker sees the cancellation flag
            logger.exception(
                "DeepSpace cancellation dispatch failed after durable cancellation",
                extra={"conversation_id": str(conversation_id)},
            )
    return Response(
        status_code=204,
        headers={"X-DeepSpace-Cancel-Requested": "1" if cancelled else "0"},
    )


@router.post(
    "/queued/{client_request_id}/cancel",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def cancel_queued_deepspace_run(
    client_request_id: str,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Cancel a queued run before its worker has created a conversation run row."""
    queue_store = DeepSpaceTurnQueueStore(db)
    conversation_id = queue_store.conversation_id_for_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        client_request_id=client_request_id,
    )
    cancelled = queue_store.request_cancel_by_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        client_request_id=client_request_id,
    )
    await _record_cancellation_marker(
        settings=settings,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        client_request_id=client_request_id,
    )
    if cancelled and conversation_id is not None:
        try:
            dispatch_deepspace_turn_queue.apply_async(
                kwargs={
                    "tenant_id": str(auth.tenant_id),
                    "user_id": str(auth.user_id),
                    "conversation_id": str(conversation_id),
                }
            )
        except Exception:  # noqa: BLE001 - queue cancellation is already durable
            logger.exception(
                "DeepSpace queued cancellation dispatch failed after durable cancellation",
                extra={"conversation_id": str(conversation_id)},
            )
    return Response(
        status_code=204,
        headers={"X-DeepSpace-Cancel-Requested": "1" if cancelled else "0"},
    )


@router.get(
    "/{conversation_id}/queue/state",
    response_model=QueueStateSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_deepspace_queue_state(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> QueueStateSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    queue_store = DeepSpaceTurnQueueStore(db)
    recovered = queue_store.recover_stale_claims(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    resumed_legacy_failure = queue_store.resume_after_failure(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    next_request_id = queue_store.next_queued_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if (recovered or resumed_legacy_failure) and next_request_id:
        _dispatch_deepspace_queue(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    state = queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    active_request_id = queue_store.active_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    ) or DeepSpaceRuntimeStore(db).active_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return QueueStateSchema(
        paused=state.paused,
        reason=state.reason,
        failed_request_id=state.failed_request_id,
        active_request_id=active_request_id,
        paused_at=state.paused_at,
    )


@router.post(
    "/{conversation_id}/queue/pause",
    response_model=QueueStateSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def pause_deepspace_queue(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> QueueStateSchema:
    queue_store = DeepSpaceTurnQueueStore(db)
    queue_store.pause(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    active_request_id = queue_store.active_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if active_request_id:
        client = aioredis.from_url(settings.redis_url, decode_responses=True)
        try:
            await client.set(
                cancellation_key(auth.tenant_id, auth.user_id, active_request_id),
                "1",
                ex=60 * 60 * 24,
            )
        finally:
            await client.close()
        DeepSpaceRuntimeStore(db).request_cancel(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
        queue_store.request_cancel(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            client_request_id=active_request_id,
        )
    state = queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return QueueStateSchema(
        paused=state.paused,
        reason=state.reason,
        failed_request_id=state.failed_request_id,
        paused_at=state.paused_at,
    )


@router.post(
    "/{conversation_id}/queue/resume",
    response_model=QueueStateSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def resume_deepspace_queue(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> QueueStateSchema:
    queue_store = DeepSpaceTurnQueueStore(db)
    state = queue_store.resume(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    next_request_id = queue_store.next_queued_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if next_request_id:
        _dispatch_deepspace_queue(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    active_request_id = queue_store.active_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    ) or DeepSpaceRuntimeStore(db).active_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return QueueStateSchema(
        paused=state.paused,
        reason=state.reason,
        failed_request_id=state.failed_request_id,
        active_request_id=active_request_id,
        paused_at=state.paused_at,
    )


@router.get(
    "/{conversation_id}/queue",
    response_model=list[QueuedTurnSchema],
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_deepspace_turn_queue(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[QueuedTurnSchema]:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    queue_store = DeepSpaceTurnQueueStore(db)
    recovered = queue_store.recover_stale_claims(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    resumed_legacy_failure = queue_store.resume_after_failure(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if (recovered or resumed_legacy_failure) and not queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    ).paused:
        _dispatch_deepspace_queue(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    return [
        QueuedTurnSchema.model_validate(turn)
        for turn in queue_store.list_open(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    ]


@router.post(
    "/{conversation_id}/queue/clear",
    response_model=QueueStateSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def clear_deepspace_queue(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> QueueStateSchema:
    """Clear pending queue work without deleting conversation messages.

    A currently running turn receives the normal cancellation signal; queued,
    paused, failed, and retry-checkpoint rows are retained as audit history but
    become terminal and disappear from the visible queue.
    """
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )

    queue_store = DeepSpaceTurnQueueStore(db)
    active_request_id = queue_store.active_request_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if active_request_id:
        client = aioredis.from_url(settings.redis_url, decode_responses=True)
        try:
            await client.set(
                cancellation_key(auth.tenant_id, auth.user_id, active_request_id),
                "1",
                ex=60 * 60 * 24,
            )
        finally:
            await client.close()
        DeepSpaceRuntimeStore(db).request_cancel(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            commit=False,
        )

    queue_store.clear_for_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if active_request_id:
        dispatch_deepspace_turn_queue.apply_async(
            kwargs={
                "tenant_id": str(auth.tenant_id),
                "user_id": str(auth.user_id),
                "conversation_id": str(conversation_id),
            }
        )
    state = queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return QueueStateSchema(
        paused=state.paused,
        reason=state.reason,
        failed_request_id=state.failed_request_id,
        paused_at=state.paused_at,
    )


@router.post(
    "/{conversation_id}/queue",
    response_model=QueuedTurnSchema,
    status_code=202,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def enqueue_deepspace_turn(
    conversation_id: uuid.UUID,
    payload: QueueTurnRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> QueuedTurnSchema:
    RateLimitService(settings).enforce_deepspace_user_limit(
        request=request, user_id=str(auth.user_id)
    )
    request_id = str(payload.client_request_id or "").strip() or str(uuid.uuid4())
    prompt = payload.message
    attachment_file_ids = [str(file_id) for file_id in payload.attachment_file_ids]
    if payload.regenerate_message_id is not None:
        prompt, attachment_file_ids = _regeneration_source_snapshot(
            db,
            auth=auth,
            conversation_id=conversation_id,
            assistant_message_id=payload.regenerate_message_id,
        )
    try:
        for attempt in range(3):
            try:
                turn = DeepSpaceTurnQueueStore(db).enqueue(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    client_request_id=request_id,
                    prompt=prompt,
                    regenerate_message_id=payload.regenerate_message_id,
                    thinking_enabled=payload.thinking_enabled,
                    reasoning_effort=payload.reasoning_effort,
                    roles=sorted(auth.roles),
                    permissions=sorted(auth.permissions),
                    steer=payload.steer,
                    attachment_file_ids=attachment_file_ids,
                )
                break
            except OperationalError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
                if sqlstate != "40P01" or attempt == 2:
                    raise
                db.rollback()
                # A deadlock aborts the full PostgreSQL transaction. Retry the
                # same idempotent request after releasing locks from the
                # competing queue/worker transaction.
                time.sleep(0.05 * (attempt + 1))
    except StorageQuotaExceededError as exc:
        raise ApiError(
            code="STORAGE_QUOTA_EXCEEDED",
            message="Your workspace storage limit has been reached.",
            status_code=413,
            details={
                "plan": exc.plan.id,
                "storage_limit_bytes": exc.plan.storage_limit_bytes,
                "usage_bytes": exc.usage_bytes,
                "requested_bytes": exc.requested_bytes,
            },
        ) from exc
    except ValueError as exc:
        raise ApiError(code="CONVERSATION_NOT_FOUND", message=str(exc), status_code=404) from exc
    except OverflowError as exc:
        raise ApiError(code="DEEPSPACE_QUEUE_FULL", message=str(exc), status_code=409) from exc
    _dispatch_deepspace_queue(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return QueuedTurnSchema.model_validate(turn)


@router.patch(
    "/{conversation_id}/queue/{client_request_id}",
    response_model=QueuedTurnSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def edit_deepspace_queued_turn(
    conversation_id: uuid.UUID,
    client_request_id: str,
    payload: QueueTurnEditRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> QueuedTurnSchema:
    """Update a still-pending prompt while preserving its durable queue slot."""
    RateLimitService(settings).enforce_deepspace_user_limit(
        request=request, user_id=str(auth.user_id)
    )
    queue_store = DeepSpaceTurnQueueStore(db)
    try:
        turn = queue_store.update_queued_prompt(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            client_request_id=client_request_id,
            expected_prompt=payload.expected_prompt,
            prompt=payload.message,
        )
    except StorageQuotaExceededError as exc:
        raise ApiError(
            code="STORAGE_QUOTA_EXCEEDED",
            message="Your workspace storage limit has been reached.",
            status_code=413,
            details={
                "plan": exc.plan.id,
                "storage_limit_bytes": exc.plan.storage_limit_bytes,
                "usage_bytes": exc.usage_bytes,
                "requested_bytes": exc.requested_bytes,
            },
        ) from exc
    except QueueTurnEditConflictError as exc:
        raise ApiError(code="QUEUE_TURN_EDIT_CONFLICT", message=str(exc), status_code=409) from exc
    except QueueTurnNotEditableError as exc:
        raise ApiError(code="QUEUE_TURN_NOT_EDITABLE", message=str(exc), status_code=409) from exc
    except ValueError as exc:
        raise ApiError(code="CONVERSATION_NOT_FOUND", message=str(exc), status_code=404) from exc
    if turn is None:
        raise ApiError(
            code="QUEUE_TURN_NOT_FOUND",
            message="Queued prompt not found.",
            status_code=404,
        )
    return QueuedTurnSchema.model_validate(turn)


@router.post(
    "/{conversation_id}/queue/{client_request_id}/steer",
    response_model=QueuedTurnSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def steer_deepspace_queued_turn(
    conversation_id: uuid.UUID,
    client_request_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> QueuedTurnSchema:
    turn = DeepSpaceTurnQueueStore(db).promote(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        client_request_id=client_request_id,
    )
    if turn is None:
        raise ApiError(
            code="QUEUE_TURN_NOT_EDITABLE",
            message=(
                "This message has already started or is no longer pending. "
                "Refresh the queue before steering it."
            ),
            status_code=409,
        )
    queue_store = DeepSpaceTurnQueueStore(db)
    if queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    ).paused:
        queue_store.resume(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    _dispatch_deepspace_queue(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return QueuedTurnSchema.model_validate(turn)


@router.post(
    "/{conversation_id}/queue/{client_request_id}/retry",
    response_model=QueuedTurnSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def retry_deepspace_failed_turn(
    conversation_id: uuid.UUID,
    client_request_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    payload: RetryFailedTurnRequest | None = None,
) -> QueuedTurnSchema:
    queue_store = DeepSpaceTurnQueueStore(db)
    try:
        turn = queue_store.retry_failed(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            failed_request_id=client_request_id,
            client_request_id=payload.client_request_id if payload else None,
        )
    except StorageQuotaExceededError as exc:
        raise ApiError(
            code="STORAGE_QUOTA_EXCEEDED",
            message="Your workspace storage limit has been reached.",
            status_code=413,
            details={
                "plan": exc.plan.id,
                "storage_limit_bytes": exc.plan.storage_limit_bytes,
                "usage_bytes": exc.usage_bytes,
                "requested_bytes": exc.requested_bytes,
            },
        ) from exc
    except ValueError as exc:
        raise ApiError(code="QUEUE_TURN_NOT_FOUND", message=str(exc), status_code=404) from exc
    except OverflowError as exc:
        raise ApiError(code="DEEPSPACE_QUEUE_FULL", message=str(exc), status_code=409) from exc
    state = queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if state.paused and state.failed_request_id:
        queue_store.resume_after_failure(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    if not queue_store.state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    ).paused:
        _dispatch_deepspace_queue(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    return QueuedTurnSchema.model_validate(turn)


@router.post(
    "/{conversation_id}/approvals/{approval_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def resolve_deepspace_approval(
    conversation_id: uuid.UUID,
    approval_id: str,
    payload: ApprovalDecisionRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    runtime_store = DeepSpaceRuntimeStore(db)
    browser_service = BrowserAutomationService(db, settings)
    browser_result: dict[str, Any] | None = None
    browser_error_code: str | None = None

    def _browser_api_error(exc: BrowserApprovalError) -> ApiError:
        return ApiError(code=exc.code, message=exc.message, status_code=exc.status_code)

    async def _resolve_browser_row(decision: str, note: str | None) -> dict[str, Any]:
        return await browser_service.resolve_approval(
            approval_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            decision=decision,
            note=note,
            product="deepspace",
            conversation_id=conversation_id,
        )

    async def _reconcile_browser_row(decision: str, note: str | None) -> None:
        """Bring a still-pending browser row to the recorded runtime decision.

        Terminal browser states (already resolved with either decision, or
        expired/cancelled) are left untouched: the resume path reads the
        actual browser state via ``continue_after_approval`` and surfaces it
        safely, so the two records never need to pretend to agree.
        """

        try:
            await _resolve_browser_row(decision, note)
        except BrowserApprovalError as exc:
            if exc.code in {"APPROVAL_ALREADY_RESOLVED", "APPROVAL_EXPIRED"}:
                return
            raise _browser_api_error(exc) from exc

    run = runtime_store.get_run_for_approval(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        approval_id=approval_id,
    )
    if run is None:
        raise ApiError(
            code="APPROVAL_NOT_FOUND",
            message="Approval request not found.",
            status_code=404,
        )
    checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
    pending = checkpoint.get("pending_approval")
    is_browser = isinstance(pending, dict) and bool(pending.get("browser"))

    if is_browser and isinstance(pending, dict):
        recorded_decision = str(pending.get("decision") or "")
        if recorded_decision == "expired":
            raise ApiError(
                code="APPROVAL_EXPIRED",
                message="Approval request has expired.",
                status_code=410,
            )
        if recorded_decision in {"approved", "denied"}:
            # The checkpoint decision is already recorded (for example a
            # concurrent tab won the race): reconcile the browser row to it,
            # then report the duplicate honestly.
            recorded_note = pending.get("resolution_note")
            await _reconcile_browser_row(
                recorded_decision,
                str(recorded_note) if isinstance(recorded_note, str) else None,
            )
            raise ApiError(
                code="APPROVAL_ALREADY_RESOLVED",
                message="Approval request was already resolved.",
                status_code=409,
            )
        expires_raw = pending.get("expires_at")
        if isinstance(expires_raw, str) and expires_raw.strip():
            try:
                expires_at = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
            except ValueError:
                expires_at = None
            if expires_at is not None:
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=UTC)
                if expires_at <= datetime.now(UTC):
                    # Expire both records together: the browser row (which
                    # raises 410 after expiring itself) and the runtime
                    # checkpoint/message card. Neither side stays actionable.
                    try:
                        await _resolve_browser_row(payload.decision, payload.note)
                    except BrowserApprovalError:
                        pass
                    runtime_store.expire_approval(
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        approval_id=approval_id,
                    )
                    raise ApiError(
                        code="APPROVAL_EXPIRED",
                        message="Approval request has expired.",
                        status_code=410,
                    )

    # Record the runtime decision first. If the run is gone or already
    # resolved, the browser row stays untouched (no divergence); the resume
    # worker is the only path that executes anything, and it re-reads the
    # browser approval state before acting.
    resolved = runtime_store.resolve_approval(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        approval_id=approval_id,
        decision=payload.decision,
        note=payload.note,
    )
    if resolved is None:
        raise ApiError(
            code="APPROVAL_NOT_FOUND",
            message="Approval request not found.",
            status_code=404,
        )
    if resolved.get("status") == "already_resolved":
        if is_browser:
            recorded_decision = str(resolved.get("decision") or payload.decision)
            if recorded_decision in {"approved", "denied"}:
                await _reconcile_browser_row(recorded_decision, payload.note)
        raise ApiError(
            code="APPROVAL_ALREADY_RESOLVED",
            message="Approval request was already resolved.",
            status_code=409,
        )

    if is_browser:
        try:
            browser_result = await _resolve_browser_row(payload.decision, payload.note)
        except BrowserApprovalError as exc:
            # The runtime decision is already recorded and governs the resume
            # stream; a terminal browser row (expired/cancelled/resolved
            # concurrently) is reported by continue_after_approval on resume.
            # Surface the code instead of pretending full convergence.
            browser_error_code = exc.code

    response = {
        "approval_id": approval_id,
        "decision": payload.decision,
        "tool_name": resolved.get("tool_name"),
        "status": "resolved",
    }
    if is_browser:
        response["browser"] = True
        if browser_result is not None:
            response.update(
                {
                    "kind": browser_result.get("kind"),
                    "site": browser_result.get("site"),
                    "note": browser_result.get("note"),
                    "resume_prompt": browser_result.get("resume_prompt"),
                }
            )
        elif browser_error_code is not None:
            response["browser_error"] = browser_error_code
    return response


@router.post(
    "/bulk-delete",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def bulk_delete_conversations(
    payload: BulkDeleteRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    runtime_store = DeepSpaceRuntimeStore(db)
    queue_store = DeepSpaceTurnQueueStore(db)
    for cid in payload.conversation_ids:
        runtime_store.request_cancel(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=cid,
            commit=False,
        )
        queue_store.cancel_all_for_conversation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=cid,
            commit=False,
        )
    repo = DeepSpaceChatRepository(db)
    count = repo.bulk_delete_conversations(
        tenant_id=auth.tenant_id,
        conversation_ids=payload.conversation_ids,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    db.commit()
    for conversation_id in payload.conversation_ids:
        await _publish_conversation_event(
            auth=auth,
            event_type="conversation.deleted",
            conversation_id=conversation_id,
        )
    return Response(status_code=204, headers={"X-Deleted-Count": str(count)})
