"""DeepSpace chats API — routes part 1 (13 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.deepspace.api.chats.shared import (
    CONVERSATION_KIND,
    Annotated,
    Any,
    ApiError,
    AuthContext,
    ChatHistoryResponse,
    ConversationAppendContentRequest,
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationRetentionProtectionRequest,
    ConversationRetentionSchema,
    ConversationSchema,
    ConversationUpdate,
    DeepSpaceChatRepository,
    DeepSpaceContextCache,
    DeepSpaceRequestMetricsRepository,
    DeepSpaceRuntimeStore,
    DeepSpaceTurnQueueStore,
    MessageSchema,
    Query,
    Response,
    Session,
    StorageArchiveManifest,
    StorageLifecycleService,
    VisualBlockUpdateRequest,
    _client_owned_note_rpc,
    _conversation_retention_item,
    _conversation_retention_response,
    _history_message_sort_key,
    _include_newer_server_recovery_copy,
    _nonnegative_revision,
    _publish_conversation_event,
    _replace_visual_fence_content,
    _safe_history_metadata,
    _serialize_message,
    _source_visual_block_revision,
    _sync_client_owned_note_mirror,
    _timestamp_is_after,
    _timestamp_milliseconds,
    _write_client_owned_note,
    get_auth_context,
    get_db,
    is_admin_role,
    load_events_for_requests,
    logger,
    monotonic,
    require_permissions,
    router,
    select,
    timeline_events,
    uuid,
    validate_visual_block_payload,
)


@router.get(
    "/operational-summary",
    response_model=dict[str, Any],
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def operational_summary(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Tenant/user-scoped, redacted provider latency and failure summary."""
    return DeepSpaceRequestMetricsRepository(db).summary(
        tenant_id=auth.tenant_id, user_id=auth.user_id
    )


@router.patch(
    "/{conversation_id}/messages/{message_id}/visual-block",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_visual_block(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: VisualBlockUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    """Persist an interactive chart/diagram/card edit as a message version.

    Visual edits use the same immutable message-version mechanism as text edits.
    The optional revision guard prevents an older browser tab from overwriting a
    newer edit after a reload or cross-device change.
    """

    try:
        validate_visual_block_payload(payload.block)
    except ValueError as exc:
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc
    repo = DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    if message.role != "assistant":
        raise ApiError(
            code="INVALID_MESSAGE_ROLE",
            message="Only assistant visual blocks can be edited.",
            status_code=400,
        )
    metadata = dict(message.metadata_json or {})
    stored = metadata.get("visual_blocks")
    visual_blocks = dict(stored) if isinstance(stored, dict) else {}
    current = visual_blocks.get(payload.block_id)
    current_record = dict(current) if isinstance(current, dict) else {}
    previous_block = current_record.get("block")
    if not isinstance(previous_block, dict):
        previous_block = None
        raw_blocks = metadata.get("blocks")
        if isinstance(raw_blocks, list):
            for raw_block in raw_blocks:
                if not isinstance(raw_block, dict):
                    continue
                if (
                    raw_block.get("id") == payload.block_id
                    or raw_block.get("block_id") == payload.block_id
                ):
                    previous_block = raw_block
                    break
    content = (
        message.active_version.content if message.active_version is not None else message.content
    )
    current_revision = max(
        _nonnegative_revision(current_record.get("revision")),
        _source_visual_block_revision(content, metadata, payload.block_id),
    )
    if payload.expected_revision is not None and payload.expected_revision != current_revision:
        raise ApiError(
            code="VISUAL_BLOCK_EDIT_CONFLICT",
            message="A newer version of this visual was saved in another session. Your draft is still open; save again to apply it to the latest version.",
            status_code=409,
            details={"revision": current_revision, "block_id": payload.block_id},
        )
    next_revision = max(
        current_revision + 1,
        _nonnegative_revision(payload.block.get("revision")),
    )
    previous_history = current_record.get("history")
    history = list(previous_history) if isinstance(previous_history, list) else []
    history.append({"revision": next_revision, "source": "chat", "at": str(monotonic())})
    history = history[-100:]
    next_block = {
        **payload.block,
        "id": payload.block.get("id") or payload.block_id,
        "block_id": payload.block_id,
        "revision": next_revision,
        "schema_version": int(payload.block.get("schema_version") or 1),
        "history": history,
    }
    visual_blocks[payload.block_id] = {
        "revision": next_revision,
        "schema_version": int(payload.block.get("schema_version") or 1),
        "block": next_block,
        "history": history,
    }
    next_metadata = {**metadata, "visual_blocks": visual_blocks}
    content = _replace_visual_fence_content(
        content,
        block_id=payload.block_id,
        block=next_block,
        previous_block=previous_block,
    )
    updated = repo.create_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        user_id=auth.user_id,
        content=content,
        source_type="visual_edit",
        activate=True,
        metadata_json=next_metadata,
    )
    if updated is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    db.commit()
    refreshed = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if refreshed is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    await _publish_conversation_event(
        auth=auth,
        event_type="conversation.visual_block_updated",
        conversation_id=conversation_id,
        data={
            "message_id": str(message_id),
            "block_id": payload.block_id,
            "revision": next_revision,
        },
    )
    return _serialize_message(refreshed)


@router.patch(
    "/{conversation_id}/visual-block",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_visual_block_by_id(
    conversation_id: uuid.UUID,
    payload: VisualBlockUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    """Update a visual block when a note/editor only knows its stable block id.

    The lookup is owner and tenant scoped, and the same revision guard used by
    the message-addressed endpoint prevents stale browser tabs from winning.
    """
    repo = DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(
            code="VISUAL_BLOCK_NOT_FOUND",
            message="The visual block is no longer available in this conversation.",
            status_code=404,
        )
    _conversation_messages = repo.get_messages(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    for item in reversed(list(_conversation_messages)):
        if item.role != "assistant":
            continue
        metadata = item.metadata_json if isinstance(item.metadata_json, dict) else {}
        stored = metadata.get("visual_blocks")
        if isinstance(stored, dict) and payload.block_id in stored:
            return await update_visual_block(
                conversation_id=conversation_id,
                message_id=item.id,
                payload=payload,
                auth=auth,
                db=db,
            )
        active = item.active_version.content if item.active_version is not None else item.content
        structured_blocks = metadata.get("blocks")
        has_structured_block = isinstance(structured_blocks, list) and any(
            isinstance(block, dict)
            and (block.get("id") == payload.block_id or block.get("block_id") == payload.block_id)
            for block in structured_blocks
        )
        source_markdown = payload.block.get("source_markdown")
        source_is_present = isinstance(source_markdown, str) and source_markdown.strip() in str(
            active
        )
        if has_structured_block or source_is_present or payload.block_id in str(active):
            return await update_visual_block(
                conversation_id=conversation_id,
                message_id=item.id,
                payload=payload,
                auth=auth,
                db=db,
            )
    raise ApiError(
        code="VISUAL_BLOCK_NOT_FOUND",
        message="The visual block is no longer available in this conversation.",
        status_code=404,
    )


@router.get(
    "",
    response_model=ConversationListResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_conversations(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    include_archived: bool = False,
) -> ConversationListResponse:
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.chats.list_conversations",
            {
                "limit": limit,
                "offset": offset,
                "user_id": str(auth.user_id),
                "kind": CONVERSATION_KIND,
                "include_archived": include_archived,
            },
            channel="storage",
        )
        items = [
            _include_newer_server_recovery_copy(
                db=db,
                auth=auth,
                conversation=ConversationSchema.model_validate(item),
            )
            for item in data
        ]
        return ConversationListResponse(items=items, total=len(items))

    repo = DeepSpaceChatRepository(db)
    items = repo.list_conversations(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        limit=limit,
        offset=offset,
        include_archived=include_archived,
    )
    return ConversationListResponse(
        items=[ConversationSchema.model_validate(item) for item in items],
        total=len(items),
    )


@router.get(
    "/archived",
    response_model=ConversationListResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_archived_conversations(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationListResponse:
    """List archived DeepSpace conversations without exposing other sources."""
    repo = DeepSpaceChatRepository(db)
    items = repo.list_archived_conversations(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        limit=limit,
        offset=offset,
    )
    return ConversationListResponse(
        items=[ConversationSchema.model_validate(item) for item in items],
        total=len(items),
    )


@router.get(
    "/retention/{conversation_id}",
    response_model=ConversationRetentionSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_conversation_retention(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationRetentionSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="NOT_FOUND",
            message="DeepSpace conversation not found.",
            status_code=404,
        )
    item = _conversation_retention_item(
        db, tenant_id=auth.tenant_id, conversation_id=conversation_id
    )
    if item is None:
        raise ApiError(
            code="NOT_FOUND",
            message="Retention state is not available.",
            status_code=404,
        )
    manifest = db.execute(
        select(StorageArchiveManifest).where(
            StorageArchiveManifest.tenant_id == auth.tenant_id,
            StorageArchiveManifest.lifecycle_item_id == item.id,
        )
    ).scalar_one_or_none()
    return _conversation_retention_response(
        item, restored_at=manifest.restored_at if manifest else None
    )


@router.post(
    "/{conversation_id}/restore",
    response_model=ConversationRetentionSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def restore_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationRetentionSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="NOT_FOUND",
            message="DeepSpace conversation not found.",
            status_code=404,
        )
    item = _conversation_retention_item(
        db, tenant_id=auth.tenant_id, conversation_id=conversation_id
    )
    if item is None:
        raise ApiError(
            code="NOT_FOUND",
            message="Archived conversation was not found.",
            status_code=404,
        )
    try:
        manifest = StorageLifecycleService(db).restore_item(
            tenant_id=auth.tenant_id,
            item_id=item.id,
            user_id=auth.user_id,
            is_admin=is_admin_role(auth.roles),
        )
        db.commit()
        return _conversation_retention_response(item, restored_at=manifest.restored_at)
    except ValueError as exc:
        db.rollback()
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc


@router.patch(
    "/{conversation_id}/retention/protection",
    response_model=ConversationRetentionSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_conversation_retention_protection(
    conversation_id: uuid.UUID,
    payload: ConversationRetentionProtectionRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationRetentionSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="NOT_FOUND",
            message="DeepSpace conversation not found.",
            status_code=404,
        )
    if (payload.legal_hold is not None or payload.admin_exempt is not None) and not is_admin_role(
        auth.roles
    ):
        raise ApiError(
            code="FORBIDDEN",
            message="Only tenant admins can change legal holds or exemptions.",
            status_code=403,
        )
    item = _conversation_retention_item(
        db, tenant_id=auth.tenant_id, conversation_id=conversation_id
    )
    if item is None:
        raise ApiError(
            code="NOT_FOUND",
            message="Retention state is not available.",
            status_code=404,
        )
    try:
        item = StorageLifecycleService(db).set_source_protection(
            tenant_id=auth.tenant_id,
            category="chat_history",
            source_type="conversation",
            source_id=str(conversation_id),
            pinned=payload.pinned,
            legal_hold=payload.legal_hold,
            admin_exempt=payload.admin_exempt,
            reason=payload.reason,
        )
        db.commit()
        return _conversation_retention_response(item)
    except ValueError as exc:
        db.rollback()
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc


@router.post(
    "",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def create_conversation(
    payload: ConversationCreateRequest | None = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    from app.deepspace.integrations.client_proxy import (
        INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
        client_proxy_registry,
    )

    data = payload or ConversationCreateRequest()
    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        conversation = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.chats.create_conversation",
            {
                "user_id": str(auth.user_id),
                "title": data.title,
                "content_html": data.content_html,
                "kind": CONVERSATION_KIND,
            },
            timeout=INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
            channel="storage",
        )
        repo = DeepSpaceChatRepository(db)
        conversation_id = uuid.UUID(str(conversation["id"]))
        if (
            repo.get_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                user_id=auth.user_id,
                kind=CONVERSATION_KIND,
            )
            is None
        ):
            repo.create_conversation(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                kind=CONVERSATION_KIND,
                title=str(conversation.get("title") or data.title),
            )
            db.commit()
        result = ConversationSchema.model_validate(conversation)
        await _publish_conversation_event(
            auth=auth,
            event_type="conversation.created",
            conversation_id=conversation_id,
        )
        return result

    repo = DeepSpaceChatRepository(db)
    conversation = repo.create_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        title=data.title,
        content_html=data.content_html,
    )
    db.commit()
    result = ConversationSchema.model_validate(conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.created", conversation_id=conversation.id
    )
    return result


@router.get(
    "/{conversation_id}/messages",
    response_model=ChatHistoryResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_chat_history(
    conversation_id: uuid.UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
    before_message_id: uuid.UUID | None = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ChatHistoryResponse:
    from app.deepspace.integrations.client_proxy import (
        INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
        client_proxy_registry,
    )

    storage_proxy_connected = client_proxy_registry.is_storage_connected(
        str(auth.tenant_id), str(auth.user_id)
    )
    storage_proxy_history_unavailable = False
    proxied_messages: list[MessageSchema] | None = None
    has_more = False
    if storage_proxy_connected:
        try:
            data = await client_proxy_registry.db_proxy_call(
                str(auth.tenant_id),
                str(auth.user_id),
                "db.chats.get_chat_history",
                {
                    "conversation_id": str(conversation_id),
                    "user_id": str(auth.user_id),
                    "limit": limit,
                    "before_message_id": (str(before_message_id) if before_message_id else None),
                },
                timeout=INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
                channel="storage",
            )
            proxied_messages = []
            for item in data:
                message = MessageSchema.model_validate(item)
                proxied_messages.append(
                    message.model_copy(
                        update={
                            "metadata_json": _safe_history_metadata(message.metadata_json),
                            "versions": [
                                version.model_copy(
                                    update={
                                        "metadata_json": _safe_history_metadata(
                                            version.metadata_json
                                        )
                                    }
                                )
                                for version in message.versions
                            ],
                        }
                    )
                )
            has_more = len(proxied_messages) > limit
        except Exception:  # noqa: BLE001
            # A suspended browser-side storage proxy must not hide the
            # server's durable chat history. Fall through to PostgreSQL,
            # which also contains the run/event journal used for reconnect.
            storage_proxy_history_unavailable = True
            logger.warning(
                "DeepSpace storage proxy history read failed; using server history",
                exc_info=True,
            )

    # A connected proxy can be alive but briefly return an empty snapshot while
    # the server-side worker has already persisted the turn. Prefer the local
    # durable snapshot in that case when the conversation exists here.
    if proxied_messages == []:
        local_repo = DeepSpaceChatRepository(db)
        if (
            local_repo.get_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                user_id=auth.user_id,
                kind=CONVERSATION_KIND,
            )
            is not None
        ):
            proxied_messages = None

    if proxied_messages is None:
        repo = DeepSpaceChatRepository(db)
        conversation = repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        if conversation is None:
            if storage_proxy_history_unavailable:
                # A missing server-side mirror does not prove that a
                # client-owned conversation was deleted. Returning 404 here
                # makes the UI discard the saved selection and local drafts.
                raise ApiError(
                    code="STORAGE_UNAVAILABLE",
                    message="Conversation history is temporarily unavailable from client storage.",
                    status_code=503,
                )
            raise ApiError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found",
                status_code=404,
            )
        page = repo.get_message_page(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
            limit=limit,
            before_message_id=before_message_id,
        )
        if page is None:
            raise ApiError(
                code="MESSAGE_NOT_FOUND",
                message="History cursor not found in this conversation.",
                status_code=404,
            )
        messages, has_more = page
    else:
        messages = None
    runtime = DeepSpaceRuntimeStore(db)
    serialized_messages = proxied_messages or []
    if messages is not None:
        serialized_messages = [_serialize_message(item) for item in messages]
    elif proxied_messages is not None:
        # The browser storage proxy can be briefly stale while the worker has
        # already committed its assistant row and event journal. Merge the
        # server copy into the proxy snapshot before enrichment so a reload
        # cannot hide a completed thought timeline behind an older local row.
        try:
            server_repo = DeepSpaceChatRepository(db)
            server_conversation = server_repo.get_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                user_id=auth.user_id,
                kind=CONVERSATION_KIND,
            )
            if server_conversation is not None:
                server_page = server_repo.get_message_page(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                    kind=CONVERSATION_KIND,
                    limit=limit,
                    before_message_id=before_message_id,
                )
                if server_page is None:
                    server_rows = []
                else:
                    server_rows, server_has_more = server_page
                    has_more = has_more or server_has_more
                server_messages = [_serialize_message(item) for item in server_rows]
                server_by_id = {str(item.id): item for item in server_messages}
                merged: list[MessageSchema] = []
                for proxy_message in proxied_messages:
                    durable = server_by_id.pop(str(proxy_message.id), None)
                    if durable is None:
                        merged.append(proxy_message)
                        continue
                    # Keep client-owned text/versions when present, but let
                    # the server win for durable assistant metadata and any
                    # content that the proxy has not received yet.
                    merged.append(
                        proxy_message.model_copy(
                            update={
                                "content": (
                                    durable.content
                                    if durable.role == "assistant" and durable.content.strip()
                                    else proxy_message.content
                                ),
                                "metadata_json": {
                                    **(proxy_message.metadata_json or {}),
                                    **(durable.metadata_json or {}),
                                },
                                "versions": proxy_message.versions or durable.versions,
                                "active_version_id": proxy_message.active_version_id
                                or durable.active_version_id,
                                "active_version_index": proxy_message.active_version_index
                                or durable.active_version_index,
                                "version_count": proxy_message.version_count
                                or durable.version_count,
                            }
                        )
                    )
                merged.extend(server_by_id.values())
                serialized_messages = sorted(
                    merged,
                    key=_history_message_sort_key,
                )
        except Exception:  # noqa: BLE001
            # A proxy-backed conversation may intentionally not exist in the
            # server database. Its local snapshot remains a valid fallback.
            logger.debug("DeepSpace durable history merge skipped", exc_info=True)
    has_more = has_more or len(serialized_messages) > limit
    serialized_messages = serialized_messages[-limit:]
    assistant_ids: list[uuid.UUID] = []
    request_ids_by_message: dict[uuid.UUID, list[str]] = {}
    for serialized in serialized_messages:
        if serialized.role != "assistant":
            continue
        try:
            assistant_message_id = uuid.UUID(str(serialized.id))
        except (TypeError, ValueError):
            continue
        assistant_ids.append(assistant_message_id)
        request_ids_by_message[assistant_message_id] = list(
            dict.fromkeys(
                request_id
                for request_id in (
                    str(serialized.metadata_json.get("client_request_id") or "").strip(),
                    str(serialized.metadata_json.get("retry_of_request_id") or "").strip(),
                )
                if request_id
            )
        )
    live_runs = runtime.live_worker_runs_for_messages(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        assistant_message_ids=assistant_ids,
    )
    durable_steps_by_message = runtime.history_steps_for_messages(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        assistant_message_ids=assistant_ids,
    )
    request_events = load_events_for_requests(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        client_request_ids=(
            request_id
            for request_ids in request_ids_by_message.values()
            for request_id in request_ids
        ),
    )
    for serialized in serialized_messages:
        if serialized.role == "assistant":
            try:
                assistant_message_id = uuid.UUID(str(serialized.id))
            except (TypeError, ValueError):
                # A malformed proxy record must not prevent the rest of the
                # conversation from loading.
                continue
            live_run = live_runs.get(assistant_message_id)
            if serialized.metadata_json.get("status") == "streaming":
                serialized.metadata_json = {
                    **serialized.metadata_json,
                    "runtime_active": live_run is not None,
                }
                if live_run is None:
                    serialized.metadata_json["status"] = "ready"
                    serialized.metadata_json["runtime_state"] = "expired"
            durable_steps = durable_steps_by_message.get(assistant_message_id, [])
            if durable_steps:
                serialized.metadata_json = {
                    **serialized.metadata_json,
                    "agent_steps": durable_steps,
                }
            request_ids = request_ids_by_message.get(assistant_message_id, [])
            if request_ids:
                durable_events = [
                    event
                    for request_id in request_ids
                    for event in request_events.get(request_id, [])
                ]
                ordered_events = timeline_events(
                    sorted(durable_events, key=lambda event: event.created_at)
                )
                if ordered_events:
                    serialized.metadata_json = {
                        **serialized.metadata_json,
                        "timeline_events": ordered_events,
                    }
        # The list is already populated for both the proxy and PostgreSQL
        # paths; this loop only enriches each message in place.
    return ChatHistoryResponse(messages=serialized_messages, has_more=has_more)


@router.patch(
    "/{conversation_id}",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    if payload.title is None and payload.content_html is None:
        raise ApiError(
            code="INVALID_REQUEST",
            message="A title or note body is required.",
            status_code=400,
        )

    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        conversation = await _write_client_owned_note(
            auth=auth,
            conversation_id=conversation_id,
            method="db.chats.update_conversation",
            params={
                "user_id": str(auth.user_id),
                "conversation_id": str(conversation_id),
                "title": payload.title,
                "content_html": payload.content_html,
                "kind": CONVERSATION_KIND,
            },
        )
        if conversation is None:
            raise ApiError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found",
                status_code=404,
            )
        _sync_client_owned_note_mirror(db=db, auth=auth, conversation=conversation)
        await _publish_conversation_event(
            auth=auth,
            event_type="conversation.updated",
            conversation_id=conversation_id,
        )
        return conversation

    repo = DeepSpaceChatRepository(db)
    updated = repo.update_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        title=payload.title,
        content_html=payload.content_html,
        kind=CONVERSATION_KIND,
    )
    if not updated:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    db.commit()
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found after update",
            status_code=404,
        )
    result = ConversationSchema.model_validate(conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.updated", conversation_id=conversation_id
    )
    return result


@router.post(
    "/{conversation_id}/append-content",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def append_conversation_content(
    conversation_id: uuid.UUID,
    payload: ConversationAppendContentRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    """Append document text to the current user's active DeepSpace note."""
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        rpc_params = {
            "user_id": str(auth.user_id),
            "conversation_id": str(conversation_id),
            "kind": CONVERSATION_KIND,
        }
        remote_conversation = await _client_owned_note_rpc(
            auth=auth,
            conversation_id=conversation_id,
            method="db.chats.get_conversation",
            params=rpc_params,
        )
        if remote_conversation is None:
            raise ApiError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found",
                status_code=404,
            )

        mirror = DeepSpaceChatRepository(db).get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        if (
            mirror is not None
            and (mirror.content_html or "").strip()
            and _timestamp_is_after(mirror.updated_at, remote_conversation.updated_at)
        ):
            rpc_params["recovery_content_html"] = mirror.content_html
            rpc_params["recovery_title"] = mirror.title
            rpc_params["recovery_expected_updated_at"] = _timestamp_milliseconds(
                remote_conversation.updated_at
            )

        rpc_params.update(
            {
                "content_html": payload.content_html,
                "title": payload.title,
            }
        )
        conversation = await _write_client_owned_note(
            auth=auth,
            conversation_id=conversation_id,
            method="db.chats.append_conversation_content",
            params=rpc_params,
        )
        if conversation is None:
            raise ApiError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found",
                status_code=404,
            )
        _sync_client_owned_note_mirror(db=db, auth=auth, conversation=conversation)
        await _publish_conversation_event(
            auth=auth,
            event_type="conversation.updated",
            conversation_id=conversation_id,
        )
        return conversation

    repo = DeepSpaceChatRepository(db)
    conversation = repo.append_conversation_content(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        content_html=payload.content_html,
        title=payload.title,
        kind=CONVERSATION_KIND,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    db.commit()
    result = ConversationSchema.model_validate(conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.updated", conversation_id=conversation_id
    )
    return result


@router.delete(
    "/{conversation_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )

    DeepSpaceRuntimeStore(db).request_cancel(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        commit=False,
    )
    DeepSpaceTurnQueueStore(db).cancel_all_for_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        commit=False,
    )
    DeepSpaceContextCache().invalidate_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if not repo.delete_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    ):
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    db.commit()
    await _publish_conversation_event(
        auth=auth, event_type="conversation.deleted", conversation_id=conversation_id
    )
    return Response(status_code=204)
