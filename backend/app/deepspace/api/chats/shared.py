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
from app.deepspace.models.chat.queued_turn import DeepSpaceQueuedTurn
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
from app.deepspace.services.chat.chat_service import sse
from app.deepspace.services.chat.reasoning_privacy import (
    REASONING_REDACTION_VERSION,
    redact_reasoning_text,
)
from app.deepspace.services.chat.run_events import (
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
from app.deepspace.services.chat.turn_queue import (
    QUEUEABLE_STATUSES,
    DeepSpaceTurnQueueStore,
    QueueTurnEditConflictError,
    QueueTurnNotEditableError,
)
from app.deepspace.services.context.context_cache import DeepSpaceContextCache
from app.deepspace.services.runtime.runtime_store import DeepSpaceRuntimeStore
from app.deepspace.workers.tasks import (
    dispatch_deepspace_turn_queue,
    run_deepspace_task,
)
from app.infra.database.session import (
    get_db,
    managed_db_session,
    set_db_tenant_context,
)
from app.providers.services.catalog.reasoning_capabilities import (
    normalize_reasoning_effort_value,
)
from app.query.services.generation.visual_blocks import validate_visual_block_payload
from app.realtime.services.event_bus import publish_event
from app.storage.models.storage_lifecycle import (
    StorageArchiveManifest,
    StorageLifecycleItem,
)
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import StorageQuotaExceededError
from app.system.services.cache_service import get_redis_client
from app.system.services.rate_limit_service import RateLimitService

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


router = APIRouter(prefix="/deepspace/chats", tags=["deepspace-chats"])

__all__ = [
    "router",
    "APIRouter",
    "API_KEY_PREFIX",
    "Annotated",
    "Any",
    "ApiError",
    "ApprovalDecisionRequest",
    "AsyncIterator",
    "AuthContext",
    "BrowserApprovalError",
    "BrowserAutomationService",
    "BulkDeleteRequest",
    "CONVERSATION_KIND",
    "ChatHistoryResponse",
    "ConversationAppendContentRequest",
    "ConversationCreateRequest",
    "ConversationListResponse",
    "ConversationPermissionsUpdate",
    "ConversationRetentionProtectionRequest",
    "ConversationRetentionSchema",
    "ConversationSchema",
    "ConversationUpdate",
    "DeepSpaceChatRepository",
    "DeepSpaceContextCache",
    "DeepSpaceQueuedTurn",
    "DeepSpaceRequestMetricsRepository",
    "DeepSpaceRuntimeStore",
    "DeepSpaceTurnQueueStore",
    "Depends",
    "EditAndRegenerateRequest",
    "ForkConversationRequest",
    "MemoryFactSchema",
    "MemoryPreferencesSchema",
    "MemoryPreferencesUpdateRequest",
    "MemoryRetentionReportSchema",
    "MemoryUpdateRequest",
    "MemoryWriteRequest",
    "MessageEditRequest",
    "MessageSchema",
    "MessageVersionSchema",
    "OperationalError",
    "QUEUEABLE_STATUSES",
    "Query",
    "QueueStateSchema",
    "QueueTurnEditConflictError",
    "QueueTurnEditRequest",
    "QueueTurnNotEditableError",
    "QueueTurnRequest",
    "QueuedTurnSchema",
    "REASONING_REDACTION_VERSION",
    "RateLimitService",
    "RegenerateRequest",
    "Request",
    "Response",
    "RetryFailedTurnRequest",
    "RevertConversationRequest",
    "SSE_HEADERS",
    "Session",
    "Settings",
    "StorageArchiveManifest",
    "StorageLifecycleItem",
    "StorageLifecycleService",
    "StorageQuotaExceededError",
    "StreamingResponse",
    "UTC",
    "VisualBlockUpdateRequest",
    "_MERMAID_FENCE_CONTENT_RE",
    "_VISUAL_FENCE_CONTENT_RE",
    "_attachment_file_ids",
    "_authenticate_websocket_auth_context",
    "_client_owned_note_rpc",
    "_conversation_retention_item",
    "_conversation_retention_response",
    "_dispatch_deepspace_queue",
    "_format_updated_visual_fence",
    "_history_message_sort_key",
    "_include_newer_server_recovery_copy",
    "_nonnegative_revision",
    "_publish_conversation_event",
    "_record_cancellation_marker",
    "_regeneration_source_snapshot",
    "_replace_visual_fence_content",
    "_require_websocket_permissions",
    "_safe_history_metadata",
    "_serialize_message",
    "_source_block_matches_fence",
    "_source_visual_block_revision",
    "_stable_block_id",
    "_stream_deepspace_chat_payload",
    "_sync_client_owned_note_mirror",
    "_timestamp_is_after",
    "_timestamp_milliseconds",
    "_write_client_owned_note",
    "aioredis",
    "asyncio",
    "build_auth_context_from_api_key",
    "build_auth_context_from_jwt",
    "cancellation_key",
    "channel_name",
    "datetime",
    "decode_access_token",
    "decode_live_event",
    "dispatch_deepspace_turn_queue",
    "event_name_from_frame",
    "frames_after",
    "get_auth_context",
    "get_db",
    "get_redis_client",
    "get_settings",
    "is_admin_role",
    "is_terminal_event",
    "json",
    "latest_sequence",
    "load_events",
    "load_events_for_requests",
    "logger",
    "logging",
    "managed_db_session",
    "monotonic",
    "normalize_reasoning_effort_value",
    "publish_event",
    "re",
    "redact_reasoning_text",
    "require_permissions",
    "resolve_permissions",
    "run_deepspace_task",
    "select",
    "set_db_tenant_context",
    "sse",
    "time",
    "timeline_events",
    "uuid",
    "validate_visual_block_payload",
]
