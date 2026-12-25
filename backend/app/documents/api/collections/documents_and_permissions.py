"""Collections API — routes part 2 (10 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.collections.shared import (
    UTC,
    ApiError,
    AuthContext,
    CollectionChatDelivery,
    CollectionDevice,
    CollectionDocumentAdd,
    CollectionDocumentRemove,
    CollectionInvitationRespond,
    CollectionNotificationsRepository,
    CollectionPermissionAdd,
    CollectionPermissionRemove,
    CollectionPermissionResponse,
    CollectionsRepository,
    DBCollectionChatMessage,
    DocumentMetadataResponse,
    IntegrityError,
    Query,
    RateLimitService,
    Response,
    Session,
    Settings,
    UserPresence,
    UsersRepository,
    WebSocket,
    WebSocketDisconnect,
    _active_device_ids,
    _authenticate_websocket_auth_context,
    _create_collection_notification,
    _document_metadata_response,
    _enforce_collection_access_global,
    _is_connected_role,
    _maybe_rotate_chat_epoch,
    _normalize_member_role,
    _queue_media_cleanup,
    _record_collection_security_change,
    _require_complete_media_reference,
    _user_has_collection_block,
    _validate_registered_media,
    asyncio,
    broadcast_manager,
    datetime,
    get_auth_context,
    get_db,
    get_redis_client,
    get_settings,
    hashlib,
    json,
    logger,
    require_permissions,
    require_request_tenant_id,
    router,
    secrets,
    uuid,
)


@router.delete(
    "/{collection_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def delete_collection(
    collection_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )
    if requester_role != "owner":
        raise ApiError(
            code="FORBIDDEN",
            message="Only the Qel Connect owner can delete this Qel Connect space.",
            status_code=403,
        )

    permissions = repo.get_permissions_global(collection_id=collection_id)
    users_repo = UsersRepository(db)
    actor_user = users_repo.get_by_id_global(auth.user_id)
    actor_email = actor_user.email if actor_user is not None else "A member"
    notifications_repo = CollectionNotificationsRepository(db)
    try:
        for message in (
            db.query(DBCollectionChatMessage)
            .filter(DBCollectionChatMessage.collection_id == collection_id)
            .all()
        ):
            _queue_media_cleanup(
                db=db,
                collection=collection,
                media_id=message.media_id,
                object_key=message.media_object_key,
                owner_user_id=message.user_id,
                bucket=get_settings().minio_bucket,
            )
        for permission in permissions:
            if permission.user_id == auth.user_id:
                continue
            if _normalize_member_role(permission.role) not in {
                "owner",
                "member",
                "pending",
            }:
                continue
            _create_collection_notification(
                notifications_repo=notifications_repo,
                recipient_user_id=permission.user_id,
                actor_user_id=auth.user_id,
                collection_id=None,
                collection_name=collection.name,
                event_type="collection_deleted",
                message=f'{actor_email} deleted the Qel Connect space "{collection.name}".',
            )
        repo.delete(
            tenant_id=collection.tenant_id,
            collection_id=collection_id,
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to delete collection %s", collection_id)
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to delete Qel Connect.",
            status_code=500,
        ) from exc

    return Response(status_code=204)


@router.post(
    "/{collection_id}/documents",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
async def add_documents_to_collection(
    collection_id: uuid.UUID,
    payload: CollectionDocumentAdd,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )
    if not _is_connected_role(requester_role):
        raise ApiError(
            code="FORBIDDEN",
            message="Approve the Qel Connect connection before adding documents.",
            status_code=403,
        )

    try:
        repo.add_documents_for_user_global(
            collection_id=collection_id,
            user_id=auth.user_id,
            document_ids=payload.document_ids,
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to add documents to Qel Connect.",
            status_code=500,
        ) from exc

    try:
        await broadcast_manager.publish_event(
            str(collection_id),
            "document_sync",
            {"action": "add", "document_ids": [str(d) for d in payload.document_ids]},
        )
    except Exception:  # noqa: BLE001
        logger.warning("Collection document add broadcast failed", exc_info=True)

    return Response(status_code=204)


@router.get(
    "/{collection_id}/documents",
    response_model=list[DocumentMetadataResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_collection_documents(
    collection_id: uuid.UUID,
    response: Response,
    limit: int = Query(default=200, ge=1, le=200),
    before: datetime | None = Query(default=None),  # noqa: B008
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DocumentMetadataResponse]:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )
    if not _is_connected_role(requester_role):
        raise ApiError(
            code="FORBIDDEN",
            message="Approve the Qel Connect connection before using shared documents.",
            status_code=403,
        )

    documents = repo.list_documents_for_user(
        collection_id=collection_id,
        user_id=auth.user_id,
        limit=limit + 1,
        before=before,
    )
    has_more = len(documents) > limit
    if has_more:
        documents = documents[:-1]
        response.headers["X-Collection-Has-More"] = "true"
        response.headers["X-Collection-Next-Cursor"] = documents[-1].created_at.isoformat()
    else:
        response.headers["X-Collection-Has-More"] = "false"
    return [_document_metadata_response(item) for item in documents]


@router.delete(
    "/{collection_id}/documents",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
async def remove_documents_from_collection(
    collection_id: uuid.UUID,
    payload: CollectionDocumentRemove,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )
    if not _is_connected_role(requester_role):
        raise ApiError(
            code="FORBIDDEN",
            message="Approve the Qel Connect connection before changing documents.",
            status_code=403,
        )

    try:
        repo.remove_documents_for_user_global(
            collection_id=collection_id,
            user_id=auth.user_id,
            document_ids=payload.document_ids,
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to remove documents from Qel Connect.",
            status_code=500,
        ) from exc

    try:
        await broadcast_manager.publish_event(
            str(collection_id),
            "document_sync",
            {
                "action": "remove",
                "document_ids": [str(d) for d in payload.document_ids],
            },
        )
    except Exception:  # noqa: BLE001
        logger.warning("Collection document remove broadcast failed", exc_info=True)

    return Response(status_code=204)


@router.post(
    "/{collection_id}/permissions",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def add_permissions(
    collection_id: uuid.UUID,
    payload: CollectionPermissionAdd,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )
    if requester_role != "owner":
        raise ApiError(
            code="FORBIDDEN",
            message="Only the Qel Connect owner can send invitations.",
            status_code=403,
        )

    target_user = UsersRepository(db).get_by_collection_code_global(
        payload.connection_code.strip().upper()
    )
    if target_user is None or not target_user.is_active:
        raise ApiError(
            code="INVALID_COLLECTION_MEMBER",
            message="That Qel Connect ID was not found.",
            status_code=404,
        )
    if target_user.id == auth.user_id:
        raise ApiError(
            code="INVALID_COLLECTION_MEMBER",
            message="Use another user's Qel Connect ID to connect.",
            status_code=400,
        )

    # Check if a 1:1 direct connection already exists between auth.user_id and target_user.id
    from app.documents.models.collection import (
        CollectionPermission as DBCollectionPermission,
    )

    user_collections = (
        db.query(DBCollectionPermission.collection_id)
        .filter(DBCollectionPermission.user_id == auth.user_id)
        .all()
    )
    user_col_ids = [c[0] for c in user_collections]

    if user_col_ids:
        duplicate_conn = (
            db.query(DBCollectionPermission.collection_id)
            .filter(
                DBCollectionPermission.collection_id.in_(user_col_ids),
                DBCollectionPermission.user_id == target_user.id,
            )
            .first()
        )
        if duplicate_conn:
            col_id = duplicate_conn[0]
            existing_col = repo.get_by_id_global(collection_id=col_id)
            if (
                existing_col
                and existing_col.description
                and any(
                    marker in existing_col.description
                    for marker in ("1:1 Connection", "1:1 Qel Connect")
                )
            ):
                raise ApiError(
                    code="DUPLICATE_CONNECTION",
                    message="Qel Connect connection already exists!",
                    status_code=400,
                )

    if repo.count_connected_members_global(collection_id=collection.id) >= 10:
        raise ApiError(
            code="COLLECTION_BRIDGE_FULL",
            message="This Qel Connect space already has its maximum ten members.",
            status_code=400,
        )
    if repo.has_pending_invite_global(collection_id=collection.id):
        raise ApiError(
            code="COLLECTION_BRIDGE_PENDING",
            message="This Qel Connect space already has a pending connection request.",
            status_code=400,
        )

    if (
        repo.get_user_permission_global(
            collection_id=collection.id,
            user_id=target_user.id,
        )
        is not None
    ):
        raise ApiError(
            code="COLLECTION_BRIDGE_EXISTS",
            message="That user is already connected to this Qel Connect space.",
            status_code=400,
        )

    try:
        repo.add_permissions(
            tenant_id=collection.tenant_id,
            collection_id=collection_id,
            permissions=[{"user_id": target_user.id, "role": "pending"}],
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to update Qel Connect permissions.",
            status_code=500,
        ) from exc

    return Response(status_code=204)


@router.get(
    "/{collection_id}/permissions",
    response_model=list[CollectionPermissionResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_permissions(
    collection_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionPermissionResponse]:
    repo = CollectionsRepository(db)
    users = UsersRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )
    if not _is_connected_role(requester_role):
        raise ApiError(
            code="FORBIDDEN",
            message="Approve the Qel Connect connection before viewing connection members.",
            status_code=403,
        )

    permissions_list = []
    for item in repo.get_permissions_global(collection_id=collection_id):
        target_user = users.get_by_id_global(item.user_id)
        permissions_list.append(
            CollectionPermissionResponse(
                id=item.id,
                collection_id=item.collection_id,
                user_id=item.user_id,
                role=item.role,
                user_email=target_user.email if target_user else None,
                user_avatar=target_user.avatar if target_user else None,
                created_at=item.created_at,
            )
        )
    return permissions_list


@router.delete(
    "/{collection_id}/permissions",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def remove_permissions(
    collection_id: uuid.UUID,
    payload: CollectionPermissionRemove,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_role = _normalize_member_role(
        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
    )

    if requester_role == "pending":
        raise ApiError(
            code="FORBIDDEN",
            message="Approve the Qel Connect connection before changing members.",
            status_code=403,
        )

    if requester_role == "owner":
        user_ids = [user_id for user_id in payload.user_ids if user_id != auth.user_id]
        if not user_ids:
            raise ApiError(
                code="INVALID_COLLECTION_MEMBER",
                message="Select at least one non-owner member to remove.",
                status_code=400,
            )
    else:
        if payload.user_ids and any(user_id != auth.user_id for user_id in payload.user_ids):
            raise ApiError(
                code="FORBIDDEN",
                message="Members can only leave Qel Connect spaces themselves.",
                status_code=403,
            )
        user_ids = [auth.user_id]

    tenant_id = collection.tenant_id
    users_repo = UsersRepository(db)
    notifications_repo = CollectionNotificationsRepository(db)
    actor_user = users_repo.get_by_id_global(auth.user_id)
    actor_email = actor_user.email if actor_user is not None else "A member"
    try:
        for target_user_id in user_ids:
            target_user = users_repo.get_by_id_global(target_user_id)
            if target_user is None:
                continue
            if requester_role == "owner":
                _create_collection_notification(
                    notifications_repo=notifications_repo,
                    recipient_user_id=target_user_id,
                    actor_user_id=auth.user_id,
                    collection_id=None,
                    collection_name=collection.name,
                    event_type="collection_removed",
                    message=f'{actor_email} removed you from "{collection.name}".',
                )
            else:
                for permission in repo.get_permissions_global(collection_id=collection_id):
                    if permission.user_id == auth.user_id:
                        continue
                    if _normalize_member_role(permission.role) not in {
                        "owner",
                        "member",
                    }:
                        continue
                    _create_collection_notification(
                        notifications_repo=notifications_repo,
                        recipient_user_id=permission.user_id,
                        actor_user_id=auth.user_id,
                        collection_id=collection_id,
                        collection_name=collection.name,
                        event_type="member_left",
                        idempotency_key=hashlib.sha256(
                            f"{collection_id}|{auth.user_id}|{permission.user_id}|member_left".encode()
                        ).hexdigest(),
                        message=f'{actor_email} left "{collection.name}" on {datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M UTC")}.',
                    )
        _record_collection_security_change(
            db=db,
            repo=repo,
            notifications_repo=notifications_repo,
            collection=collection,
            actor_user_id=auth.user_id,
            excluded_user_ids=set(user_ids),
        )
        repo.remove_permissions(
            tenant_id=tenant_id,
            collection_id=collection_id,
            user_ids=user_ids,
        )
        if not repo.get_permissions_global(collection_id=collection_id):
            repo.delete(tenant_id=collection.tenant_id, collection_id=collection_id)
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to remove Qel Connect permissions.",
            status_code=500,
        ) from exc

    return Response(status_code=204)


@router.post(
    "/{collection_id}/invitations/respond",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def respond_to_collection_invitation(
    collection_id: uuid.UUID,
    payload: CollectionInvitationRespond,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    permission = repo.get_user_permission_global(
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    if permission is None or permission.role != "pending":
        raise ApiError(
            code="FORBIDDEN",
            message="No pending Qel Connect invitation was found.",
            status_code=403,
        )

    try:
        if payload.action == "approve":
            if repo.count_connected_members_global(collection_id=collection_id) >= 10:
                raise ApiError(
                    code="COLLECTION_BRIDGE_FULL",
                    message="This Qel Connect space already has its maximum ten members.",
                    status_code=400,
                )
            repo.update_permission_role_global(
                collection_id=collection_id,
                user_id=auth.user_id,
                role="member",
            )
            _record_collection_security_change(
                db=db,
                repo=repo,
                notifications_repo=CollectionNotificationsRepository(db),
                collection=collection,
                actor_user_id=auth.user_id,
            )
        else:
            repo.remove_permissions(
                tenant_id=collection.tenant_id,
                collection_id=collection_id,
                user_ids=[auth.user_id],
            )
            collection.security_epoch = int(collection.security_epoch or 0) + 1
            _maybe_rotate_chat_epoch(db, collection=collection, reason="member-removed")
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to respond to Qel Connect invitation.",
            status_code=500,
        ) from exc

    return Response(status_code=204)


@router.get("/{collection_id}/ws-ticket")
def create_collection_ws_ticket(
    collection_id: uuid.UUID,
    device_id: str | None = Query(default=None, min_length=8, max_length=128),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, int | str]:
    repo = CollectionsRepository(db)
    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    if device_id:
        device = (
            db.query(CollectionDevice)
            .filter(
                CollectionDevice.tenant_id == auth.tenant_id,
                CollectionDevice.user_id == auth.user_id,
                CollectionDevice.device_id == device_id,
            )
            .first()
        )
        if device is None:
            device = CollectionDevice(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                device_id=device_id,
            )
            db.add(device)
        if device.revoked_at is not None:
            raise ApiError(
                code="DEVICE_REVOKED", message="This device has been revoked.", status_code=403
            )
        device.last_seen_at = datetime.now(UTC)
        db.commit()
    ticket = secrets.token_urlsafe(32)
    get_redis_client().setex(
        f"collection_ws_ticket:{ticket}",
        settings.document_event_stream_ticket_ttl_seconds,
        json.dumps(
            {
                "user_id": str(auth.user_id),
                "tenant_id": str(auth.tenant_id),
                "roles": sorted(auth.roles),
                "permissions": sorted(getattr(auth, "permissions", frozenset())),
                "token_id": auth.token_id,
                "device_id": device_id or "legacy",
            }
        ),
    )
    return {
        "ticket": ticket,
        "expires_in_seconds": settings.document_event_stream_ticket_ttl_seconds,
    }


@router.websocket("/{collection_id}/ws")
async def collection_websocket(
    websocket: WebSocket,
    collection_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    auth = None
    connected = False
    try:
        auth = await _authenticate_websocket_auth_context(websocket, db=db, settings=settings)

        repo = CollectionsRepository(db)
        collection = repo.get_by_id_global(collection_id=collection_id)
        if collection is None:
            await websocket.close(code=4004)
            return

        _enforce_collection_access_global(
            repo=repo,
            collection_id=collection_id,
            user_id=auth.user_id,
        )
        device_id = str(websocket.query_params.get("device_id") or "legacy")[:128]
        if device_id != "legacy":
            device = (
                db.query(CollectionDevice)
                .filter(
                    CollectionDevice.tenant_id == auth.tenant_id,
                    CollectionDevice.user_id == auth.user_id,
                    CollectionDevice.device_id == device_id,
                )
                .first()
            )
            if device is None or device.revoked_at is not None:
                await websocket.close(code=4403)
                return
            device.last_seen_at = datetime.now(UTC)
            db.commit()

        connected = await broadcast_manager.connect(
            str(collection_id),
            websocket,
            user_id=auth.user_id,
            max_connections=settings.collection_ws_connections_per_user,
        )
        if not connected:
            return

        try:
            replay_cursor = str(websocket.query_params.get("last_event_id") or "$")
            for event_cursor, event in await broadcast_manager.replay_events(
                str(collection_id), replay_cursor
            ):
                event["event_cursor"] = event_cursor
                await websocket.send_json(event)
        except Exception:  # noqa: BLE001
            logger.warning("Collection event replay failed", exc_info=True)

        # Mark user online
        presence = db.query(UserPresence).filter(UserPresence.user_id == auth.user_id).first()
        if not presence:
            presence = UserPresence(user_id=auth.user_id, is_online=True)
            db.add(presence)
        else:
            presence.is_online = True
            presence.last_seen = datetime.now(UTC)
        db.commit()

        # Broadcast presence change
        await broadcast_manager.publish_event(
            str(collection_id),
            "presence_change",
            {
                "user_id": str(auth.user_id),
                "is_online": True,
                "last_seen": presence.last_seen.isoformat(),
            },
        )

        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_json(), timeout=60)
            except TimeoutError:
                # Force a write on otherwise idle sockets so dead TCP sessions
                # are noticed and removed instead of retaining presence forever.
                await websocket.send_json(
                    {"type": "ping", "data": {"timestamp": datetime.now(UTC).isoformat()}}
                )
                continue
            except json.JSONDecodeError:
                continue

            action = data.get("action")
            db.rollback()  # Refresh long-lived session transaction to read fresh database state
            if device_id != "legacy":
                active_device = (
                    db.query(CollectionDevice)
                    .filter(
                        CollectionDevice.tenant_id == auth.tenant_id,
                        CollectionDevice.user_id == auth.user_id,
                        CollectionDevice.device_id == device_id,
                        CollectionDevice.revoked_at.is_(None),
                    )
                    .first()
                )
                if active_device is None:
                    await websocket.close(code=4403)
                    break
            try:
                RateLimitService(settings).enforce_counter(
                    key=(f"rate_limit:collection_ws:{auth.user_id}:{collection_id}"),
                    limit=settings.collection_ws_messages_per_user_per_minute,
                    window_seconds=60,
                    scope="collection_websocket",
                )
            except ApiError as exc:
                await websocket.send_json(
                    {"type": "error", "data": {"code": exc.code, "message": exc.message}}
                )
                continue
            if action == "ping":
                await websocket.send_json(
                    {"type": "pong", "data": {"timestamp": datetime.now(UTC).isoformat()}}
                )
            elif action == "post_message":
                content = str(data.get("content", "")).strip()
                if not content:
                    continue
                if _user_has_collection_block(
                    db, collection_id=collection_id, user_id=auth.user_id
                ):
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "code": "CHAT_BLOCKED",
                                "message": "Messaging is unavailable because a Qel Connect member is blocked.",
                            },
                        }
                    )
                    continue
                if len(content) > 4096:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "code": "PAYLOAD_TOO_LARGE",
                                "message": "Messages are limited to 4096 characters.",
                            },
                        }
                    )
                    continue
                is_media = bool(data.get("is_media", False))
                media_mime_type = data.get("media_mime_type")
                client_message_id = str(data.get("client_message_id") or "").strip() or None
                if client_message_id and len(client_message_id) > 128:
                    continue

                media_id, media_object_key = _require_complete_media_reference(
                    collection=collection,
                    is_media=is_media,
                    media_id=data.get("media_id"),
                    media_object_key=data.get("media_object_key"),
                )
                registered_media = _validate_registered_media(
                    db=db,
                    collection=collection,
                    user_id=auth.user_id,
                    media_id=media_id,
                    object_key=media_object_key,
                )

                users_repo = UsersRepository(db)
                user = users_repo.get_by_id_global(auth.user_id)
                user_email = user.email if user else "anonymous@averqel.com"
                user_avatar = user.avatar if user else None

                existing_msg = None
                if client_message_id:
                    existing_msg = (
                        db.query(DBCollectionChatMessage)
                        .filter(
                            DBCollectionChatMessage.collection_id == collection_id,
                            DBCollectionChatMessage.user_id == auth.user_id,
                            DBCollectionChatMessage.client_message_id == client_message_id,
                        )
                        .first()
                    )
                if existing_msg is not None and (
                    existing_msg.message != content
                    or existing_msg.is_media != is_media
                    or existing_msg.media_object_key != media_object_key
                ):
                    raise ApiError(
                        code="IDEMPOTENCY_CONFLICT",
                        message="This client message ID was already used for different content.",
                        status_code=409,
                    )
                db_msg = existing_msg or DBCollectionChatMessage(
                    id=uuid.uuid4(),
                    collection_id=collection_id,
                    user_id=auth.user_id,
                    message=content,
                    client_message_id=client_message_id,
                    is_media=is_media,
                    media_mime_type=media_mime_type,
                    media_id=media_id,
                    media_object_key=media_object_key,
                    status="sent",
                )
                created_message = existing_msg is None
                if created_message:
                    try:
                        repo.create_chat_message(chat_message=db_msg)
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        if client_message_id is None:
                            raise
                        db_msg = (
                            db.query(DBCollectionChatMessage)
                            .filter(
                                DBCollectionChatMessage.collection_id == collection_id,
                                DBCollectionChatMessage.user_id == auth.user_id,
                                DBCollectionChatMessage.client_message_id == client_message_id,
                            )
                            .first()
                        )
                        if db_msg is None:
                            raise
                        created_message = False
                if created_message:
                    if registered_media is not None:
                        registered_media.status = "attached"
                        registered_media.attached_message_id = db_msg.id
                    member_ids = [
                        permission.user_id
                        for permission in repo.get_permissions_global(collection_id=collection_id)
                        if permission.user_id != auth.user_id
                        and _is_connected_role(getattr(permission, "role", None))
                    ]
                    for member_id in member_ids:
                        for member_device_id in _active_device_ids(
                            db, tenant_id=collection.tenant_id, user_id=member_id
                        ):
                            db.add(
                                CollectionChatDelivery(
                                    message_id=db_msg.id,
                                    collection_id=collection_id,
                                    user_id=member_id,
                                    device_id=member_device_id,
                                )
                            )
                    db.commit()

                msg_payload = {
                    "id": str(db_msg.id),
                    "collection_id": str(db_msg.collection_id),
                    "user_id": str(db_msg.user_id),
                    "user_email": user_email,
                    "user_avatar": user_avatar,
                    "message": db_msg.message,
                    "client_message_id": db_msg.client_message_id,
                    "status": db_msg.status,
                    "is_media": db_msg.is_media,
                    "media_mime_type": db_msg.media_mime_type,
                    "media_id": str(db_msg.media_id) if db_msg.media_id else None,
                    "media_object_key": db_msg.media_object_key,
                    "reactions": db_msg.reactions,
                    "created_at": db_msg.created_at.isoformat(),
                }

                await broadcast_manager.publish_event(
                    str(collection_id), "new_message", msg_payload
                )
            elif action == "typing":
                is_typing = bool(data.get("is_typing", False))
                await broadcast_manager.publish_event(
                    str(collection_id),
                    "user_typing",
                    {"user_id": str(auth.user_id), "is_typing": is_typing},
                )
            elif action == "react":
                msg_id = data.get("message_id")
                reaction = data.get("reaction")
                if msg_id and reaction:
                    from app.documents.models.collection import (
                        CollectionChatMessage as DBCollectionChatMessage,
                    )

                    db_msg = (
                        db.query(DBCollectionChatMessage)
                        .filter(
                            DBCollectionChatMessage.id == uuid.UUID(msg_id),
                            DBCollectionChatMessage.collection_id == collection_id,
                        )
                        .first()
                    )
                    if db_msg:
                        try:
                            reactions_dict = json.loads(db_msg.reactions)
                        except Exception:
                            reactions_dict = {}

                        user_id_str = str(auth.user_id)
                        if reactions_dict.get(user_id_str) == reaction:
                            reactions_dict.pop(user_id_str, None)
                        else:
                            reactions_dict[user_id_str] = reaction

                        db_msg.reactions = json.dumps(reactions_dict)
                        db.commit()

                        await broadcast_manager.publish_event(
                            str(collection_id),
                            "message_reacted",
                            {
                                "message_id": str(db_msg.id),
                                "reactions": db_msg.reactions,
                            },
                        )
            elif action == "delivered":
                msg_id = data.get("message_id")
                if msg_id:
                    db_msg = (
                        db.query(DBCollectionChatMessage)
                        .filter(
                            DBCollectionChatMessage.id == uuid.UUID(msg_id),
                            DBCollectionChatMessage.collection_id == collection_id,
                        )
                        .first()
                    )
                    if db_msg:
                        receipt = (
                            db.query(CollectionChatDelivery)
                            .filter(
                                CollectionChatDelivery.message_id == db_msg.id,
                                CollectionChatDelivery.collection_id == collection_id,
                                CollectionChatDelivery.user_id == auth.user_id,
                                CollectionChatDelivery.device_id == device_id,
                            )
                            .first()
                        )
                        if receipt is None:
                            receipt = CollectionChatDelivery(
                                message_id=db_msg.id,
                                collection_id=collection_id,
                                user_id=auth.user_id,
                                device_id=device_id,
                            )
                            db.add(receipt)
                        receipt.status = "delivered"
                        receipt.delivered_at = datetime.now(UTC)
                        db.commit()
                        await broadcast_manager.publish_event(
                            str(collection_id),
                            "message_delivered",
                            {
                                "message_id": str(db_msg.id),
                                "user_id": str(auth.user_id),
                                "status": "delivered",
                            },
                        )
            elif action == "delete":
                msg_id = data.get("message_id")
                if msg_id:
                    from app.documents.models.collection import (
                        CollectionChatMessage as DBCollectionChatMessage,
                    )

                    db_msg = (
                        db.query(DBCollectionChatMessage)
                        .filter(
                            DBCollectionChatMessage.id == uuid.UUID(msg_id),
                            DBCollectionChatMessage.collection_id == collection_id,
                        )
                        .first()
                    )
                    # Senders or collection owners can delete
                    permission = repo.get_user_permission_global(
                        collection_id=collection_id,
                        user_id=auth.user_id,
                    )
                    role = str(getattr(permission, "role", "")) if permission else ""
                    is_owner = role == "owner"
                    if db_msg and (db_msg.user_id == auth.user_id or is_owner):
                        _queue_media_cleanup(
                            db=db,
                            collection=collection,
                            media_id=db_msg.media_id,
                            object_key=db_msg.media_object_key,
                            owner_user_id=db_msg.user_id,
                            bucket=settings.minio_bucket,
                        )
                        db_msg.message = "This message was deleted"
                        db_msg.is_media = False
                        db_msg.media_mime_type = None
                        db_msg.media_object_key = None
                        db_msg.reactions = "{}"
                        db.commit()
                        await broadcast_manager.publish_event(
                            str(collection_id),
                            "message_deleted",
                            {
                                "message_id": str(msg_id),
                                "message": "This message was deleted",
                            },
                        )
            elif action == "read":
                unread_msgs = (
                    db.query(DBCollectionChatMessage)
                    .filter(
                        DBCollectionChatMessage.collection_id == collection_id,
                        DBCollectionChatMessage.user_id != auth.user_id,
                    )
                    .all()
                )
                if unread_msgs:
                    for m in unread_msgs:
                        receipt = (
                            db.query(CollectionChatDelivery)
                            .filter(
                                CollectionChatDelivery.message_id == m.id,
                                CollectionChatDelivery.collection_id == collection_id,
                                CollectionChatDelivery.user_id == auth.user_id,
                                CollectionChatDelivery.device_id == device_id,
                            )
                            .first()
                        )
                        if receipt is None:
                            receipt = CollectionChatDelivery(
                                message_id=m.id,
                                collection_id=collection_id,
                                user_id=auth.user_id,
                                device_id=device_id,
                            )
                            db.add(receipt)
                        receipt.status = "read"
                        receipt.read_at = datetime.now(UTC)
                    db.commit()
                    await broadcast_manager.publish_event(
                        str(collection_id),
                        "messages_read",
                        {
                            "reader_id": str(auth.user_id),
                            "message_ids": [str(message.id) for message in unread_msgs],
                            "status": "read",
                        },
                    )
    except ApiError as exc:
        logger.info("Collection WebSocket rejected: %s", exc.code)
        try:
            await websocket.close(code=4401 if exc.status_code == 401 else 4403)
        except Exception:  # noqa: BLE001
            logger.debug("Collection websocket rejection close failed", exc_info=True)
    except WebSocketDisconnect:
        return
    except Exception:
        logger.exception("Error in collection websocket handler")
        try:
            await websocket.close(code=1011)
        except Exception:
            logger.debug("Collection websocket close failed", exc_info=True)
    finally:
        if connected:
            await broadcast_manager.disconnect(str(collection_id), websocket)
        if auth and not broadcast_manager.has_user_connection(auth.user_id):
            try:
                presence = (
                    db.query(UserPresence).filter(UserPresence.user_id == auth.user_id).first()
                )
                if presence:
                    presence.is_online = False
                    presence.last_seen = datetime.now(UTC)
                    db.commit()
                    await broadcast_manager.publish_event(
                        str(collection_id),
                        "presence_change",
                        {
                            "user_id": str(auth.user_id),
                            "is_online": False,
                            "last_seen": presence.last_seen.isoformat(),
                        },
                    )
            except Exception:
                logger.exception("Error updating presence on disconnect")
