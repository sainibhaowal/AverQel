"""DeepSpace productivity chat, note, history, and memory endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from time import monotonic
from typing import Annotated, Any

import redis.asyncio as aioredis
from fastapi import (
    APIRouter,
    Depends,
    Query,
    Request,
    Response,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    API_KEY_PREFIX,
    AuthContext,
    build_auth_context_from_api_key,
    build_auth_context_from_jwt,
    decode_access_token,
    get_auth_context,
)
from app.auth.rbac import require_permissions, resolve_permissions
from app.auth.roles import is_admin_role
from app.browser.services.service import BrowserApprovalError, BrowserAutomationService
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.deepspace.models.queued_turn import DeepSpaceQueuedTurn
from app.deepspace.repositories.chat import DeepSpaceChatRepository
from app.deepspace.repositories.request_metrics import DeepSpaceRequestMetricsRepository
from app.deepspace.schemas.chats import (
    ApprovalDecisionRequest,
    BulkDeleteRequest,
    ChatHistoryResponse,
    ConversationAppendContentRequest,
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationPermissionsUpdate,
    ConversationRetentionProtectionRequest,
    ConversationRetentionSchema,
    ConversationSchema,
    ConversationUpdate,
    EditAndRegenerateRequest,
    ForkConversationRequest,
    MemoryFactSchema,
    MemoryPreferencesSchema,
    MemoryPreferencesUpdateRequest,
    MemoryRetentionReportSchema,
    MemoryUpdateRequest,
    MemoryWriteRequest,
    MessageEditRequest,
    MessageSchema,
    MessageVersionSchema,
    QueuedTurnSchema,
    QueueStateSchema,
    QueueTurnEditRequest,
    QueueTurnRequest,
    RegenerateRequest,
    RetryFailedTurnRequest,
    RevertConversationRequest,
    VisualBlockUpdateRequest,
)
from app.deepspace.services.chat_service import sse
from app.deepspace.services.context_cache import DeepSpaceContextCache
from app.deepspace.services.reasoning_privacy import (
    REASONING_REDACTION_VERSION,
    redact_reasoning_text,
)
from app.deepspace.services.run_events import (
    cancellation_key,
    channel_name,
    decode_live_event,
    event_name_from_frame,
    frames_after,
    is_terminal_event,
    latest_sequence,
    load_events,
    load_events_for_requests,
    timeline_events,
)
from app.deepspace.services.runtime_store import DeepSpaceRuntimeStore
from app.deepspace.services.turn_queue import (
    QUEUEABLE_STATUSES,
    DeepSpaceTurnQueueStore,
    QueueTurnEditConflictError,
    QueueTurnNotEditableError,
)
from app.deepspace.workers.tasks import (
    dispatch_deepspace_turn_queue,
    run_deepspace_task,
)
from app.infra.database.session import (
    get_db,
    managed_db_session,
    set_db_tenant_context,
)
from app.providers.services.reasoning_capabilities import (
    normalize_reasoning_effort_value,
)
from app.query.services.visual_blocks import validate_visual_block_payload
from app.realtime.services.event_bus import publish_event
from app.storage.models.storage_lifecycle import (
    StorageArchiveManifest,
    StorageLifecycleItem,
)
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import StorageQuotaExceededError
from app.system.services.cache_service import get_redis_client
from app.system.services.rate_limit_service import RateLimitService

router = APIRouter(prefix="/deepspace/chats", tags=["deepspace-chats"])
logger = logging.getLogger(__name__)
CONVERSATION_KIND = "deepspace"
SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


async def _client_owned_note_rpc(
    *,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    method: str,
    params: dict[str, Any],
) -> ConversationSchema | None:
    """Read one authenticated user's note through its connected storage client."""
    from app.deepspace.integrations.client_proxy import (
        INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
        client_proxy_registry,
    )

    try:
        data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            method,
            params,
            timeout=INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
            channel="storage",
        )
    except (TimeoutError, RuntimeError, OSError) as exc:
        raise ApiError(
            code="STORAGE_UNAVAILABLE",
            message="Client-owned note storage did not respond. Retry when the storage client is available.",
            status_code=503,
        ) from exc

    if data is None:
        return None
    if not isinstance(data, dict):
        raise ApiError(
            code="STORAGE_UNAVAILABLE",
            message="Client-owned note storage returned an invalid response.",
            status_code=502,
        )

    conversation = ConversationSchema.model_validate(data)
    if conversation.id != conversation_id or conversation.kind != CONVERSATION_KIND:
        raise ApiError(
            code="STORAGE_UNAVAILABLE",
            message="Client-owned note storage returned a different conversation.",
            status_code=502,
        )
    return conversation


async def _write_client_owned_note(
    *,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    method: str,
    params: dict[str, Any],
) -> ConversationSchema | None:
    """Write a note to its authoritative client store and verify the result."""
    conversation = await _client_owned_note_rpc(
        auth=auth,
        conversation_id=conversation_id,
        method=method,
        params=params,
    )
    if conversation is None:
        return None

    if method == "db.chats.update_conversation":
        if params.get("title") is not None and conversation.title != params["title"]:
            raise ApiError(
                code="STORAGE_UNAVAILABLE",
                message="Client-owned note storage did not confirm the requested title.",
                status_code=503,
            )
        if (
            params.get("content_html") is not None
            and conversation.content_html != params["content_html"]
        ):
            raise ApiError(
                code="STORAGE_UNAVAILABLE",
                message="Client-owned note storage did not confirm the requested content.",
                status_code=503,
            )
    elif method == "db.chats.append_conversation_content":
        addition = str(params.get("content_html") or "").strip()
        saved_content = conversation.content_html or ""
        recovery_content = str(params.get("recovery_content_html") or "").strip()
        recovered_prefix = (
            f'{recovery_content}<hr data-averqel-document-separator="true" />'
            if recovery_content
            else ""
        )
        if (
            not addition
            or not saved_content.endswith(addition)
            or (recovered_prefix and not saved_content.startswith(recovered_prefix))
        ):
            raise ApiError(
                code="STORAGE_UNAVAILABLE",
                message="Client-owned note storage did not confirm the appended content.",
                status_code=503,
            )
    return conversation


def _sync_client_owned_note_mirror(
    *,
    db: Session,
    auth: AuthContext,
    conversation: ConversationSchema,
) -> None:
    """Keep metadata aligned and clear the body only after client confirmation."""
    repo = DeepSpaceChatRepository(db)
    mirror = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation.id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if mirror is None:
        return
    try:
        mirror.title = conversation.title
        mirror.content_html = None
        mirror.updated_at = datetime.now(UTC)
        db.commit()
    except Exception as exc:  # noqa: BLE001 - keep save status conservative
        db.rollback()
        logger.exception("Client-owned note saved but its server mirror could not be synced")
        raise ApiError(
            code="STORAGE_UNAVAILABLE",
            message="The note was saved by its storage client, but confirmation could not be completed. Retry the save.",
            status_code=503,
        ) from exc


def _include_newer_server_recovery_copy(
    *,
    db: Session,
    auth: AuthContext,
    conversation: ConversationSchema,
) -> ConversationSchema:
    """Expose a legacy server-side draft when the connected client copy is older."""
    mirror = DeepSpaceChatRepository(db).get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation.id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if mirror is None or not (mirror.content_html or "").strip():
        return conversation

    if not _timestamp_is_after(mirror.updated_at, conversation.updated_at):
        return conversation

    return conversation.model_copy(
        update={
            "title": mirror.title,
            "content_html": mirror.content_html,
            "updated_at": mirror.updated_at,
        }
    )


def _timestamp_is_after(left: datetime, right: datetime) -> bool:
    if left.tzinfo is None:
        left = left.replace(tzinfo=UTC)
    if right.tzinfo is None:
        right = right.replace(tzinfo=UTC)
    return left > right


def _timestamp_milliseconds(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    delta = value.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    return delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000


async def _record_cancellation_marker(
    *,
    settings: Settings,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    client_request_id: str,
) -> None:
    """Best-effort fast cancellation signal for a live provider stream.

    The durable run and queue records are authoritative. Redis makes an
    in-flight provider read react faster, but an unavailable cache must never
    make a successfully persisted Stop request look like an HTTP failure.
    """
    client = None
    try:
        client = aioredis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        await client.set(
            cancellation_key(tenant_id, user_id, client_request_id),
            "1",
            ex=60 * 60 * 24,
        )
    except Exception:  # noqa: BLE001 - durable cancellation remains authoritative
        logger.warning(
            "DeepSpace cancellation marker could not be written; worker will poll durable state",
            exc_info=True,
        )
    finally:
        if client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001 - best-effort connection cleanup
                logger.debug("Unable to close DeepSpace cancellation Redis client", exc_info=True)


def _attachment_file_ids(value: Any) -> list[str]:
    """Normalize a small list of opaque Library references before queueing."""
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value[:10]:
        try:
            parsed = str(uuid.UUID(str(item)))
        except (TypeError, ValueError, AttributeError):
            raise ApiError(
                code="INVALID_ATTACHMENT",
                message="An attachment reference is invalid.",
                status_code=422,
            ) from None
        if parsed not in result:
            result.append(parsed)
    return result


def _regeneration_source_snapshot(
    db: Session,
    *,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    assistant_message_id: uuid.UUID,
) -> tuple[str, list[str]]:
    """Read the owner-scoped prompt and attachments for one assistant reply."""
    set_db_tenant_context(db, auth.tenant_id)
    repo = DeepSpaceChatRepository(db)
    assistant = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=assistant_message_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if assistant is None or assistant.role != "assistant":
        raise ApiError(
            code="MESSAGE_NOT_FOUND",
            message="DeepSpace turn not found.",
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
    assistant_index = next(
        (index for index, item in enumerate(messages) if item.id == assistant.id),
        -1,
    )
    if assistant_index < 0:
        raise ApiError(
            code="MESSAGE_NOT_FOUND",
            message="DeepSpace turn not found.",
            status_code=404,
        )
    source_user = next(
        (item for item in reversed(messages[:assistant_index]) if item.role == "user"),
        None,
    )
    if source_user is None:
        raise ApiError(
            code="MESSAGE_NOT_FOUND",
            message="DeepSpace source prompt not found.",
            status_code=404,
        )
    prompt = str(
        source_user.active_version.content
        if source_user.active_version is not None
        else source_user.content
    )
    metadata = source_user.metadata_json if isinstance(source_user.metadata_json, dict) else {}
    attachments = metadata.get("attachments")
    attachment_ids = _attachment_file_ids(
        [item.get("id") for item in attachments if isinstance(item, dict) and item.get("id")]
        if isinstance(attachments, list)
        else []
    )
    return prompt, attachment_ids


def _dispatch_deepspace_queue(
    *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    """Best-effort wake-up; the durable queue poll retries broker failures."""
    try:
        dispatch_deepspace_turn_queue.apply_async(
            kwargs={
                "tenant_id": str(tenant_id),
                "user_id": str(user_id),
                "conversation_id": str(conversation_id),
            }
        )
    except Exception:  # noqa: BLE001
        logger.exception(
            "Failed to dispatch a DeepSpace queue; the durable queue will retry",
            extra={
                "tenant_id": str(tenant_id),
                "conversation_id": str(conversation_id),
            },
        )


async def _publish_conversation_event(
    *,
    auth: AuthContext,
    event_type: str,
    conversation_id: uuid.UUID,
    data: dict[str, Any] | None = None,
) -> None:
    """Best-effort realtime notification; REST remains authoritative."""
    try:
        await publish_event(
            get_settings(),
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type=event_type,
            resource="conversations",
            data={"conversation_id": str(conversation_id), **(data or {})},
        )
    except Exception:  # noqa: BLE001
        logger.warning("Failed to publish conversation realtime event", exc_info=True)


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


def _safe_history_metadata(value: Any) -> dict[str, Any]:
    """Never return legacy raw reasoning from a history/reload response."""
    metadata = dict(value or {})
    # Continuation blobs are encrypted provider protocol data, never history
    # or activity content for a client.
    metadata.pop("_deepspace_provider_continuations", None)
    metadata.pop("_deepspace_provider_continuation_last_turn", None)
    thinking = metadata.get("thinking")
    if not isinstance(thinking, dict):
        return metadata
    if metadata.get("thinking_redaction_version") != REASONING_REDACTION_VERSION:
        metadata.pop("thinking", None)
        return metadata
    metadata["thinking"] = {
        **thinking,
        "content": redact_reasoning_text(str(thinking.get("content") or "")),
    }
    return metadata


def _serialize_message(message: Any) -> MessageSchema:
    versions = [
        MessageVersionSchema.model_validate(item).model_copy(
            update={"metadata_json": _safe_history_metadata(item.metadata_json)}
        )
        for item in message.versions
    ]
    active_version = message.active_version
    metadata = _safe_history_metadata(
        active_version.metadata_json if active_version is not None else message.metadata_json
    )
    return MessageSchema(
        id=message.id,
        role=message.role,
        content=(active_version.content if active_version is not None else message.content),
        metadata_json=metadata,
        created_at=message.created_at,
        active_version_id=message.active_version_id,
        active_version_index=(active_version.version_index if active_version is not None else 1),
        version_count=max(len(versions), 1),
        versions=versions,
    )


def _history_message_sort_key(message: MessageSchema) -> tuple[str, str]:
    """Use one stable order for database, proxy, and merged history pages."""
    return str(message.created_at), str(message.id)


_VISUAL_FENCE_CONTENT_RE = re.compile(
    r"(?P<open>```(?P<kind>chart|card|graph|gallery|infographic|json|visual)[^\r\n]*\r?\n)"
    r"(?P<body>[\s\S]*?)(?P<close>\r?\n```)",
    re.IGNORECASE,
)
_MERMAID_FENCE_CONTENT_RE = re.compile(
    r"(?P<open>```(?P<kind>mermaid|flowchart|sequenceDiagram|classDiagram|stateDiagram(?:-v2)?|"
    r"erDiagram|journey|gantt|mindmap|pie|gitGraph|timeline|quadrantChart|requirementDiagram|"
    r"block-beta|xychart-beta|C4Context|architecture-beta|sankey-beta|packet-beta|kanban)[^\r\n]*\r?\n)"
    r"(?P<body>[\s\S]*?)(?P<close>\r?\n```)",
    re.IGNORECASE,
)


def _nonnegative_revision(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _source_visual_block_revision(content: str, metadata: dict[str, Any], block_id: str) -> int:
    revisions: list[int] = []
    raw_blocks = metadata.get("blocks")
    if isinstance(raw_blocks, list):
        for block in raw_blocks:
            if not isinstance(block, dict):
                continue
            if block.get("id") == block_id or block.get("block_id") == block_id:
                revisions.append(_nonnegative_revision(block.get("revision")))

    for match in _VISUAL_FENCE_CONTENT_RE.finditer(content):
        try:
            block = json.loads(match.group("body"))
        except (TypeError, ValueError):
            continue
        if not isinstance(block, dict):
            continue
        deep_space = block.get("_deepSpace")
        if (
            block.get("id") == block_id
            or block.get("block_id") == block_id
            or (isinstance(deep_space, dict) and deep_space.get("id") == block_id)
        ):
            revisions.append(_nonnegative_revision(block.get("revision")))
            if isinstance(deep_space, dict):
                revisions.append(_nonnegative_revision(deep_space.get("revision")))

    return max(revisions, default=0)


def _source_block_matches_fence(
    parsed: dict[str, Any], previous_block: dict[str, Any] | None
) -> bool:
    """Match a fence to its stored block when the Markdown has no stable ID."""
    if not previous_block:
        return False
    comparable_keys = (
        "title",
        "chart_type",
        "series",
        "series_groups",
        "equation",
        "syntax",
        "graph",
        "items",
    )
    keys = [key for key in comparable_keys if key in previous_block]
    return bool(keys) and all(parsed.get(key) == previous_block.get(key) for key in keys)


def _stable_block_id(prefix: str, source: str) -> str:
    """Mirror frontend stableBlockId(prefix, source) 32-bit hash for fence matching."""
    hash_val = 0
    for ch in source:
        hash_val = (hash_val * 31 + ord(ch)) & 0xFFFFFFFF
        if hash_val >= 0x80000000:
            hash_val -= 0x100000000
    abs_val = abs(hash_val)
    if abs_val == 0:
        return f"{prefix}-0"
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out: list[str] = []
    while abs_val:
        abs_val, rem = divmod(abs_val, 36)
        out.append(digits[rem])
    return f"{prefix}-{''.join(reversed(out))}"


def _format_updated_visual_fence(
    match: re.Match[str],
    *,
    block_id: str,
    block: dict[str, Any],
) -> str:
    updated = dict(block)
    updated["id"] = block_id
    updated["block_id"] = block_id
    if updated.get("source") == "deepvisual_json":
        try:
            specification = json.loads(str(updated.get("syntax") or ""))
        except (TypeError, ValueError):
            specification = None
        if isinstance(specification, dict):
            metadata = specification.get("_deepSpace")
            deep_space = dict(metadata) if isinstance(metadata, dict) else {}
            deep_space.update(
                {
                    "id": block_id,
                    "block_id": block_id,
                    "revision": _nonnegative_revision(updated.get("revision")),
                    "schema_version": _nonnegative_revision(updated.get("schema_version")) or 1,
                }
            )
            specification["_deepSpace"] = deep_space
            return (
                f"{match.group('open')}"
                f"{json.dumps(specification, ensure_ascii=False, indent=2)}"
                f"{match.group('close')}"
            )
    # Once the canonical id is present, subsequent edits find the block by
    # id. Keeping the original source string would become stale.
    updated["source_markdown"] = None
    return (
        f"{match.group('open')}"
        f"{json.dumps(updated, ensure_ascii=False, indent=2)}"
        f"{match.group('close')}"
    )


def _replace_visual_fence_content(
    content: str,
    *,
    block_id: str,
    block: dict[str, Any],
    previous_block: dict[str, Any] | None = None,
) -> str:
    """Refresh the Markdown source for a visual edit so chat reloads its model."""
    source_markdown = block.get("source_markdown")
    block_type = str(block.get("type") or "").lower()

    if block_type == "diagram" and block.get("source") == "mermaid":
        source_mermaid = block.get("source_mermaid")
        syntax = block.get("syntax")
        if isinstance(syntax, str):
            for match in _MERMAID_FENCE_CONTENT_RE.finditer(content):
                original = match.group(0)
                source_matches = (
                    isinstance(source_markdown, str) and original.strip() == source_markdown.strip()
                ) or (
                    isinstance(source_mermaid, str)
                    and match.group("body").strip() == source_mermaid.strip()
                )
                previous_syntax = (
                    previous_block.get("syntax") if isinstance(previous_block, dict) else None
                )
                previous_mermaid = (
                    previous_block.get("source_mermaid")
                    if isinstance(previous_block, dict)
                    else None
                )
                previous_source_matches = (
                    isinstance(previous_syntax, str)
                    and match.group("body").strip() == previous_syntax.strip()
                ) or (
                    isinstance(previous_mermaid, str)
                    and match.group("body").strip() == previous_mermaid.strip()
                )
                if not source_matches and not previous_source_matches:
                    continue
                replacement = f"{match.group('open')}{syntax}{match.group('close')}"
                return f"{content[:match.start()]}{replacement}{content[match.end():]}"

    fallback_matches: list[re.Match[str]] = []
    title_matches: list[re.Match[str]] = []
    block_title = block.get("title")

    for match in _VISUAL_FENCE_CONTENT_RE.finditer(content):
        body = match.group("body")
        kind = match.group("kind").lower()
        try:
            parsed = json.loads(body)
        except (TypeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue

        deep_space = parsed.get("_deepSpace")
        id_matches = (
            parsed.get("id") == block_id
            or parsed.get("block_id") == block_id
            or (isinstance(deep_space, dict) and deep_space.get("id") == block_id)
        )
        source_matches = (
            isinstance(source_markdown, str) and body.strip() == source_markdown.strip()
        )
        stored_block_matches = _source_block_matches_fence(parsed, previous_block)
        prefixes = {f"deepspace-{kind}"}
        if kind == "visual":
            prefixes.add("deepspace-native-visual")
        if block_type:
            prefixes.add(f"deepspace-{block_type}")
        stable_id_matches = any(
            _stable_block_id(prefix, candidate) == block_id
            for prefix in prefixes
            for candidate in (body, body.strip())
        )
        if id_matches or source_matches or stored_block_matches or stable_id_matches:
            replacement = _format_updated_visual_fence(match, block_id=block_id, block=block)
            return f"{content[:match.start()]}{replacement}{content[match.end():]}"

        if block_type and kind == block_type:
            fallback_matches.append(match)
            if isinstance(block_title, str) and parsed.get("title") == block_title:
                title_matches.append(match)

    chosen = (
        title_matches[0]
        if len(title_matches) == 1
        else fallback_matches[0] if len(fallback_matches) == 1 else None
    )
    if chosen is not None:
        replacement = _format_updated_visual_fence(chosen, block_id=block_id, block=block)
        return f"{content[:chosen.start()]}{replacement}{content[chosen.end():]}"

    return content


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


async def _authenticate_websocket_auth_context(
    websocket: Any,
    *,
    db: Session,
    settings: Settings,
) -> AuthContext:
    """Shared authentication helper for client storage and collection sockets."""
    ticket = str(websocket.query_params.get("ticket") or "").strip()
    if ticket:
        raw = None
        try:
            redis_client = get_redis_client()
            key = f"collection_ws_ticket:{ticket}"
            raw = redis_client.get(key)
            if raw is not None:
                redis_client.delete(key)
        except Exception:  # noqa: BLE001
            logger.warning("Collection WebSocket ticket lookup failed", exc_info=True)
        if raw is None:
            raise ApiError(
                code="AUTH_REQUIRED",
                message="The WebSocket ticket is invalid or expired.",
                status_code=401,
            )
        try:
            payload = json.loads(raw)
            return AuthContext(
                user_id=uuid.UUID(str(payload["user_id"])),
                tenant_id=uuid.UUID(str(payload["tenant_id"])),
                roles=frozenset(str(role) for role in payload.get("roles", [])),
                permissions=frozenset(
                    str(permission) for permission in payload.get("permissions", [])
                ),
                token_id=str(payload.get("token_id") or "collection-ws-ticket"),
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ApiError(
                code="AUTH_REQUIRED",
                message="The WebSocket ticket is invalid.",
                status_code=401,
            ) from exc
    token = str(websocket.query_params.get("token") or "").strip()
    tenant_id = str(websocket.query_params.get("tenant_id") or "").strip() or None
    if not token:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="Bearer access token or API key is required.",
            status_code=401,
        )

    if token.startswith(API_KEY_PREFIX):
        from app.auth.repositories.api_keys import ApiKeysRepository

        repo = ApiKeysRepository(db)
        api_key = repo.get_by_hash(key_hash=repo.hash_key(token))
        if api_key is None:
            raise ApiError(
                code="INVALID_API_KEY",
                message="API key is invalid or revoked.",
                status_code=401,
            )
        requested_tenant_id = None
        if tenant_id:
            try:
                requested_tenant_id = uuid.UUID(tenant_id)
            except ValueError as exc:
                raise ApiError(
                    code="INVALID_TENANT_ID",
                    message="tenant_id must be a valid UUID.",
                    status_code=400,
                ) from exc
        return build_auth_context_from_api_key(
            api_key=api_key,
            requested_tenant_id=requested_tenant_id,
            db=db,
        )

    return build_auth_context_from_jwt(
        claims=decode_access_token(token, settings),
        x_tenant_id=tenant_id,
        db=db,
    )


def _require_websocket_permissions(auth: AuthContext) -> None:
    granted = resolve_permissions(
        roles=frozenset(auth.roles),
        direct_permissions=getattr(auth, "permissions", frozenset()),
    )
    if "queries:run" not in granted:
        raise ApiError(
            code="FORBIDDEN",
            message="Insufficient permissions for requested operation.",
            status_code=403,
            details={"missing_permissions": ["queries:run"]},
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


def _conversation_retention_item(
    db: Session, *, tenant_id: uuid.UUID, conversation_id: uuid.UUID
) -> StorageLifecycleItem | None:
    return db.execute(
        select(StorageLifecycleItem).where(
            StorageLifecycleItem.tenant_id == tenant_id,
            StorageLifecycleItem.category == "chat_history",
            StorageLifecycleItem.source_type == "conversation",
            StorageLifecycleItem.source_id == str(conversation_id),
        )
    ).scalar_one_or_none()


def _conversation_retention_response(
    item: StorageLifecycleItem, *, restored_at: object | None = None
) -> ConversationRetentionSchema:
    # The caller may supply the restored timestamp through the item only when
    # needed; the archive manifest is queried by the route for full fidelity.
    return ConversationRetentionSchema(
        conversation_id=uuid.UUID(item.source_id),
        state=item.state,
        archived_at=item.archived_at,
        restored_at=restored_at if hasattr(restored_at, "isoformat") else None,
        pinned=bool(item.pinned),
        legal_hold=bool(item.legal_hold),
        admin_exempt=bool(item.admin_exempt),
        protection_reason=item.protection_reason,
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


@router.delete(
    "/{conversation_id}/messages/{message_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = DeepSpaceChatRepository(db)
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    if message.role != "assistant":
        raise ApiError(
            code="INVALID_MESSAGE_ROLE",
            message="Only assistant messages can be deleted.",
            status_code=400,
        )
    repo.delete_message(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    db.commit()
    return Response(status_code=204)


@router.patch(
    "/{conversation_id}/messages/{message_id}",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def edit_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: MessageEditRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    repo = DeepSpaceChatRepository(db)
    user_message, assistant_message = repo.get_latest_turn_pair(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if user_message is None or assistant_message is None or user_message.id != message_id:
        raise ApiError(
            code="MESSAGE_EDIT_NOT_ALLOWED",
            message="Only the latest user message can be edited.",
            status_code=409,
        )
    repo.create_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        content=payload.content,
        metadata_json=user_message.metadata_json,
        source_type="user_edit",
        activate=True,
    )
    db.commit()
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    return _serialize_message(message)


@router.patch(
    "/{conversation_id}/messages/{message_id}/versions/{version_id}/activate",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def activate_message_version(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    version_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    repo = DeepSpaceChatRepository(db)
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    repo.activate_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        version_id=version_id,
        user_id=auth.user_id,
    )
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
    return _serialize_message(refreshed)


@router.post(
    "/stream",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def stream_deepspace_chat(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    raw_payload = await request.json()
    if not isinstance(raw_payload, dict):
        raise ApiError(
            code="INVALID_CHAT_REQUEST",
            message="Invalid chat request.",
            status_code=400,
        )
    return await _stream_deepspace_chat_payload(
        raw_payload=raw_payload, request=request, auth=auth, settings=settings
    )


async def _stream_deepspace_chat_payload(
    *,
    raw_payload: dict[str, Any],
    request: Request,
    auth: AuthContext,
    settings: Settings,
) -> StreamingResponse:
    prompt = str(raw_payload.get("message", ""))
    conversation_id_raw = raw_payload.get("conversation_id")
    conversation_id = uuid.UUID(str(conversation_id_raw)) if conversation_id_raw else None
    regenerate_message_id_raw = str(raw_payload.get("regenerate_message_id") or "").strip()
    regenerate_message_id: uuid.UUID | None = None
    regeneration_attachment_ids: list[str] = []
    if regenerate_message_id_raw:
        try:
            regenerate_message_id = uuid.UUID(regenerate_message_id_raw)
        except ValueError:
            raise ApiError(
                code="MESSAGE_NOT_FOUND",
                message="DeepSpace turn not found.",
                status_code=404,
            ) from None
        if conversation_id is None:
            raise ApiError(
                code="REGENERATE_CONVERSATION_REQUIRED",
                message="A conversation is required to regenerate this response.",
                status_code=400,
            )
        with managed_db_session() as source_db:
            prompt, regeneration_attachment_ids = _regeneration_source_snapshot(
                source_db,
                auth=auth,
                conversation_id=conversation_id,
                assistant_message_id=regenerate_message_id,
            )
    resume_approval_id = str(raw_payload.get("resume_approval_id") or "").strip() or None
    resume_user_question_id = str(raw_payload.get("resume_user_question_id") or "").strip() or None
    if (
        not prompt.strip()
        and not resume_approval_id
        and not resume_user_question_id
        and regenerate_message_id is None
    ):

        async def empty_stream() -> AsyncIterator[str]:
            yield sse(
                "error",
                {"code": "EMPTY_MESSAGE", "message": "Message cannot be empty."},
            )

        return StreamingResponse(
            empty_stream(), media_type="text/event-stream", headers=SSE_HEADERS
        )
    client_request_id = str(raw_payload.get("client_request_id") or "").strip() or str(uuid.uuid4())
    reconnect = bool(raw_payload.get("reconnect", False))
    try:
        after_sequence = max(0, int(raw_payload.get("after_sequence") or 0))
    except (TypeError, ValueError):
        after_sequence = 0
    thinking_enabled = bool(raw_payload.get("thinking_enabled", False))
    run_now = bool(raw_payload.get("run_now", False))
    reasoning_effort = normalize_reasoning_effort_value(
        str(raw_payload.get("reasoning_effort") or "").strip()
    )
    if run_now and conversation_id is not None:
        with managed_db_session() as run_now_db:
            set_db_tenant_context(run_now_db, auth.tenant_id)
            queue_store = DeepSpaceTurnQueueStore(run_now_db)
            queue_state = queue_store.state(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
            if not queue_state.paused:
                raise ApiError(
                    code="DEEPSPACE_QUEUE_NOT_PAUSED",
                    message="Run-now chat is available only while the queue is paused.",
                    status_code=409,
                )
            if queue_store.active_request_id(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            ):
                raise ApiError(
                    code="DEEPSPACE_QUEUE_STILL_RUNNING",
                    message="Wait for the active queued turn to stop before running a separate chat.",
                    status_code=409,
                )
    # Clarification answers are claimed synchronously, before a worker is
    # scheduled.  This is the ownership boundary: exactly one request may
    # advance an awaiting question; retries merely attach to that same run.
    question_claimed = False
    if not reconnect and not resume_approval_id and not resume_user_question_id:
        RateLimitService(settings).enforce_deepspace_user_limit(
            request=request,
            user_id=str(auth.user_id),
        )
        if conversation_id is not None:
            try:
                with managed_db_session() as queue_db:
                    set_db_tenant_context(queue_db, auth.tenant_id)
                    queue_store = DeepSpaceTurnQueueStore(queue_db)
                    queue_store.enqueue(
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        client_request_id=client_request_id,
                        prompt=prompt,
                        regenerate_message_id=regenerate_message_id,
                        thinking_enabled=thinking_enabled,
                        reasoning_effort=reasoning_effort,
                        roles=sorted(auth.roles),
                        permissions=sorted(auth.permissions),
                        attachment_file_ids=(
                            regeneration_attachment_ids
                            if regenerate_message_id is not None
                            else _attachment_file_ids(raw_payload.get("attachment_file_ids"))
                        ),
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
                raise ApiError(
                    code="CONVERSATION_NOT_FOUND", message=str(exc), status_code=404
                ) from exc
            except OverflowError as exc:
                raise ApiError(
                    code="DEEPSPACE_QUEUE_FULL", message=str(exc), status_code=409
                ) from exc
    elif conversation_id is not None and resume_user_question_id:
        with managed_db_session() as resume_db:
            set_db_tenant_context(resume_db, auth.tenant_id)
            runtime = DeepSpaceRuntimeStore(resume_db)
            claim = runtime.claim_user_question(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                question_id=resume_user_question_id,
                answer=prompt,
            )
            if claim is None:
                # A stale card must never create another worker or show a
                # provider failure. The browser will refresh durable history.
                active_request_id = DeepSpaceTurnQueueStore(resume_db).active_request_id(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                )
                if active_request_id:
                    client_request_id = active_request_id
            elif claim.claimed:
                DeepSpaceChatRepository(resume_db).add_message(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    role="user",
                    content=prompt,
                    metadata_json={
                        "answer_to_question_id": resume_user_question_id,
                        "client_request_id": client_request_id,
                    },
                )
                resumed_request_id = DeepSpaceTurnQueueStore(resume_db).resume_paused(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    commit=False,
                )
                if resumed_request_id:
                    client_request_id = resumed_request_id
                    # A paused run deliberately keeps its request id. Start
                    # this new browser subscription after the old terminal
                    # `awaiting_user` frame; replaying it would immediately
                    # close the SSE reader before continuation events arrive.
                    after_sequence = max(
                        after_sequence,
                        latest_sequence(
                            resume_db,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            client_request_id=client_request_id,
                        ),
                    )
                question_claimed = True
                resume_db.commit()
            else:
                active_request_id = DeepSpaceTurnQueueStore(resume_db).active_request_id(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                )
                if active_request_id:
                    client_request_id = active_request_id
    elif conversation_id is not None and resume_approval_id:
        # Keep the paused turn's stream key and queue slot when a user answers
        # a clarification or approves an action.  A new id would leave the
        # original paused record active forever and block following messages.
        with managed_db_session() as queue_db:
            set_db_tenant_context(queue_db, auth.tenant_id)
            resumed_request_id = DeepSpaceTurnQueueStore(queue_db).resume_paused(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
            if resumed_request_id:
                client_request_id = resumed_request_id
                # See the clarification-resume cursor above. Approval
                # continuations use the same durable stream and must not
                # replay their old terminal pause event into a new live
                # subscription.
                after_sequence = max(
                    after_sequence,
                    latest_sequence(
                        queue_db,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        client_request_id=client_request_id,
                    ),
                )

    async def iterator() -> AsyncIterator[str]:
        redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
        pubsub = redis_client.pubsub()
        last_sequence = after_sequence
        try:
            await pubsub.subscribe(channel_name(client_request_id))
            if not reconnect:
                try:
                    if (
                        conversation_id is not None
                        and not run_now
                        and not resume_approval_id
                        and not resume_user_question_id
                    ):
                        dispatch_deepspace_turn_queue.apply_async(
                            kwargs={
                                "tenant_id": str(auth.tenant_id),
                                "user_id": str(auth.user_id),
                                "conversation_id": str(conversation_id),
                            }
                        )
                    elif resume_user_question_id and not question_claimed:
                        # The answer was already accepted by another request.
                        # Subscribe/replay its durable stream; never execute a
                        # second continuation merely to report stale state.
                        yield sse(
                            "done",
                            {
                                "conversation_id": str(conversation_id),
                                "status": "running",
                                "reconnected": True,
                            },
                        )
                        return
                    else:
                        run_deepspace_task.apply_async(
                            kwargs={
                                "tenant_id": str(auth.tenant_id),
                                "user_id": str(auth.user_id),
                                "roles": sorted(auth.roles),
                                "permissions": sorted(auth.permissions),
                                "conversation_id": (
                                    str(conversation_id) if conversation_id else None
                                ),
                                "prompt": prompt,
                                "client_request_id": client_request_id,
                                "thinking_enabled": thinking_enabled,
                                "reasoning_effort": reasoning_effort,
                                "attachment_file_ids": _attachment_file_ids(
                                    raw_payload.get("attachment_file_ids")
                                ),
                                "resume_approval_id": resume_approval_id,
                                "resume_user_question_id": resume_user_question_id,
                            }
                        )
                except Exception:  # noqa: BLE001
                    logger.exception("Failed to enqueue detached DeepSpace run")
                    yield sse(
                        "error",
                        {
                            "code": "DEEPSPACE_QUEUE_UNAVAILABLE",
                            "message": "DeepSpace could not start this response. Please retry.",
                        },
                    )
                    return

            async def read_replay() -> list[tuple[int, str]]:
                """Read durable gaps without holding a DB session open."""
                if conversation_id is None:
                    return []
                # PostgreSQL is the replay source of truth. Materialize plain
                # tuples while the session is open; ORM rows are detached when
                # managed_db_session() exits.
                with managed_db_session() as replay_db:
                    stored = load_events(
                        replay_db,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        client_request_id=client_request_id,
                        after_sequence=last_sequence,
                    )
                    replay_frames = frames_after(stored, after_sequence=last_sequence)
                return replay_frames

            terminal = False
            last_replay_at = 0.0
            replay_interval_seconds = 1.0
            replay_frames = await read_replay()
            last_replay_at = monotonic()
            for sequence, frame in replay_frames:
                last_sequence = sequence
                yield frame
                terminal = is_terminal_event(event_name_from_frame(frame))
                if terminal:
                    return

            while not terminal:
                # Redis is the low-latency path. A low-frequency durable gap
                # check preserves recovery if Redis drops a message while the
                # stream is otherwise quiet, without querying PostgreSQL for
                # every provider chunk.
                if (
                    conversation_id is not None
                    and monotonic() - last_replay_at >= replay_interval_seconds
                ):
                    replay_frames = await read_replay()
                    last_replay_at = monotonic()
                    for sequence, frame in replay_frames:
                        last_sequence = sequence
                        yield frame
                        terminal = is_terminal_event(event_name_from_frame(frame))
                        if terminal:
                            return
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
                if message is None:
                    if (
                        conversation_id is not None
                        and monotonic() - last_replay_at >= replay_interval_seconds
                    ):
                        replay_frames = await read_replay()
                        last_replay_at = monotonic()
                        for sequence, frame in replay_frames:
                            last_sequence = sequence
                            yield frame
                            terminal = is_terminal_event(event_name_from_frame(frame))
                            if terminal:
                                return
                    yield ": keep-alive\n\n"
                    await asyncio.sleep(0)
                    continue
                decoded = decode_live_event(str(message.get("data") or ""))
                if decoded is None:
                    continue
                sequence, frame = decoded
                if sequence <= last_sequence:
                    continue
                if is_terminal_event(event_name_from_frame(frame)):
                    # Terminal frames are published only after durable flush by
                    # the worker. Replay any Redis gap before exposing the
                    # terminal frame to the browser.
                    replay_frames = await read_replay()
                    last_replay_at = monotonic()
                    for replay_sequence, replay_frame in replay_frames:
                        last_sequence = replay_sequence
                        yield replay_frame
                        terminal = is_terminal_event(event_name_from_frame(replay_frame))
                        if terminal:
                            return
                last_sequence = sequence
                yield frame
                terminal = is_terminal_event(event_name_from_frame(frame))
        finally:
            try:
                await pubsub.unsubscribe(channel_name(client_request_id))
                await pubsub.close()
                await redis_client.close()
            except Exception:  # noqa: BLE001
                logger.debug("DeepSpace detached stream cleanup failed", exc_info=True)

    return StreamingResponse(iterator(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post(
    "/{conversation_id}/messages/{message_id}/regenerate/stream",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def regenerate_message_stream(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: RegenerateRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    return await _stream_deepspace_chat_payload(
        raw_payload={
            "message": "",
            "conversation_id": str(conversation_id),
            "client_request_id": payload.client_request_id,
            "thinking_enabled": payload.thinking_enabled,
            "reasoning_effort": payload.reasoning_effort,
            "regenerate_message_id": str(message_id),
        },
        request=request,
        auth=auth,
        settings=settings,
    )


@router.post(
    "/{conversation_id}/messages/{message_id}/edit-and-regenerate/stream",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def edit_and_regenerate_stream(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: EditAndRegenerateRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    RateLimitService(settings).enforce_deepspace_user_limit(
        request=request, user_id=str(auth.user_id)
    )
    client_request_id = str(payload.client_request_id or "").strip() or str(uuid.uuid4())
    repo = DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=404,
        )

    latest_user, assistant = repo.get_latest_turn_pair(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if (
        latest_user is None
        or assistant is None
        or latest_user.id != message_id
        or latest_user.role != "user"
    ):
        raise ApiError(
            code="MESSAGE_EDIT_NOT_ALLOWED",
            message="Only the latest user message can be edited.",
            status_code=409,
        )

    existing_turn = db.execute(
        select(DeepSpaceQueuedTurn)
        .where(
            DeepSpaceQueuedTurn.tenant_id == auth.tenant_id,
            DeepSpaceQueuedTurn.user_id == auth.user_id,
            DeepSpaceQueuedTurn.conversation_id == conversation_id,
            DeepSpaceQueuedTurn.client_request_id == client_request_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if existing_turn is not None:
        if (
            existing_turn.regenerate_message_id != assistant.id
            or existing_turn.prompt != payload.content
        ):
            raise ApiError(
                code="IDEMPOTENCY_CONFLICT",
                message="This edit request id was already used for a different prompt.",
                status_code=409,
            )
    else:
        pending_turn = db.execute(
            select(DeepSpaceQueuedTurn.id)
            .where(
                DeepSpaceQueuedTurn.tenant_id == auth.tenant_id,
                DeepSpaceQueuedTurn.user_id == auth.user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status.in_(QUEUEABLE_STATUSES),
            )
            .limit(1)
        ).scalar_one_or_none()
        if pending_turn is not None:
            raise ApiError(
                code="DEEPSPACE_QUEUE_STILL_RUNNING",
                message="Wait for the current conversation turn to finish before editing this prompt.",
                status_code=409,
            )
        _, attachment_file_ids = _regeneration_source_snapshot(
            db,
            auth=auth,
            conversation_id=conversation_id,
            assistant_message_id=assistant.id,
        )
        try:
            edited = repo.create_message_version(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=message_id,
                user_id=auth.user_id,
                content=payload.content,
                metadata_json=latest_user.metadata_json,
                source_type="user_edit",
                activate=True,
            )
            if edited is None:
                raise ApiError(
                    code="MESSAGE_NOT_FOUND",
                    message="DeepSpace message not found.",
                    status_code=404,
                )
            DeepSpaceTurnQueueStore(db).enqueue(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                client_request_id=client_request_id,
                prompt=payload.content,
                regenerate_message_id=assistant.id,
                thinking_enabled=payload.thinking_enabled,
                reasoning_effort=payload.reasoning_effort,
                roles=sorted(auth.roles),
                permissions=sorted(auth.permissions),
                attachment_file_ids=attachment_file_ids,
            )
        except StorageQuotaExceededError as exc:
            db.rollback()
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
        except OverflowError as exc:
            db.rollback()
            raise ApiError(
                code="DEEPSPACE_QUEUE_FULL",
                message="The DeepSpace queue is full for this conversation.",
                status_code=409,
            ) from exc

    _dispatch_deepspace_queue(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return await _stream_deepspace_chat_payload(
        raw_payload={
            "message": payload.content,
            "conversation_id": str(conversation_id),
            "client_request_id": client_request_id,
            "regenerate_message_id": str(assistant.id),
            "thinking_enabled": payload.thinking_enabled,
            "reasoning_effort": payload.reasoning_effort,
            "reconnect": True,
        },
        request=request,
        auth=auth,
        settings=settings,
    )


@router.get("/memory/search", response_model=dict[str, Any])
async def search_memories(
    query: str = Query(..., min_length=1),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.service import MemoryService

    results = await MemoryService(db).search_memories(
        tenant_id=auth.tenant_id, user_id=auth.user_id, query=query
    )
    return {"results": results}


@router.get("/memory", response_model=list[MemoryFactSchema])
async def list_memories(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Any:
    from app.deepspace.memory.service import MemoryService

    return await MemoryService(db).list_all_memories(tenant_id=auth.tenant_id, user_id=auth.user_id)


@router.post("/memory", response_model=MemoryFactSchema, status_code=201)
async def write_memory(
    payload: MemoryWriteRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.service import MemoryService

    memory_id = await MemoryService(db).store_fact(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        key=payload.key,
        value=payload.value,
        scope=payload.scope,
        tags=payload.tags,
        importance_score=payload.importance_score,
        confidence_score=payload.confidence_score,
        source="manual_memory",
        metadata_json=payload.metadata,
    )
    memory = await MemoryService(db).get_memory(
        tenant_id=auth.tenant_id, user_id=auth.user_id, memory_id=memory_id
    )
    if memory is None:
        raise ApiError(
            code="MEMORY_NOT_FOUND",
            message="Memory was not available after saving.",
            status_code=500,
        )
    return memory


@router.get("/memory/preferences", response_model=MemoryPreferencesSchema)
async def get_memory_preferences(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    from app.deepspace.memory.service import MemoryService

    return await MemoryService(db).get_preferences(tenant_id=auth.tenant_id, user_id=auth.user_id)


@router.patch("/memory/preferences", response_model=MemoryPreferencesSchema)
async def update_memory_preferences(
    payload: MemoryPreferencesUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    from app.deepspace.memory.service import MemoryService

    return await MemoryService(db).update_preferences(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        automatic_capture_enabled=payload.automatic_capture_enabled,
        review_inferred_memories=payload.review_inferred_memories,
        memory_retrieval_enabled=payload.memory_retrieval_enabled,
    )


@router.patch("/memory/{memory_id}", response_model=MemoryFactSchema)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.service import MemoryService

    memory = await MemoryService(db).update_memory(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        memory_id=memory_id,
        value=payload.value,
        scope=payload.scope,
        tags=payload.tags,
        importance_score=payload.importance_score,
        confidence_score=payload.confidence_score,
        metadata_json=payload.metadata,
    )
    if memory is None:
        raise ApiError(code="MEMORY_NOT_FOUND", message="Memory not found.", status_code=404)
    return memory


@router.post("/memory/{memory_id}/approve", response_model=MemoryFactSchema)
async def approve_memory_candidate(
    memory_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.service import MemoryService

    memory = await MemoryService(db).approve_memory_candidate(
        tenant_id=auth.tenant_id, user_id=auth.user_id, memory_id=memory_id
    )
    if memory is None:
        raise ApiError(
            code="MEMORY_CANDIDATE_NOT_FOUND",
            message="Memory candidate not found.",
            status_code=404,
        )
    return memory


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
    from app.deepspace.services.instruction_discovery import (
        discover_workspace_instructions,
    )

    root = workspace_path or "."
    return {"instructions": discover_workspace_instructions(root)}
