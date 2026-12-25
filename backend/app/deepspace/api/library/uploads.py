"""DeepSpace library API — routes part 1 (8 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.deepspace.api.library.shared import (
    _LIBRARY_CONTENT_TYPES,
    _LIBRARY_UPLOAD_CHUNK_SIZE,
    ApiError,
    AuthContext,
    Conversation,
    DeepSpaceLibraryUpload,
    DeepSpaceWorkspaceFile,
    DeepSpaceWorkspaceFolder,
    LibraryUploadCreate,
    LibraryUploadSchema,
    Query,
    Request,
    Session,
    Settings,
    StorageQuotaExceededError,
    StorageQuotaService,
    StorageReservationError,
    StorageService,
    StorageServiceError,
    WorkspaceFileSchema,
    _content_type_for_name,
    _conversation,
    _folder_schema,
    _owned_folder,
    _owned_upload,
    _parse_optional_uuid,
    _serialize_file,
    _serialize_upload,
    finalize_library_upload,
    get_auth_context,
    get_db,
    get_settings,
    require_permissions,
    router,
    select,
    unique_library_filename,
    uuid,
)


@router.post(
    "/{conversation_id}/uploads",
    response_model=LibraryUploadSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def create_library_upload(
    conversation_id: uuid.UUID,
    payload: LibraryUploadCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LibraryUploadSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    # Serialize upload-name reservations in this conversation so two composer
    # uploads with the same clipboard filename cannot both reserve it.
    db.execute(
        select(Conversation.id)
        .where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == auth.tenant_id,
            Conversation.user_id == auth.user_id,
            Conversation.kind == "deepspace",
        )
        .with_for_update()
    ).scalar_one()
    if payload.size_bytes > settings.upload_max_bytes:
        raise ApiError(
            code="DOC_TOO_LARGE",
            message="The file exceeds the configured upload limit.",
            status_code=413,
        )
    parent_id = _parse_optional_uuid(payload.parent_folder_id, "parent_folder_id")
    if parent_id:
        _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
    file_name_query = select(DeepSpaceWorkspaceFile.name).where(
        DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
        DeepSpaceWorkspaceFile.user_id == auth.user_id,
        DeepSpaceWorkspaceFile.conversation_id == conversation_id,
    )
    file_name_query = file_name_query.where(
        DeepSpaceWorkspaceFile.parent_folder_id.is_(None)
        if parent_id is None
        else DeepSpaceWorkspaceFile.parent_folder_id == parent_id
    )
    reserved_names = set(db.execute(file_name_query).scalars().all())
    active_upload_name_query = select(DeepSpaceLibraryUpload.filename).where(
        DeepSpaceLibraryUpload.tenant_id == auth.tenant_id,
        DeepSpaceLibraryUpload.user_id == auth.user_id,
        DeepSpaceLibraryUpload.conversation_id == conversation_id,
        DeepSpaceLibraryUpload.status.in_(("pending", "uploading", "queued", "processing")),
    )
    active_upload_name_query = active_upload_name_query.where(
        DeepSpaceLibraryUpload.parent_folder_id.is_(None)
        if parent_id is None
        else DeepSpaceLibraryUpload.parent_folder_id == parent_id
    )
    reserved_names.update(db.execute(active_upload_name_query).scalars().all())
    filename = payload.name
    if payload.rename_on_conflict:
        filename = unique_library_filename(filename, reserved_names)
    elif filename in reserved_names:
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A file with that name already exists in this workspace.",
            status_code=409,
        )
    content_type = payload.content_type
    # Browsers commonly report unknown/legacy files as octet-stream. Prefer a
    # deterministic extension mapping so valid Office, data, and media files
    # retain their real type and can be extracted/previewed correctly.
    inferred_content_type = _content_type_for_name(payload.name)
    if content_type == "application/octet-stream" or content_type not in _LIBRARY_CONTENT_TYPES:
        if inferred_content_type != "text/plain" or content_type not in _LIBRARY_CONTENT_TYPES:
            content_type = inferred_content_type
    if content_type not in _LIBRARY_CONTENT_TYPES:
        raise ApiError(
            code="INVALID_UPLOAD_TYPE",
            message="This file type is not supported in the DeepSpace Library.",
            status_code=422,
        )
    upload_id = uuid.uuid4()
    try:
        StorageQuotaService(db).reserve_capacity(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            roles=auth.roles,
            reservation_key=f"library-upload:{upload_id}",
            reserved_bytes=payload.size_bytes,
        )
    except (StorageQuotaExceededError, StorageReservationError) as exc:
        if isinstance(exc, StorageQuotaExceededError):
            raise ApiError(
                code="STORAGE_QUOTA_EXCEEDED",
                message="Your workspace storage limit has been reached. Choose a larger plan or remove old files.",
                status_code=413,
                details={
                    "plan": exc.plan.id,
                    "storage_limit_bytes": exc.plan.storage_limit_bytes,
                    "usage_bytes": exc.usage_bytes,
                    "requested_bytes": exc.requested_bytes,
                },
            ) from exc
        raise ApiError(
            code="STORAGE_RESERVATION_FAILED", message=str(exc), status_code=409
        ) from exc
    total_chunks = (
        payload.size_bytes + _LIBRARY_UPLOAD_CHUNK_SIZE - 1
    ) // _LIBRARY_UPLOAD_CHUNK_SIZE
    upload = DeepSpaceLibraryUpload(
        id=upload_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        parent_folder_id=parent_id,
        filename=filename,
        content_type=content_type,
        expected_size=payload.size_bytes,
        chunk_size=_LIBRARY_UPLOAD_CHUNK_SIZE,
        total_chunks=total_chunks,
        received_chunks=[],
        bytes_received=0,
        status="pending",
        metadata_json=({"rename_on_conflict": True} if payload.rename_on_conflict else {}),
    )
    db.add(upload)
    StorageQuotaService(db).release_capacity(
        tenant_id=auth.tenant_id,
        reservation_key=f"library-upload:{upload_id}",
        status="committed",
    )
    db.commit()
    db.refresh(upload)
    return _serialize_upload(upload)


@router.get(
    "/{conversation_id}/uploads",
    response_model=list[LibraryUploadSchema],
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_library_uploads(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[LibraryUploadSchema]:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    uploads = db.execute(
        select(DeepSpaceLibraryUpload)
        .where(
            DeepSpaceLibraryUpload.tenant_id == auth.tenant_id,
            DeepSpaceLibraryUpload.user_id == auth.user_id,
            DeepSpaceLibraryUpload.conversation_id == conversation_id,
            DeepSpaceLibraryUpload.status.in_(
                ["pending", "uploading", "queued", "processing", "failed"]
            ),
        )
        .order_by(DeepSpaceLibraryUpload.created_at.desc())
        .limit(50)
    ).scalars()
    return [_serialize_upload(upload) for upload in uploads]


@router.get(
    "/{conversation_id}/uploads/{upload_id}",
    response_model=LibraryUploadSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_library_upload(
    conversation_id: uuid.UUID,
    upload_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> LibraryUploadSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    return _serialize_upload(
        _owned_upload(db=db, auth=auth, conversation_id=conversation_id, upload_id=upload_id)
    )


@router.put(
    "/{conversation_id}/uploads/{upload_id}/chunks/{chunk_index}",
    response_model=LibraryUploadSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def upload_library_chunk(
    conversation_id: uuid.UUID,
    upload_id: uuid.UUID,
    chunk_index: int,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LibraryUploadSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    upload = _owned_upload(db=db, auth=auth, conversation_id=conversation_id, upload_id=upload_id)
    if upload.status in {"cancelled", "completed", "processing", "failed"}:
        raise ApiError(
            code="UPLOAD_NOT_ACTIVE",
            message="This upload is no longer accepting chunks.",
            status_code=409,
        )
    if chunk_index < 0 or chunk_index >= upload.total_chunks:
        raise ApiError(
            code="INVALID_CHUNK",
            message="The upload chunk number is invalid.",
            status_code=422,
        )
    declared_length = request.headers.get("content-length")
    if declared_length:
        try:
            if int(declared_length) > upload.chunk_size:
                raise ApiError(
                    code="INVALID_CHUNK",
                    message="The upload chunk is too large.",
                    status_code=413,
                )
        except ValueError:
            raise ApiError(
                code="INVALID_CHUNK",
                message="The upload chunk length is invalid.",
                status_code=422,
            ) from None
    body_parts: list[bytes] = []
    body_size = 0
    async for part in request.stream():
        body_size += len(part)
        if body_size > upload.chunk_size:
            raise ApiError(
                code="INVALID_CHUNK",
                message="The upload chunk is too large.",
                status_code=413,
            )
        body_parts.append(part)
    body = b"".join(body_parts)
    expected_length = min(upload.chunk_size, upload.expected_size - chunk_index * upload.chunk_size)
    if len(body) != expected_length or len(body) > upload.chunk_size:
        raise ApiError(
            code="INVALID_CHUNK",
            message="The upload chunk size is invalid.",
            status_code=422,
        )
    try:
        StorageService(settings).put_upload_chunk(
            tenant_id=auth.tenant_id,
            upload_id=upload.id,
            chunk_index=chunk_index,
            payload=body,
        )
    except StorageServiceError as exc:
        raise ApiError(code=exc.code, message=exc.message, status_code=503) from exc
    received = {int(index) for index in (upload.received_chunks or [])}
    received.add(chunk_index)
    upload.received_chunks = sorted(received)
    upload.bytes_received = sum(
        min(upload.chunk_size, upload.expected_size - index * upload.chunk_size)
        for index in received
    )
    upload.status = "uploading"
    upload.error_message = None
    db.commit()
    db.refresh(upload)
    return _serialize_upload(upload)


@router.post(
    "/{conversation_id}/uploads/{upload_id}/complete",
    response_model=LibraryUploadSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def complete_library_upload(
    conversation_id: uuid.UUID,
    upload_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> LibraryUploadSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    upload = _owned_upload(db=db, auth=auth, conversation_id=conversation_id, upload_id=upload_id)
    if upload.status == "completed":
        return _serialize_upload(upload)
    if upload.status == "cancelled":
        raise ApiError(
            code="UPLOAD_CANCELLED",
            message="This upload was cancelled.",
            status_code=409,
        )
    if (
        len(upload.received_chunks or []) != upload.total_chunks
        or upload.bytes_received != upload.expected_size
    ):
        raise ApiError(
            code="UPLOAD_INCOMPLETE",
            message="Some upload chunks are still missing.",
            status_code=409,
        )
    upload.status = "queued"
    db.commit()
    try:
        finalize_library_upload.delay(upload_id=str(upload.id), tenant_id=str(auth.tenant_id))
    except Exception as exc:  # noqa: BLE001
        upload.status = "failed"
        upload.error_message = "The Library upload worker could not be started."
        db.commit()
        raise ApiError(
            code="UPLOAD_QUEUE_UNAVAILABLE",
            message=upload.error_message,
            status_code=503,
        ) from exc
    db.refresh(upload)
    return _serialize_upload(upload)


@router.post(
    "/{conversation_id}/uploads/{upload_id}/cancel",
    response_model=LibraryUploadSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def cancel_library_upload(
    conversation_id: uuid.UUID,
    upload_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LibraryUploadSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    upload = _owned_upload(db=db, auth=auth, conversation_id=conversation_id, upload_id=upload_id)
    if upload.status not in {"completed", "cancelled"}:
        upload.status = "cancelled"
        upload.error_message = "Upload cancelled by the user."
        db.commit()
        StorageService(settings).delete_upload_chunks(
            tenant_id=auth.tenant_id,
            upload_id=upload.id,
            total_chunks=upload.total_chunks,
        )
        db.refresh(upload)
    return _serialize_upload(upload)


@router.get(
    "/{conversation_id}/files",
    response_model=list[WorkspaceFileSchema],
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_workspace_files(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[WorkspaceFileSchema]:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    files = (
        db.execute(
            select(DeepSpaceWorkspaceFile)
            .where(
                DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFile.user_id == auth.user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                DeepSpaceWorkspaceFile.source != "temporary_asset",
            )
            .order_by(
                DeepSpaceWorkspaceFile.updated_at.desc(),
                DeepSpaceWorkspaceFile.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_file(file) for file in files]


@router.get(
    "/{conversation_id}/entries",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_workspace_entries(
    conversation_id: uuid.UUID,
    parent_folder_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return one explorer page: folders first, then files in that folder."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    parent_id = _parse_optional_uuid(parent_folder_id, "parent_folder_id")
    if parent_id:
        _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
    folders = (
        db.execute(
            select(DeepSpaceWorkspaceFolder)
            .where(
                DeepSpaceWorkspaceFolder.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFolder.user_id == auth.user_id,
                DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
                DeepSpaceWorkspaceFolder.parent_folder_id == parent_id,
            )
            .order_by(DeepSpaceWorkspaceFolder.name.asc())
        )
        .scalars()
        .all()
    )
    files = (
        db.execute(
            select(DeepSpaceWorkspaceFile)
            .where(
                DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFile.user_id == auth.user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                DeepSpaceWorkspaceFile.parent_folder_id == parent_id,
                DeepSpaceWorkspaceFile.source != "temporary_asset",
            )
            .order_by(DeepSpaceWorkspaceFile.name.asc())
        )
        .scalars()
        .all()
    )
    return {
        "parent_folder_id": str(parent_id) if parent_id else None,
        "folders": [_folder_schema(folder).model_dump(mode="json") for folder in folders],
        "files": [_serialize_file(file).model_dump(mode="json") for file in files],
    }
