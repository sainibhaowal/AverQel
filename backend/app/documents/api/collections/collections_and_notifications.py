"""Collections API — routes part 1 (10 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.collections.shared import (
    UTC,
    ApiError,
    AuthContext,
    CollectionInvitationResponse,
    CollectionNotificationResponse,
    CollectionNotificationsRepository,
    CollectionsRepository,
    DocumentCollection,
    DocumentCollectionCreate,
    DocumentCollectionResponse,
    Query,
    Response,
    Session,
    UserNotificationPreference,
    UsersRepository,
    _collection_response,
    _enforce_collection_access_global,
    _enforce_tenant_scope,
    _generate_connection_code,
    _normalize_member_role,
    _notification_response,
    _resolve_other_member_avatar,
    _resolve_other_member_email,
    datetime,
    get_auth_context,
    get_db,
    require_permissions,
    require_request_tenant_id,
    router,
    select,
    uuid,
)


@router.post(
    "",
    response_model=DocumentCollectionResponse,
    status_code=201,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def create_collection(
    payload: DocumentCollectionCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DocumentCollectionResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    repo = CollectionsRepository(db)
    coll = DocumentCollection(
        tenant_id=auth.tenant_id,
        name=payload.name,
        connection_code=_generate_connection_code(repo),
        description=payload.description,
    )

    try:
        repo.create(coll)
        repo.add_permissions(
            tenant_id=auth.tenant_id,
            collection_id=coll.id,
            permissions=[{"user_id": auth.user_id, "role": "owner"}],
        )
        db.commit()
        db.refresh(coll)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to create Qel Connect.",
            status_code=500,
        ) from exc

    return _collection_response(
        collection=coll,
        requester_access_role="owner",
        member_count=1,
    )


@router.get(
    "",
    response_model=list[DocumentCollectionResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_collections(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DocumentCollectionResponse]:
    repo = CollectionsRepository(db)
    users_repo = UsersRepository(db)
    items = repo.list_accessible_for_user_global(user_id=auth.user_id)
    responses: list[DocumentCollectionResponse] = []
    for item in items:
        permission = repo.get_user_permission_global(
            collection_id=item.id,
            user_id=auth.user_id,
        )
        responses.append(
            _collection_response(
                collection=item,
                requester_access_role=_normalize_member_role(
                    permission.role if permission is not None else None
                ),
                member_count=repo.count_connected_members_global(collection_id=item.id),
                other_member_email=_resolve_other_member_email(
                    repo=repo,
                    users_repo=users_repo,
                    collection_id=item.id,
                    requester_user_id=auth.user_id,
                ),
                other_member_avatar=_resolve_other_member_avatar(
                    repo=repo,
                    users_repo=users_repo,
                    collection_id=item.id,
                    requester_user_id=auth.user_id,
                ),
            )
        )
    return responses


@router.get(
    "/invitations",
    response_model=list[CollectionInvitationResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_pending_invitations(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionInvitationResponse]:
    repo = CollectionsRepository(db)
    users = UsersRepository(db)
    items = repo.list_pending_for_user_global(user_id=auth.user_id)
    responses: list[CollectionInvitationResponse] = []
    for item in items:
        permissions = repo.get_permissions_global(collection_id=item.id)
        inviter_user_id = next(
            (
                permission.user_id
                for permission in permissions
                if _normalize_member_role(getattr(permission, "role", None)) == "member"
            ),
            None,
        )
        inviter = users.get_by_id_global(inviter_user_id) if inviter_user_id else None
        responses.append(
            CollectionInvitationResponse(
                id=item.id,
                tenant_id=item.tenant_id,
                name=item.name,
                connection_code=item.connection_code,
                description=item.description,
                requester_access_role="pending",
                member_count=repo.count_connected_members_global(collection_id=item.id),
                created_at=item.created_at,
                updated_at=item.updated_at,
                inviter_user_id=inviter_user_id,
                inviter_user_email=inviter.email if inviter is not None else None,
            )
        )
    return responses


@router.get(
    "/notifications",
    response_model=list[CollectionNotificationResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_collection_notifications(
    offset: int = Query(default=0, ge=0, le=100_000),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionNotificationResponse]:
    muted_domains = (
        db.execute(
            select(UserNotificationPreference.muted_domains).where(
                UserNotificationPreference.tenant_id == auth.tenant_id,
                UserNotificationPreference.user_id == auth.user_id,
            )
        ).scalar_one_or_none()
        or []
    )
    if "collections" in muted_domains:
        return []
    repo = CollectionNotificationsRepository(db)
    items = repo.list_for_user(user_id=auth.user_id, limit=30, offset=offset)
    return [_notification_response(item) for item in items]


@router.get(
    "/{collection_id}",
    response_model=DocumentCollectionResponse,
    dependencies=[Depends(require_permissions("collections:read"))],
)
def get_collection(
    collection_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DocumentCollectionResponse:
    repo = CollectionsRepository(db)
    users_repo = UsersRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    requester_access_role = _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    return _collection_response(
        collection=collection,
        requester_access_role=_normalize_member_role(requester_access_role),
        member_count=repo.count_connected_members_global(collection_id=collection.id),
        other_member_email=_resolve_other_member_email(
            repo=repo,
            users_repo=users_repo,
            collection_id=collection.id,
            requester_user_id=auth.user_id,
        ),
        other_member_avatar=_resolve_other_member_avatar(
            repo=repo,
            users_repo=users_repo,
            collection_id=collection.id,
            requester_user_id=auth.user_id,
        ),
    )


@router.get(
    "/{collection_id}/notifications",
    response_model=list[CollectionNotificationResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_collection_notifications_for_collection(
    collection_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionNotificationResponse]:
    repo = CollectionsRepository(db)
    notifications_repo = CollectionNotificationsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND",
            message="Qel Connect not found.",
            status_code=404,
        )
    _enforce_collection_access_global(
        repo=repo,
        collection_id=collection_id,
        user_id=auth.user_id,
    )
    items = notifications_repo.list_for_user(
        user_id=auth.user_id,
        collection_id=collection_id,
        limit=20,
    )
    return [_notification_response(item) for item in items]


@router.post(
    "/notifications/{notification_id}/read",
    response_model=CollectionNotificationResponse,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def mark_collection_notification_read(
    notification_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CollectionNotificationResponse:
    repo = CollectionNotificationsRepository(db)
    item = repo.get_for_user(user_id=auth.user_id, notification_id=notification_id)
    if item is None:
        raise ApiError(
            code="COLLECTION_NOTIFICATION_NOT_FOUND",
            message="Notification not found.",
            status_code=404,
        )
    if item.read_at is None:
        repo.mark_read(notification=item, read_at=datetime.now(tz=UTC))
        db.commit()
        db.refresh(item)
    return _notification_response(item)


@router.post(
    "/notifications/read-all",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def mark_all_collection_notifications_read(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionNotificationsRepository(db)
    repo.mark_all_read_for_user(user_id=auth.user_id, read_at=datetime.now(tz=UTC))
    db.commit()
    return Response(status_code=204)


@router.delete(
    "/notifications/{notification_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def delete_collection_notification(
    notification_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionNotificationsRepository(db)
    deleted = repo.delete_for_user(user_id=auth.user_id, notification_id=notification_id)
    if not deleted:
        raise ApiError(
            code="COLLECTION_NOTIFICATION_NOT_FOUND",
            message="Notification not found.",
            status_code=404,
        )
    db.commit()
    return Response(status_code=204)


@router.delete(
    "/notifications",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def clear_collection_notifications(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = CollectionNotificationsRepository(db)
    repo.delete_all_for_user(user_id=auth.user_id)
    db.commit()
    return Response(status_code=204)
