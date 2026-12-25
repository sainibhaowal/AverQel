"""DeepSpace chats API — routes part 4 (12 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.deepspace.api.chats.shared import (
    CONVERSATION_KIND,
    Annotated,
    Any,
    ApiError,
    AuthContext,
    ConversationPermissionsUpdate,
    ConversationSchema,
    DeepSpaceChatRepository,
    ForkConversationRequest,
    MemoryRetentionReportSchema,
    MessageSchema,
    Query,
    Response,
    RevertConversationRequest,
    Session,
    _serialize_message,
    get_auth_context,
    get_db,
    router,
    uuid,
)


@router.delete("/memory/{memory_id}/candidate", status_code=204)
async def reject_memory_candidate(
    memory_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.deepspace.memory.service import MemoryService

    deleted = await MemoryService(db).reject_memory_candidate(
        tenant_id=auth.tenant_id, user_id=auth.user_id, memory_id=memory_id
    )
    if not deleted:
        raise ApiError(
            code="MEMORY_CANDIDATE_NOT_FOUND",
            message="Memory candidate not found.",
            status_code=404,
        )
    return Response(status_code=204)


@router.delete("/memory/clear", status_code=204)
async def clear_personal_memory(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.deepspace.memory.service import MemoryService

    await MemoryService(db).clear_personal_memories(tenant_id=auth.tenant_id, user_id=auth.user_id)
    return Response(status_code=204)


@router.delete("/memory/{key}")
async def forget_memory(
    key: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.deepspace.memory.service import MemoryService

    success = await MemoryService(db).forget_memory(
        tenant_id=auth.tenant_id, user_id=auth.user_id, key=key
    )
    if not success:
        raise ApiError(
            code="MEMORY_NOT_FOUND",
            message=f"Memory key '{key}' not found.",
            status_code=404,
        )
    return Response(status_code=204)


@router.post("/memory/cleanup", response_model=dict[str, Any])
async def cleanup_memories(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Any:
    from app.deepspace.memory.service import MemoryService

    return await MemoryService(db).cleanup_duplicate_memories(
        tenant_id=auth.tenant_id, user_id=auth.user_id
    )


@router.post("/memory/cleanup-stale", response_model=dict[str, Any])
async def cleanup_stale_memories(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    retention_days: Annotated[int, Query(ge=1, le=3650)] = 7,
) -> Any:
    from app.deepspace.memory.service import MemoryService

    return await MemoryService(db).cleanup_stale_memories(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        retention_days=retention_days,
    )


@router.get("/memory/retention", response_model=MemoryRetentionReportSchema)
async def evaluate_memory_retention(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    retention_days: Annotated[int, Query(ge=1, le=3650)] = 7,
) -> Any:
    from app.deepspace.memory.service import MemoryService

    return await MemoryService(db).evaluate_memory_retention(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        retention_days=retention_days,
    )


@router.get("/memory/evaluation", response_model=MemoryRetentionReportSchema)
async def evaluate_memory_quality(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    sample_queries: Annotated[list[str] | None, Query()] = None,
) -> MemoryRetentionReportSchema:
    from app.deepspace.memory.service import MemoryService

    report = await MemoryService(db).evaluate_memory_quality(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        sample_queries=sample_queries or None,
    )
    retention_days = report.get("session_retention_days") or 7
    report["retention_policy"] = {
        "session_retention_days": retention_days,
        "decay_half_life_days": report.get("retention_policy", {}).get(
            "decay_half_life_days", 120.0
        ),
    }
    report.setdefault("session_retention_days", retention_days)
    return MemoryRetentionReportSchema.model_validate(report)


@router.post("/{conversation_id}/fork", response_model=ConversationSchema)
def fork_conversation(
    conversation_id: uuid.UUID,
    payload: ForkConversationRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    """Fork a DeepSpace conversation up to an optional message checkpoint."""
    repo = DeepSpaceChatRepository(db)
    source = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if source is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=404,
        )

    messages = list(
        repo.get_messages(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
    )
    if payload.up_to_message_id is not None:
        cutoff_idx = next(
            (idx for idx, msg in enumerate(messages) if msg.id == payload.up_to_message_id),
            None,
        )
        if cutoff_idx is None:
            raise ApiError(
                code="MESSAGE_NOT_FOUND",
                message="Checkpoint message not found.",
                status_code=404,
            )
        messages = messages[: cutoff_idx + 1]

    fork_title = (payload.title or f"{source.title} (Fork)").strip()[:100]
    forked = repo.create_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        title=fork_title,
        kind=CONVERSATION_KIND,
        content_html=source.content_html,
    )
    for msg in messages:
        content = msg.active_version.content if msg.active_version is not None else msg.content
        meta = dict(msg.metadata_json or {})
        meta["forked_from_conversation_id"] = str(conversation_id)
        meta["forked_from_message_id"] = str(msg.id)
        repo.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=forked.id,
            kind=CONVERSATION_KIND,
            role=msg.role,
            content=content,
            metadata_json=meta,
        )
    db.commit()
    db.refresh(forked)
    return ConversationSchema.model_validate(forked)


@router.post("/{conversation_id}/revert", response_model=list[MessageSchema])
def revert_conversation(
    conversation_id: uuid.UUID,
    payload: RevertConversationRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[MessageSchema]:
    """Revert a DeepSpace conversation back to a specific message checkpoint."""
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
            message="Conversation not found.",
            status_code=404,
        )

    messages = list(
        repo.get_messages(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
    )
    cutoff_idx = next(
        (idx for idx, msg in enumerate(messages) if msg.id == payload.to_message_id),
        None,
    )
    if cutoff_idx is None:
        raise ApiError(
            code="MESSAGE_NOT_FOUND",
            message="Target message not found.",
            status_code=404,
        )

    for msg in messages[cutoff_idx + 1 :]:
        db.delete(msg)
    db.commit()
    remaining = repo.get_messages(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    return [_serialize_message(m) for m in remaining]


@router.get("/{conversation_id}/permissions", response_model=dict[str, Any])
def get_conversation_permissions(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return granular tool permission rules configured for this conversation."""
    repo = DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=404,
        )
    meta = getattr(conversation, "metadata_json", None)
    rules = list(meta.get("permission_rules") or []) if isinstance(meta, dict) else []
    return {"conversation_id": str(conversation_id), "rules": rules}


@router.put("/{conversation_id}/permissions", response_model=dict[str, Any])
def update_conversation_permissions(
    conversation_id: uuid.UUID,
    payload: ConversationPermissionsUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist granular tool permission rules (allow/ask/deny) for this conversation."""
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
            message="Conversation not found.",
            status_code=404,
        )
    serialized = [rule.model_dump() for rule in payload.rules]
    existing_meta = getattr(conversation, "metadata_json", None)
    next_meta = dict(existing_meta) if isinstance(existing_meta, dict) else {}
    next_meta["permission_rules"] = serialized
    if hasattr(conversation, "metadata_json"):
        conversation.metadata_json = next_meta
    db.commit()
    return {"conversation_id": str(conversation_id), "rules": serialized}


@router.get("/workspace-instructions", response_model=dict[str, Any])
def get_workspace_instructions(
    workspace_path: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Discover AGENTS.md / CLAUDE.md / GEMINI.md instruction files for the workspace."""
    _ = auth
    from app.deepspace.services.runtime.instruction_discovery import (
        discover_workspace_instructions,
    )

    root = workspace_path or "."
    return {"instructions": discover_workspace_instructions(root)}
