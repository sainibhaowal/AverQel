from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.auth.repositories.users import UsersRepository
from app.auth.tenancy import require_request_tenant_id
from app.core.errors import ApiError
from app.documents.models.collection import (
    CollectionChatDelivery,
    CollectionChatMedia,
    DocumentCollection,
    UserPresence,
)
from app.documents.models.collection import (
    CollectionChatMessage as DBCollectionChatMessage,
)
from app.documents.models.collection_notification import CollectionNotification
from app.documents.models.collection_security import CollectionChatBlock, CollectionDevice
from app.documents.models.document import Document
from app.documents.repositories.collection_notifications import (
    CollectionNotificationsRepository,
)
from app.documents.repositories.collections import CollectionsRepository
from app.documents.schemas.collection import (
    CollectionDocumentAdd,
    CollectionDocumentRemove,
    CollectionInvitationRespond,
    CollectionInvitationResponse,
    CollectionNotificationResponse,
    CollectionPermissionAdd,
    CollectionPermissionRemove,
    CollectionPermissionResponse,
    DocumentCollectionCreate,
    DocumentCollectionResponse,
)
from app.documents.schemas.collection_chat import (
    CollectionChatMessage,
    CreateChatMessage,
)
from app.documents.schemas.collection_expiry import UpdateExpiryPayload
from app.documents.schemas.documents import DocumentMetadataResponse
from app.documents.services.collection_chat_encryption import (
    ChatEncryptionError,
    ChatEncryptionNotConfiguredError,
)
from app.documents.services.collection_chat_encryption import (
    open_for_read as open_chat_message,
)
from app.documents.services.collection_chat_encryption import (
    rotate_epoch as rotate_chat_epoch,
)
from app.documents.services.collection_chat_encryption import (
    seal_for_send as seal_chat_message,
)
from app.documents.services.collection_chat_encryption import (
    sender_label as chat_sender_label,
)
from app.documents.services.collection_chat_encryption import (
    shred_epochs as shred_chat_epochs,
)
from app.infra.database.session import get_db
from app.ingestion.services.parsing.extraction_quality import confidence_band
from app.notifications.models.user_notification_preference import UserNotificationPreference
from app.storage.models.storage_cleanup import StorageCleanupJob
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.system.services.cache_service import get_redis_client
from app.system.services.rate_limit_service import RateLimitService

logger = logging.getLogger(__name__)


def _enforce_tenant_scope(request_tenant_id: uuid.UUID, auth: AuthContext) -> None:
    if request_tenant_id != auth.tenant_id:
        raise ApiError(
            code="TENANT_SCOPE_MISMATCH",
            message="Requested tenant does not match authenticated tenant scope.",
            status_code=403,
        )


def _get_collection_or_404(
    *,
    repo: CollectionsRepository,
    tenant_id: uuid.UUID,
    collection_id: uuid.UUID,
) -> DocumentCollection:
    coll = repo.get_by_id(tenant_id=tenant_id, collection_id=collection_id)
    if coll is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    return coll


def _enforce_collection_admin(
    *,
    repo: CollectionsRepository,
    tenant_id: uuid.UUID,
    collection_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    permission = repo.get_user_permission(
        tenant_id=tenant_id,
        collection_id=collection_id,
        user_id=user_id,
    )
    if permission is not None and getattr(permission, "role", None) == "owner":
        return
    raise ApiError(
        code="FORBIDDEN",
        message="Owner access for this Qel Connect space is required.",
        status_code=403,
    )


def _enforce_collection_access(
    *,
    repo: CollectionsRepository,
    tenant_id: uuid.UUID,
    collection_id: uuid.UUID,
    user_id: uuid.UUID,
) -> str:
    permission = repo.get_user_permission(
        tenant_id=tenant_id,
        collection_id=collection_id,
        user_id=user_id,
    )
    if permission is None:
        raise ApiError(
            code="FORBIDDEN",
            message="You do not have access to this Qel Connect space.",
            status_code=403,
        )
    return str(getattr(permission, "role", "shared"))


def _enforce_collection_access_global(
    *,
    repo: CollectionsRepository,
    collection_id: uuid.UUID,
    user_id: uuid.UUID,
) -> str:
    permission = repo.get_user_permission_global(
        collection_id=collection_id,
        user_id=user_id,
    )
    if permission is None:
        raise ApiError(
            code="FORBIDDEN",
            message="You do not have access to this Qel Connect space.",
            status_code=403,
        )
    return str(getattr(permission, "role", "shared"))


def _collection_response(
    *,
    collection: DocumentCollection,
    requester_access_role: str,
    member_count: int,
    other_member_email: str | None = None,
    other_member_avatar: str | None = None,
) -> DocumentCollectionResponse:
    return DocumentCollectionResponse(
        id=collection.id,
        tenant_id=collection.tenant_id,
        name=collection.name,
        connection_code=collection.connection_code,
        other_member_email=other_member_email,
        other_member_avatar=other_member_avatar,
        description=collection.description,
        expiry_days=collection.expiry_days,
        requester_access_role=requester_access_role,
        member_count=member_count,
        security_epoch=collection.security_epoch,
        chat_encryption_enabled=bool(collection.chat_encryption_enabled),
        created_at=collection.created_at,
        updated_at=collection.updated_at,
    )


def _normalize_member_role(raw_role: str | None) -> str:
    if raw_role == "owner":
        return "owner"
    if raw_role in {"shared", "member"}:
        return "member"
    return "pending"


def _is_connected_role(raw_role: str | None) -> bool:
    return _normalize_member_role(raw_role) in {"owner", "member"}


def _user_has_collection_block(
    db: Session, *, collection_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    """Return whether this sender has a moderation block with another member."""
    return (
        db.query(CollectionChatBlock.id)
        .filter(
            CollectionChatBlock.collection_id == collection_id,
            or_(
                CollectionChatBlock.blocker_user_id == user_id,
                CollectionChatBlock.blocked_user_id == user_id,
            ),
        )
        .first()
        is not None
    )


def _active_device_ids(db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[str]:
    rows = (
        db.query(CollectionDevice.device_id)
        .filter(
            CollectionDevice.tenant_id == tenant_id,
            CollectionDevice.user_id == user_id,
            CollectionDevice.revoked_at.is_(None),
        )
        .all()
    )
    return [str(row[0]) for row in rows] or ["legacy"]


def _validate_media_reference(
    *,
    collection: DocumentCollection,
    media_id: str | None,
    media_object_key: str | None,
) -> tuple[uuid.UUID | None, str | None]:
    """Validate a client-provided media reference without trusting its path."""
    if not media_id and not media_object_key:
        return None, None
    try:
        parsed_media_id = uuid.UUID(str(media_id)) if media_id else None
    except (TypeError, ValueError):
        raise ApiError(
            code="VALIDATION_ERROR",
            message="The media reference is invalid.",
            status_code=422,
        ) from None
    if parsed_media_id is None or not media_object_key:
        raise ApiError(
            code="VALIDATION_ERROR",
            message="A media ID and storage reference must be supplied together.",
            status_code=422,
        )
    expected_prefix = f"{collection.tenant_id}/{parsed_media_id}/"
    normalized_key = str(media_object_key).replace("\\", "/")
    if not normalized_key.startswith(expected_prefix) or ".." in normalized_key.split("/"):
        raise ApiError(
            code="FORBIDDEN",
            message="The media object is not owned by this Qel Connect tenant.",
            status_code=403,
        )
    return parsed_media_id, normalized_key


def _require_complete_media_reference(
    *,
    is_media: bool,
    media_id: str | None,
    media_object_key: str | None,
    collection: DocumentCollection,
) -> tuple[uuid.UUID | None, str | None]:
    if is_media and (not media_id or not media_object_key):
        raise ApiError(
            code="VALIDATION_ERROR",
            message="Media messages require an uploaded media ID and storage reference.",
            status_code=422,
        )
    return _validate_media_reference(
        collection=collection,
        media_id=media_id,
        media_object_key=media_object_key,
    )


def _validate_registered_media(
    *,
    db: Session,
    collection: DocumentCollection,
    user_id: uuid.UUID,
    media_id: uuid.UUID | None,
    object_key: str | None,
) -> CollectionChatMedia | None:
    """Validate a new registry record while keeping legacy uploads readable."""
    if media_id is None or object_key is None:
        return None
    media = db.query(CollectionChatMedia).filter(CollectionChatMedia.id == media_id).first()
    if media is None:
        return None
    if (
        media.collection_id != collection.id
        or media.tenant_id != collection.tenant_id
        or media.uploaded_by_user_id != user_id
        or media.object_key != object_key
        or media.status not in {"uploaded", "attached"}
    ):
        raise ApiError(
            code="FORBIDDEN",
            message="The media object is not available to this Qel Connect member.",
            status_code=403,
        )
    return media


def _queue_media_cleanup(
    *,
    db: Session,
    collection: DocumentCollection,
    media_id: uuid.UUID | None,
    object_key: str | None,
    owner_user_id: uuid.UUID,
    bucket: str,
) -> None:
    if media_id is not None:
        media = db.query(CollectionChatMedia).filter(CollectionChatMedia.id == media_id).first()
        if media is not None and media.collection_id == collection.id:
            media.status = "cleanup_queued"
            media.attached_message_id = None
    if object_key:
        db.add(
            StorageCleanupJob(
                tenant_id=collection.tenant_id,
                owner_user_id=owner_user_id,
                bucket=bucket,
                object_key=object_key,
            )
        )


def _resolve_other_member_email(
    *,
    repo: CollectionsRepository,
    users_repo: UsersRepository,
    collection_id: uuid.UUID,
    requester_user_id: uuid.UUID,
) -> str | None:
    permissions = repo.get_permissions_global(collection_id=collection_id)
    for permission in permissions:
        if permission.user_id == requester_user_id:
            continue
        if not _is_connected_role(getattr(permission, "role", None)):
            continue
        user = users_repo.get_by_id_global(permission.user_id)
        if user is not None:
            return user.email
    return None


def _resolve_other_member_avatar(
    *,
    repo: CollectionsRepository,
    users_repo: UsersRepository,
    collection_id: uuid.UUID,
    requester_user_id: uuid.UUID,
) -> str | None:
    permissions = repo.get_permissions_global(collection_id=collection_id)
    for permission in permissions:
        if permission.user_id == requester_user_id:
            continue
        if not _is_connected_role(getattr(permission, "role", None)):
            continue
        user = users_repo.get_by_id_global(permission.user_id)
        if user is not None:
            return user.avatar
    return None


def _generate_connection_code(repo: CollectionsRepository) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(10):
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        if repo.get_by_connection_code_global(connection_code=code) is None:
            return code
    raise ApiError(
        code="INTERNAL_SERVER_ERROR",
        message="Failed to generate a unique Qel Connect ID.",
        status_code=500,
    )


def _document_metadata_response(doc: Document) -> DocumentMetadataResponse:
    return DocumentMetadataResponse(
        document_id=doc.id,
        status=doc.status,
        processing_progress=doc.processing_progress,
        quarantined=doc.quarantined,
        information_yield=doc.information_yield,
        extraction_method=doc.extraction_method,
        extraction_coverage_score=doc.extraction_coverage_score,
        extraction_ocr_used=doc.extraction_ocr_used,
        extraction_vision_used=doc.extraction_vision_used,
        extraction_warnings=list(doc.extraction_warnings or []),
        extraction_confidence_band=confidence_band(doc.extraction_coverage_score),
        filename=doc.filename,
        content_type=doc.content_type,
        size_bytes=doc.size_bytes,
        sha256_hash=doc.sha256_hash,
        storage_bucket=doc.storage_bucket,
        storage_object_key=doc.storage_object_key,
        version=doc.version,
        parent_document_id=doc.parent_document_id,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _notification_response(
    item: CollectionNotification,
) -> CollectionNotificationResponse:
    return CollectionNotificationResponse(
        id=item.id,
        collection_id=item.collection_id,
        collection_name=item.collection_name,
        event_type=item.event_type,
        message=item.message,
        created_at=item.created_at,
        read_at=item.read_at,
    )


def _create_collection_notification(
    *,
    notifications_repo: CollectionNotificationsRepository,
    recipient_user_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    collection_id: uuid.UUID | None,
    collection_name: str,
    event_type: str,
    message: str,
    idempotency_key: str | None = None,
) -> None:
    notifications_repo.create(
        CollectionNotification(
            recipient_user_id=recipient_user_id,
            actor_user_id=actor_user_id,
            collection_id=collection_id,
            collection_name=collection_name,
            event_type=event_type,
            idempotency_key=idempotency_key
            or hashlib.sha256(
                "|".join(
                    [
                        str(recipient_user_id),
                        str(actor_user_id or ""),
                        str(collection_id or ""),
                        collection_name,
                        event_type,
                        message,
                    ]
                ).encode("utf-8")
            ).hexdigest(),
            message=message,
        )
    )


def _maybe_rotate_chat_epoch(db: Session, *, collection: DocumentCollection, reason: str) -> None:
    """Rotate the sealed-chat epoch when encryption is enabled.

    No-op for plaintext collections. When encryption is enabled but the
    deployment keyring is missing, rotation is skipped with a warning and
    sends keep failing closed until the keyring is restored.
    """
    if not bool(getattr(collection, "chat_encryption_enabled", False)):
        return
    try:
        rotate_chat_epoch(db, collection=collection, reason=reason)
    except ChatEncryptionNotConfiguredError:
        logger.warning(
            "Skipping sealed-chat rotation for collection %s: chat keyring is not configured",
            collection.id,
        )


def _record_collection_security_change(
    *,
    db: Session,
    repo: CollectionsRepository,
    notifications_repo: CollectionNotificationsRepository,
    collection: DocumentCollection,
    actor_user_id: uuid.UUID,
    excluded_user_ids: set[uuid.UUID] | None = None,
) -> None:
    """Advance the membership epoch and notify remaining members.

    This is an auditable security boundary: collections with sealed chat
    enabled also rotate to a fresh chat epoch, so removed members' epoch
    exposure ends at rotation. Plaintext collections only advance the
    membership counter.
    """
    collection.security_epoch = int(collection.security_epoch or 0) + 1
    _maybe_rotate_chat_epoch(db, collection=collection, reason="membership-change")
    excluded = excluded_user_ids or set()
    for permission in repo.get_permissions_global(collection_id=collection.id):
        if permission.user_id == actor_user_id or permission.user_id in excluded:
            continue
        if not _is_connected_role(getattr(permission, "role", None)):
            continue
        _create_collection_notification(
            notifications_repo=notifications_repo,
            recipient_user_id=permission.user_id,
            actor_user_id=actor_user_id,
            collection_id=collection.id,
            collection_name=collection.name,
            event_type="collection_security_changed",
            idempotency_key=f"collection-security:{collection.id}:{collection.security_epoch}:{permission.user_id}",
            message=(
                f'Security membership changed for "{collection.name}". '
                f"Verify trusted devices before sharing new messages (epoch {collection.security_epoch})."
            ),
        )


import json  # noqa: E402


class CollectionBroadcastManager:
    stream_prefix = "averqel:collection-events:v1"

    def __init__(self) -> None:
        self.active_connections: dict[str, set[WebSocket]] = {}
        self.active_connection_users: dict[str, dict[str, int]] = {}
        self.redis_tasks: dict[str, asyncio.Task] = {}
        # Delayed client init until get_settings is available
        self._redis_client = None

    @property
    def redis_client(self):
        if self._redis_client is None:
            from app.core.config import get_settings

            self._redis_client = aioredis.from_url(get_settings().redis_url, decode_responses=True)
        return self._redis_client

    async def connect(
        self,
        collection_id: str,
        websocket: WebSocket,
        *,
        user_id: uuid.UUID,
        max_connections: int,
    ) -> bool:
        user_key = str(user_id)
        users = self.active_connection_users.setdefault(collection_id, {})
        if users.get(user_key, 0) >= max(1, max_connections):
            await websocket.close(code=4429)
            return False
        redis_counter_key = f"averqel:collection-ws:v1:{collection_id}:{user_key}"
        redis_counted = False
        try:
            redis_count = int(
                await asyncio.wait_for(self.redis_client.incr(redis_counter_key), 1.0)
            )
            redis_counted = True
            if redis_count == 1:
                await self.redis_client.expire(redis_counter_key, 3600)
            if redis_count > max(1, max_connections):
                await self.redis_client.decr(redis_counter_key)
                await websocket.close(code=4429)
                return False
        except Exception:  # noqa: BLE001
            # Keep the local guard as a safe fallback when Redis is unavailable;
            # the durable global guard is restored automatically on reconnect.
            logger.warning("Global collection WebSocket limit unavailable", exc_info=True)
        await websocket.accept()
        if collection_id not in self.active_connections:
            self.active_connections[collection_id] = set()
            task = asyncio.create_task(self._redis_subscribe_loop(collection_id))
            self.redis_tasks[collection_id] = task
        self.active_connections[collection_id].add(websocket)
        users[user_key] = users.get(user_key, 0) + 1
        websocket.state.collection_user_id = user_key
        websocket.state.collection_redis_counter_key = redis_counter_key if redis_counted else None
        return True

    async def disconnect(self, collection_id: str, websocket: WebSocket) -> None:
        if collection_id in self.active_connections:
            self.active_connections[collection_id].discard(websocket)
            user_key = str(getattr(websocket.state, "collection_user_id", ""))
            redis_counter_key = getattr(websocket.state, "collection_redis_counter_key", None)
            if redis_counter_key:
                try:
                    await self.redis_client.decr(redis_counter_key)
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Global collection WebSocket counter release failed", exc_info=True
                    )
            users = self.active_connection_users.get(collection_id)
            if users is not None and user_key:
                count = users.get(user_key, 0) - 1
                if count > 0:
                    users[user_key] = count
                else:
                    users.pop(user_key, None)
            if not self.active_connections[collection_id]:
                del self.active_connections[collection_id]
                self.active_connection_users.pop(collection_id, None)
                task = self.redis_tasks.pop(collection_id, None)
                if task:
                    task.cancel()

    def has_user_connection(self, user_id: uuid.UUID) -> bool:
        user_key = str(user_id)
        return any(user_key in users for users in self.active_connection_users.values())

    async def publish_event(self, collection_id: str, event_type: str, data: dict) -> None:
        event = {
            "type": event_type,
            "data": data,
            "event_id": str(uuid.uuid4()),
            "occurred_at": datetime.now(UTC).isoformat(),
        }
        payload = json.dumps(event, separators=(",", ":"))
        try:
            event_cursor = await self.redis_client.xadd(
                f"{self.stream_prefix}:{collection_id}",
                {"payload": payload},
                maxlen=10_000,
                approximate=True,
            )
            event["event_cursor"] = str(event_cursor)
            payload = json.dumps(event, separators=(",", ":"))
        except Exception:  # noqa: BLE001
            # Pub/Sub remains the low-latency path; REST history is the source
            # of truth if Redis persistence is temporarily unavailable.
            logger.warning("Collection event replay stream unavailable", exc_info=True)
        await self.redis_client.publish(f"collection_room:{collection_id}", payload)

    async def replay_events(self, collection_id: str, cursor: str) -> list[tuple[str, dict]]:
        if not cursor or cursor == "$":
            return []
        batches = await self.redis_client.xread(
            {f"{self.stream_prefix}:{collection_id}": cursor}, count=100
        )
        events: list[tuple[str, dict]] = []
        for _stream, entries in batches or []:
            for entry_id, fields in entries:
                try:
                    payload = json.loads(str(fields.get("payload") or ""))
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if isinstance(payload, dict) and isinstance(payload.get("type"), str):
                    events.append((str(entry_id), payload))
        return events

    async def _redis_subscribe_loop(self, collection_id: str) -> None:
        pubsub = self.redis_client.pubsub()
        await pubsub.subscribe(f"collection_room:{collection_id}")
        try:
            async for message in pubsub.listen():
                if message and message.get("type") == "message":
                    payload = message.get("data")
                    if payload:
                        connections = self.active_connections.get(collection_id, set())
                        if connections:
                            tasks = [
                                asyncio.create_task(conn.send_text(payload))
                                for conn in list(connections)
                            ]
                            if tasks:
                                await asyncio.gather(*tasks, return_exceptions=True)
        except asyncio.CancelledError:
            await pubsub.unsubscribe(f"collection_room:{collection_id}")
            await pubsub.close()
        except Exception:
            logger.exception(f"Error in Redis subscription loop for collection {collection_id}")
            await asyncio.sleep(2)
            if collection_id in self.active_connections:
                task = asyncio.create_task(self._redis_subscribe_loop(collection_id))
                self.redis_tasks[collection_id] = task


broadcast_manager = CollectionBroadcastManager()

from app.core.config import Settings, get_settings  # noqa: E402
from app.deepspace.api.chats import _authenticate_websocket_auth_context  # noqa: E402


def _chat_message_response(
    *,
    db: Session,
    collection: DocumentCollection,
    db_msg: DBCollectionChatMessage,
    user_email: str,
    user_avatar: str | None = None,
    receipts: list[dict[str, str | None]] | None = None,
) -> CollectionChatMessage:
    """Build the API view of one chat row, unsealing sealed rows for members."""
    if bool(getattr(db_msg, "is_encrypted", False)):
        try:
            text = open_chat_message(db, collection=collection, db_message=db_msg)
        except ChatEncryptionError as exc:
            raise ApiError(
                code="CHAT_DECRYPTION_FAILED",
                message="This message cannot be opened with the current chat keys.",
                status_code=500,
            ) from exc
    else:
        text = db_msg.message
    return CollectionChatMessage(
        id=str(db_msg.id),
        collection_id=str(db_msg.collection_id),
        user_id=str(db_msg.user_id),
        user_email=user_email,
        user_avatar=user_avatar,
        message=text,
        client_message_id=db_msg.client_message_id,
        status=db_msg.status,
        is_media=db_msg.is_media,
        media_mime_type=db_msg.media_mime_type,
        media_id=str(db_msg.media_id) if db_msg.media_id else None,
        media_object_key=db_msg.media_object_key,
        reactions=db_msg.reactions,
        receipts=receipts or [],
        is_encrypted=bool(getattr(db_msg, "is_encrypted", False)),
        crypto_epoch=int(getattr(db_msg, "crypto_epoch", 0) or 0),
        created_at=db_msg.created_at.isoformat(),
    )


def _chat_idempotency_conflict(
    *,
    existing: DBCollectionChatMessage,
    collection: DocumentCollection,
    payload_message: str,
    payload_hash: str | None,
    is_media: bool,
    media_object_key: str | None,
) -> bool:
    """Compare a replayed send against the stored row without leaking plaintext."""
    if bool(getattr(existing, "is_encrypted", False)):
        if payload_hash is None or existing.message_hash != payload_hash:
            return True
    elif existing.message != payload_message:
        return True
    return existing.is_media != is_media or existing.media_object_key != media_object_key


from fastapi import File, UploadFile  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402

from app.storage.services.storage_service import StorageService  # noqa: E402


def _require_collection_owner(
    *, repo: CollectionsRepository, collection_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    role = _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=user_id,
    )
    if _normalize_member_role(role) != "owner":
        raise ApiError(
            code="FORBIDDEN",
            message="Only the Qel Connect owner can manage sealed chat.",
            status_code=403,
        )


router = APIRouter(prefix="/collections", tags=["collections"])

__all__ = [
    "router",
    "APIRouter",
    "ApiError",
    "AuthContext",
    "ChatEncryptionError",
    "ChatEncryptionNotConfiguredError",
    "CollectionBroadcastManager",
    "CollectionChatBlock",
    "CollectionChatDelivery",
    "CollectionChatMedia",
    "CollectionChatMessage",
    "CollectionDevice",
    "CollectionDocumentAdd",
    "CollectionDocumentRemove",
    "CollectionInvitationRespond",
    "CollectionInvitationResponse",
    "CollectionNotification",
    "CollectionNotificationResponse",
    "CollectionNotificationsRepository",
    "CollectionPermissionAdd",
    "CollectionPermissionRemove",
    "CollectionPermissionResponse",
    "CollectionsRepository",
    "CreateChatMessage",
    "DBCollectionChatMessage",
    "Depends",
    "Document",
    "DocumentCollection",
    "DocumentCollectionCreate",
    "DocumentCollectionResponse",
    "DocumentMetadataResponse",
    "File",
    "IntegrityError",
    "Query",
    "RateLimitService",
    "Response",
    "Session",
    "Settings",
    "StorageCleanupJob",
    "StorageLifecycleService",
    "StorageService",
    "StreamingResponse",
    "UTC",
    "UpdateExpiryPayload",
    "UploadFile",
    "UserNotificationPreference",
    "UserPresence",
    "UsersRepository",
    "WebSocket",
    "WebSocketDisconnect",
    "_active_device_ids",
    "_authenticate_websocket_auth_context",
    "_chat_idempotency_conflict",
    "_chat_message_response",
    "_collection_response",
    "_create_collection_notification",
    "_document_metadata_response",
    "_enforce_collection_access",
    "_enforce_collection_access_global",
    "_enforce_collection_admin",
    "_enforce_tenant_scope",
    "_generate_connection_code",
    "_get_collection_or_404",
    "_is_connected_role",
    "_maybe_rotate_chat_epoch",
    "_normalize_member_role",
    "_notification_response",
    "_queue_media_cleanup",
    "_record_collection_security_change",
    "_require_collection_owner",
    "_require_complete_media_reference",
    "_resolve_other_member_avatar",
    "_resolve_other_member_email",
    "_user_has_collection_block",
    "_validate_media_reference",
    "_validate_registered_media",
    "aioredis",
    "asyncio",
    "broadcast_manager",
    "chat_sender_label",
    "confidence_band",
    "datetime",
    "get_auth_context",
    "get_db",
    "get_redis_client",
    "get_settings",
    "hashlib",
    "json",
    "logger",
    "logging",
    "open_chat_message",
    "or_",
    "require_permissions",
    "require_request_tenant_id",
    "rotate_chat_epoch",
    "seal_chat_message",
    "secrets",
    "select",
    "shred_chat_epochs",
    "uuid",
]
