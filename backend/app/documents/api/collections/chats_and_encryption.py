"""Collections API — routes part 3 (10 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.collections.shared import (
    UTC,
    ApiError,
    AuthContext,
    ChatEncryptionError,
    ChatEncryptionNotConfiguredError,
    CollectionChatDelivery,
    CollectionChatMedia,
    CollectionChatMessage,
    CollectionsRepository,
    CreateChatMessage,
    DBCollectionChatMessage,
    DocumentCollectionResponse,
    File,
    IntegrityError,
    Query,
    RateLimitService,
    Response,
    Session,
    StorageLifecycleService,
    StorageService,
    StreamingResponse,
    UpdateExpiryPayload,
    UploadFile,
    UserPresence,
    UsersRepository,
    _active_device_ids,
    _chat_idempotency_conflict,
    _chat_message_response,
    _collection_response,
    _enforce_collection_access_global,
    _is_connected_role,
    _normalize_member_role,
    _queue_media_cleanup,
    _require_collection_owner,
    _require_complete_media_reference,
    _user_has_collection_block,
    _validate_registered_media,
    broadcast_manager,
    chat_sender_label,
    datetime,
    get_auth_context,
    get_db,
    get_settings,
    open_chat_message,
    rotate_chat_epoch,
    router,
    seal_chat_message,
    shred_chat_epochs,
    uuid,
)


@router.get("/{collection_id}/chats", response_model=list[CollectionChatMessage])
def get_collection_chats(
    collection_id: uuid.UUID,
    response: Response,
    limit: int = Query(default=100, ge=1, le=200),
    before: datetime | None = Query(default=None),  # noqa: B008
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionChatMessage]:
    repo = CollectionsRepository(db)
    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection and collection.expiry_days > 0:
        from datetime import timedelta

        from app.documents.models.collection import (
            CollectionChatMessage as DBCollectionChatMessage,
        )

        cutoff = datetime.now(UTC) - timedelta(days=collection.expiry_days)
        expired_messages = (
            db.query(DBCollectionChatMessage)
            .filter(
                DBCollectionChatMessage.collection_id == collection_id,
                DBCollectionChatMessage.created_at < cutoff,
            )
            .all()
        )
        for message in expired_messages:
            _queue_media_cleanup(
                db=db,
                collection=collection,
                media_id=message.media_id,
                object_key=message.media_object_key,
                owner_user_id=message.user_id,
                bucket=get_settings().minio_bucket,
            )
            db.delete(message)
        db.commit()

    page_limit = max(1, min(limit, 200))
    db_messages = repo.list_chat_messages(
        collection_id=collection_id,
        limit=page_limit + 1,
        before=before,
    )
    has_more = len(db_messages) > page_limit
    if has_more:
        db_messages = db_messages[1:]
        response.headers["X-Chat-Has-More"] = "true"
        response.headers["X-Chat-Next-Cursor"] = db_messages[0][0].created_at.isoformat()
    else:
        response.headers["X-Chat-Has-More"] = "false"
    message_ids = [message.id for message, _email, _avatar in db_messages]
    receipts_by_message: dict[uuid.UUID, list[dict[str, str | None]]] = {}
    if message_ids:
        receipt_rows = (
            db.query(CollectionChatDelivery)
            .filter(
                CollectionChatDelivery.collection_id == collection_id,
                CollectionChatDelivery.message_id.in_(message_ids),
            )
            .all()
        )
        for receipt in receipt_rows:
            receipts_by_message.setdefault(receipt.message_id, []).append(
                {
                    "user_id": str(receipt.user_id),
                    "device_id": receipt.device_id,
                    "status": receipt.status,
                    "delivered_at": (
                        receipt.delivered_at.isoformat() if receipt.delivered_at else None
                    ),
                    "read_at": receipt.read_at.isoformat() if receipt.read_at else None,
                }
            )
    responses: list[CollectionChatMessage] = []
    for msg, email, avatar in db_messages:
        if bool(getattr(msg, "is_encrypted", False)):
            if collection is None:
                raise ApiError(
                    code="CHAT_DECRYPTION_FAILED",
                    message="Stored chat history cannot be opened with the current chat keys.",
                    status_code=500,
                )
            try:
                text = open_chat_message(db, collection=collection, db_message=msg)
            except ChatEncryptionError as exc:
                raise ApiError(
                    code="CHAT_DECRYPTION_FAILED",
                    message="Stored chat history cannot be opened with the current chat keys.",
                    status_code=500,
                ) from exc
        else:
            text = msg.message
        responses.append(
            CollectionChatMessage(
                id=str(msg.id),
                collection_id=str(msg.collection_id),
                user_id=str(msg.user_id),
                user_email=email,
                user_avatar=avatar,
                message=text,
                client_message_id=msg.client_message_id,
                status=msg.status,
                is_media=msg.is_media,
                media_mime_type=msg.media_mime_type,
                media_id=str(msg.media_id) if msg.media_id else None,
                media_object_key=msg.media_object_key,
                reactions=msg.reactions,
                receipts=receipts_by_message.get(msg.id, []),
                is_encrypted=bool(getattr(msg, "is_encrypted", False)),
                crypto_epoch=int(getattr(msg, "crypto_epoch", 0) or 0),
                created_at=msg.created_at.isoformat(),
            )
        )
    return responses


@router.post("/{collection_id}/chats", response_model=CollectionChatMessage)
async def create_collection_chat(
    collection_id: uuid.UUID,
    payload: CreateChatMessage,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CollectionChatMessage:
    repo = CollectionsRepository(db)
    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND", message="Qel Connect not found.", status_code=404
        )
    if _user_has_collection_block(db, collection_id=collection_id, user_id=auth.user_id):
        raise ApiError(
            code="CHAT_BLOCKED",
            message="Messaging is unavailable because a Qel Connect member is blocked.",
            status_code=403,
        )
    settings = get_settings()
    RateLimitService(settings).enforce_counter(
        key=f"rate_limit:collection_chat:{auth.user_id}:{collection_id}",
        limit=settings.collection_ws_messages_per_user_per_minute,
        window_seconds=60,
        scope="collection_chat",
    )
    users_repo = UsersRepository(db)
    user = users_repo.get_by_id_global(auth.user_id)
    user_email = user.email if user else "anonymous@averqel.com"
    user_avatar = user.avatar if user else None

    chat_encrypted = bool(getattr(collection, "chat_encryption_enabled", False))
    payload_hash: str | None = None
    if chat_encrypted:
        from app.documents.services.collection_chat_crypto import (
            plaintext_hash as _plaintext_hash,
        )

        payload_hash = _plaintext_hash(payload.message)

    media_id, media_object_key = _require_complete_media_reference(
        collection=collection,
        is_media=payload.is_media,
        media_id=payload.media_id,
        media_object_key=payload.media_object_key,
    )
    registered_media = _validate_registered_media(
        db=db,
        collection=collection,
        user_id=auth.user_id,
        media_id=media_id,
        object_key=media_object_key,
    )
    if payload.client_message_id:
        existing = (
            db.query(DBCollectionChatMessage)
            .filter(
                DBCollectionChatMessage.collection_id == collection_id,
                DBCollectionChatMessage.user_id == auth.user_id,
                DBCollectionChatMessage.client_message_id == payload.client_message_id,
            )
            .first()
        )
        if existing is not None:
            if _chat_idempotency_conflict(
                existing=existing,
                collection=collection,
                payload_message=payload.message,
                payload_hash=payload_hash,
                is_media=payload.is_media,
                media_object_key=media_object_key,
            ):
                raise ApiError(
                    code="IDEMPOTENCY_CONFLICT",
                    message="This client message ID was already used for different content.",
                    status_code=409,
                )
            return _chat_message_response(
                db=db,
                collection=collection,
                db_msg=existing,
                user_email=user_email,
                user_avatar=user_avatar,
            )

    stored_message = payload.message
    crypto_epoch = 0
    crypto_idx = 0
    message_hash = payload_hash
    if chat_encrypted:
        try:
            sealed = seal_chat_message(
                db,
                collection=collection,
                sender=chat_sender_label(user_id=auth.user_id, device_id=None),
                plaintext=payload.message,
            )
        except ChatEncryptionNotConfiguredError as exc:
            raise ApiError(
                code="CHAT_ENCRYPTION_UNAVAILABLE",
                message="Sealed chat is enabled but encryption is not configured on this deployment.",
                status_code=503,
            ) from exc
        except ChatEncryptionError as exc:
            raise ApiError(
                code="CHAT_ENCRYPTION_FAILED",
                message="The message could not be sealed.",
                status_code=500,
            ) from exc
        stored_message = sealed.envelope
        crypto_epoch = sealed.epoch
        crypto_idx = sealed.idx
        message_hash = sealed.message_hash

    db_msg = DBCollectionChatMessage(
        id=uuid.uuid4(),
        collection_id=collection_id,
        user_id=auth.user_id,
        message=stored_message,
        client_message_id=payload.client_message_id,
        is_media=payload.is_media,
        media_mime_type=payload.media_mime_type,
        media_id=media_id,
        media_object_key=media_object_key,
        is_encrypted=chat_encrypted,
        crypto_epoch=crypto_epoch,
        crypto_idx=crypto_idx,
        message_hash=message_hash,
    )
    try:
        repo.create_chat_message(chat_message=db_msg)
        db.commit()
    except IntegrityError:
        db.rollback()
        if payload.client_message_id is None:
            raise
        existing = (
            db.query(DBCollectionChatMessage)
            .filter(
                DBCollectionChatMessage.collection_id == collection_id,
                DBCollectionChatMessage.user_id == auth.user_id,
                DBCollectionChatMessage.client_message_id == payload.client_message_id,
            )
            .first()
        )
        if existing is None:
            raise
        if _chat_idempotency_conflict(
            existing=existing,
            collection=collection,
            payload_message=payload.message,
            payload_hash=payload_hash,
            is_media=payload.is_media,
            media_object_key=media_object_key,
        ):
            raise ApiError(
                code="IDEMPOTENCY_CONFLICT",
                message="This client message ID was already used for different content.",
                status_code=409,
            ) from None
        db_msg = existing
        return _chat_message_response(
            db=db,
            collection=collection,
            db_msg=existing,
            user_email=user_email,
            user_avatar=user_avatar,
        )

    for permission in repo.get_permissions_global(collection_id=collection_id):
        if permission.user_id != auth.user_id and _is_connected_role(
            getattr(permission, "role", None)
        ):
            for member_device_id in _active_device_ids(
                db, tenant_id=collection.tenant_id, user_id=permission.user_id
            ):
                db.add(
                    CollectionChatDelivery(
                        message_id=db_msg.id,
                        collection_id=collection_id,
                        user_id=permission.user_id,
                        device_id=member_device_id,
                    )
                )
    if registered_media is not None:
        registered_media.status = "attached"
        registered_media.attached_message_id = db_msg.id
    db.commit()

    response = _chat_message_response(
        db=db,
        collection=collection,
        db_msg=db_msg,
        user_email=user_email,
        user_avatar=user.avatar if user else None,
    )

    # Broadcasts never carry plaintext for sealed collections; members fetch
    # the opened message over the authenticated API.
    broadcast_message = "" if response.is_encrypted else response.message
    msg_payload = {
        "id": response.id,
        "collection_id": response.collection_id,
        "user_id": response.user_id,
        "user_email": user_email,
        "user_avatar": user.avatar if user else None,
        "message": broadcast_message,
        "client_message_id": response.client_message_id,
        "status": response.status,
        "is_media": response.is_media,
        "media_mime_type": response.media_mime_type,
        "media_id": response.media_id,
        "media_object_key": response.media_object_key,
        "reactions": response.reactions,
        "is_encrypted": response.is_encrypted,
        "crypto_epoch": response.crypto_epoch,
        "created_at": response.created_at,
    }

    await broadcast_manager.publish_event(str(collection_id), "new_message", msg_payload)

    return response


@router.post("/{collection_id}/chats/media")
async def upload_collection_chat_media(
    collection_id: uuid.UUID,
    file: UploadFile = File(...),  # noqa: B008
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if not collection:
        raise ApiError(code="NOT_FOUND", message="Qel Connect not found")

    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )

    settings = get_settings()
    RateLimitService(settings).enforce_counter(
        key=f"rate_limit:collection_media:{auth.user_id}:{collection_id}",
        limit=settings.rate_limit_upload_per_user_per_5_minutes,
        window_seconds=300,
        scope="collection_media_upload",
    )
    storage = StorageService(settings)
    content_type = (
        (file.content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    )
    allowed_types = {item.lower() for item in settings.upload_allowed_mime_types}
    if content_type not in allowed_types:
        raise ApiError(
            code="UNSUPPORTED_MEDIA_TYPE",
            message="This media type is not allowed for Qel Connect chat uploads.",
            status_code=415,
            details={"content_type": content_type},
        )
    declared_length = file.headers.get("content-length")
    try:
        declared_size = int(declared_length) if declared_length else None
    except ValueError:
        raise ApiError(
            code="VALIDATION_ERROR",
            message="The media content length is invalid.",
            status_code=422,
        ) from None
    if declared_size is not None and declared_size > settings.upload_max_bytes:
        raise ApiError(
            code="PAYLOAD_TOO_LARGE",
            message="Qel Connect media exceeds the configured upload limit.",
            status_code=413,
        )
    file_bytes = await file.read(settings.upload_max_bytes + 1)
    if len(file_bytes) > settings.upload_max_bytes:
        raise ApiError(
            code="PAYLOAD_TOO_LARGE",
            message="Qel Connect media exceeds the configured upload limit.",
            status_code=413,
        )

    media_id = uuid.uuid4()
    stored_obj = storage.put_bytes(
        tenant_id=collection.tenant_id,
        document_id=media_id,
        filename=file.filename or "media",
        content_type=content_type,
        payload=file_bytes,
    )
    try:
        db.add(
            CollectionChatMedia(
                id=media_id,
                collection_id=collection_id,
                tenant_id=collection.tenant_id,
                uploaded_by_user_id=auth.user_id,
                object_key=stored_obj.object_key,
                bucket=stored_obj.bucket,
                content_type=content_type,
                size_bytes=len(file_bytes),
            )
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _queue_media_cleanup(
            db=db,
            collection=collection,
            media_id=None,
            object_key=stored_obj.object_key,
            owner_user_id=auth.user_id,
            bucket=stored_obj.bucket,
        )
        db.commit()
        raise ApiError(
            code="MEDIA_REGISTRATION_FAILED",
            message="The uploaded media could not be registered safely.",
            status_code=500,
        ) from exc

    return {
        "media_id": str(media_id),
        "filename": file.filename,
        "object_key": stored_obj.object_key,
        "bucket": stored_obj.bucket,
    }


@router.get("/{collection_id}/chats/media/{media_id}/{filename}")
async def download_collection_chat_media(
    collection_id: uuid.UUID,
    media_id: uuid.UUID,
    filename: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if not collection:
        raise ApiError(code="NOT_FOUND", message="Qel Connect not found")

    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )

    settings = get_settings()
    storage = StorageService(settings)

    import re

    safe_fn = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)
    # Fallback to file if empty
    if not safe_fn:
        safe_fn = "file"
    object_key = f"{collection.tenant_id}/{media_id}/{safe_fn}"

    stream = storage.get_stream(bucket=settings.minio_bucket, object_key=object_key)
    return StreamingResponse(stream, media_type="application/octet-stream")


@router.post("/{collection_id}/chats/clear")
async def clear_collection_chats(
    collection_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if not collection:
        raise ApiError(code="NOT_FOUND", message="Qel Connect not found")

    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )

    from app.documents.models.collection import (
        CollectionChatMessage as DBCollectionChatMessage,
    )

    # Delete messages and enqueue encrypted media objects for durable cleanup.
    messages = (
        db.query(DBCollectionChatMessage)
        .filter(DBCollectionChatMessage.collection_id == collection_id)
        .all()
    )
    settings = get_settings()
    for message in messages:
        _queue_media_cleanup(
            db=db,
            collection=collection,
            media_id=message.media_id,
            object_key=message.media_object_key,
            owner_user_id=message.user_id,
            bucket=settings.minio_bucket,
        )
        db.delete(message)
    # Crypto-shred sealed history: without epoch keys, retained backups of the
    # deleted rows can never be unsealed again.
    shred_chat_epochs(db, collection=collection)
    db.commit()

    # Broadcast clear event to instantly purge active clients' state/cache
    await broadcast_manager.publish_event(str(collection_id), "chat_cleared", {})

    return {"status": "success", "message": "Chat history cleared successfully"}


@router.post("/{collection_id}/chat-encryption/enable")
def enable_sealed_chat(
    collection_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Enable sealed chat (signal-pattern-v1) for a collection. Owner only."""
    from app.documents.services.collection_chat_encryption import (
        enable_encryption as _enable_encryption,
    )

    repo = CollectionsRepository(db)
    _require_collection_owner(repo=repo, collection_id=collection_id, user_id=auth.user_id)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND", message="Qel Connect not found.", status_code=404
        )
    try:
        epoch_row = _enable_encryption(db, collection=collection)
    except ChatEncryptionNotConfiguredError as exc:
        raise ApiError(
            code="CHAT_ENCRYPTION_UNAVAILABLE",
            message="Sealed chat cannot be enabled because encryption is not configured on this deployment.",
            status_code=503,
        ) from exc
    db.commit()
    return {
        "status": "success",
        "chat_encryption_enabled": True,
        "crypto_epoch": epoch_row.epoch,
        "protocol": "signal-pattern-v1",
    }


@router.post("/{collection_id}/chat-encryption/rotate")
def rotate_sealed_chat_epoch(
    collection_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Rotate to a fresh sealed-chat epoch. Owner only. History stays readable."""
    repo = CollectionsRepository(db)
    _require_collection_owner(repo=repo, collection_id=collection_id, user_id=auth.user_id)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND", message="Qel Connect not found.", status_code=404
        )
    if not bool(getattr(collection, "chat_encryption_enabled", False)):
        raise ApiError(
            code="CHAT_ENCRYPTION_DISABLED",
            message="Sealed chat is not enabled for this Qel Connect space.",
            status_code=409,
        )
    try:
        epoch_row = rotate_chat_epoch(db, collection=collection, reason="manual-rotation")
    except ChatEncryptionNotConfiguredError as exc:
        raise ApiError(
            code="CHAT_ENCRYPTION_UNAVAILABLE",
            message="Sealed chat cannot rotate because encryption is not configured on this deployment.",
            status_code=503,
        ) from exc
    db.commit()
    return {
        "status": "success",
        "crypto_epoch": epoch_row.epoch,
        "protocol": "signal-pattern-v1",
    }


@router.post("/{collection_id}/chat-encryption/device-key")
def register_sealed_chat_device_key(
    collection_id: uuid.UUID,
    payload: dict[str, str],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Register this member device's X25519 identity key (phase-2 custody)."""
    from app.documents.services.collection_chat_crypto import (
        CollectionChatCryptoError as _ChatCryptoError,
    )
    from app.documents.services.collection_chat_encryption import (
        register_device_key as _register_device_key,
    )

    repo = CollectionsRepository(db)
    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND", message="Qel Connect not found.", status_code=404
        )
    device_id = (payload.get("device_id") or "").strip()
    public_key = (payload.get("public_key") or "").strip()
    if not device_id or len(device_id) > 128:
        raise ApiError(
            code="INVALID_DEVICE_KEY",
            message="device_id must be a non-empty string.",
            status_code=422,
        )
    if not public_key:
        raise ApiError(
            code="INVALID_DEVICE_KEY",
            message="public_key must be a base64 X25519 key.",
            status_code=422,
        )
    try:
        _register_device_key(
            db,
            tenant_id=collection.tenant_id,
            user_id=auth.user_id,
            device_id=device_id,
            public_key_b64=public_key,
        )
    except (ChatEncryptionError, _ChatCryptoError) as exc:
        raise ApiError(
            code="INVALID_DEVICE_KEY",
            message="public_key is not a valid X25519 identity key.",
            status_code=422,
        ) from exc
    db.commit()
    return {"status": "success", "protocol": "signal-pattern-v1"}


@router.get("/{collection_id}/presence")
def get_collection_members_presence(
    collection_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    repo = CollectionsRepository(db)
    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )

    from app.auth.models.user import User
    from app.documents.models.collection import CollectionPermission

    query = (
        db.query(User.id, User.email, UserPresence.is_online, UserPresence.last_seen)
        .join(CollectionPermission, CollectionPermission.user_id == User.id)
        .outerjoin(UserPresence, UserPresence.user_id == User.id)
        .where(CollectionPermission.collection_id == collection_id)
    )

    results = query.all()

    return [
        {
            "user_id": str(r[0]),
            "email": r[1],
            "is_online": bool(r[2]),
            "last_seen": r[3].isoformat() if r[3] else None,
        }
        for r in results
    ]


@router.put("/{collection_id}/expiry", response_model=DocumentCollectionResponse)
async def update_collection_expiry(
    collection_id: uuid.UUID,
    payload: UpdateExpiryPayload,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DocumentCollectionResponse:
    repo = CollectionsRepository(db)
    role = _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    if _normalize_member_role(role) != "owner":
        raise ApiError(
            code="FORBIDDEN",
            message="Only the Qel Connect owner can update self-destruct timers.",
            status_code=403,
        )

    collection = repo.get_by_id_global(collection_id=collection_id)
    if not collection:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )

    collection.expiry_days = payload.expiry_days
    StorageLifecycleService(db).touch_source(
        tenant_id=collection.tenant_id,
        category="collections",
        source_type="collection",
        source_id=str(collection.id),
        dependency_group_id=str(collection.id),
        activity_kind="collection_expiry_updated",
    )
    db.commit()

    await broadcast_manager.publish_event(
        str(collection_id), "expiry_updated", {"expiry_days": payload.expiry_days}
    )

    member_count = repo.count_connected_members_global(collection_id=collection_id)
    return _collection_response(
        collection=collection,
        requester_access_role=role,
        member_count=member_count,
    )
