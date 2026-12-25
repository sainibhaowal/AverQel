"""DeepSpace library API — routes part 3 (8 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.deepspace.api.library.shared import (
    _EXTRACTABLE_LIBRARY_TYPES,
    _LIBRARY_CONTENT_TYPES,
    _MAX_EDITABLE_OFFICE_CHARS,
    UTC,
    Any,
    ApiError,
    AssetImportRequest,
    AuthContext,
    DeepSpaceWorkspaceFile,
    DeepSpaceWorkspaceFileVersion,
    File,
    IntegrityError,
    LibraryStorageService,
    Query,
    Session,
    Settings,
    StorageService,
    StorageServiceError,
    UploadFile,
    VisualArtifactCreate,
    VisualDocument,
    WorkspaceFileCopy,
    WorkspaceFileCreate,
    WorkspaceFileSchema,
    WorkspaceFileUpdate,
    _add_version,
    _content_type_for_name,
    _conversation,
    _ensure_storage_capacity,
    _file_metadata_with_extraction_status,
    _library_file_payload,
    _owned_file,
    _owned_folder,
    _parse_optional_uuid,
    _serialize_file,
    _validate_remote_asset_url,
    _validated_raster_asset_mime,
    cast,
    datetime,
    get_auth_context,
    get_db,
    get_settings,
    hashlib,
    httpx,
    json,
    require_permissions,
    router,
    select,
    temporary_asset_expiration,
    text_to_docx,
    text_to_pptx,
    text_to_xlsx,
    uuid,
    validate_visual_block_payload,
)


@router.post(
    "/{conversation_id}/visual-artifacts",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def save_visual_artifact(
    conversation_id: uuid.UUID,
    payload: VisualArtifactCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    """Create or revise an editable canonical visual artifact.

    The JSON source is intentionally stored as a normal text Library file, so
    the existing version list, restore endpoint, ownership checks, and export
    routes apply without creating a second persistence system.
    """
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    try:
        validate_visual_block_payload(payload.block)
    except ValueError as exc:
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc
    visual_payload = cast(dict[str, Any], dict(payload.block))
    block_history = visual_payload.get("history")
    if isinstance(block_history, list):
        visual_payload["history"] = block_history[-100:]
    filename = WorkspaceFileCreate.safe_name(payload.filename or f"{payload.block_id}.visual.json")
    document = VisualDocument.model_validate(
        {
            "block_id": payload.block_id,
            "schema_version": int(visual_payload.get("schema_version") or 1),
            "revision": int(visual_payload.get("revision") or 0),
            "kind": str(visual_payload.get("type") or visual_payload.get("kind") or "visual"),
            "data": visual_payload,
            "source_markdown": visual_payload.get("source_markdown"),
            "source_mermaid": visual_payload.get("source_mermaid"),
            "assets": visual_payload.get("assets") or [],
            "history": visual_payload.get("history") or [],
            "undo": visual_payload.get("undo") or {},
        }
    )
    content = json.dumps(
        document.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
    )
    file = db.execute(
        select(DeepSpaceWorkspaceFile)
        .where(
            DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
            DeepSpaceWorkspaceFile.user_id == auth.user_id,
            DeepSpaceWorkspaceFile.conversation_id == conversation_id,
            DeepSpaceWorkspaceFile.name == filename,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if file is not None:
        if payload.expected_version is not None and payload.expected_version != file.version:
            raise ApiError(
                code="IDEMPOTENCY_CONFLICT",
                message="The visual artifact changed elsewhere. Reload before saving.",
                status_code=409,
            )
        if file.content == content:
            return _serialize_file(file, include_content=True)
        old_size = file.size_bytes
        _ensure_storage_capacity(
            db=db,
            auth=auth,
            additional_bytes=len(content.encode("utf-8")),
            replacing_bytes=old_size,
        )
        file.content = content
        file.size_bytes = len(content.encode("utf-8"))
        file.checksum_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
        file.version += 1
        file.updated_at = datetime.now(UTC)
        file.metadata_json = {
            **(file.metadata_json if isinstance(file.metadata_json, dict) else {}),
            "visual_document": {
                "block_id": payload.block_id,
                "schema_version": int(visual_payload.get("schema_version") or 1),
                "revision": int(visual_payload.get("revision") or 0),
            },
        }
    else:
        _ensure_storage_capacity(
            db=db,
            auth=auth,
            additional_bytes=len(content.encode("utf-8")),
        )
        file = DeepSpaceWorkspaceFile(
            id=uuid.uuid4(),
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            name=filename,
            content_type="application/json",
            source="visual_editor",
            content=content,
            size_bytes=len(content.encode("utf-8")),
            checksum_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            metadata_json={
                "visual_document": {
                    "block_id": payload.block_id,
                    "schema_version": int(visual_payload.get("schema_version") or 1),
                    "revision": int(visual_payload.get("revision") or 0),
                }
            },
        )
        db.add(file)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A visual artifact with that name already exists.",
            status_code=409,
        ) from exc
    _add_version(db, file)
    db.commit()
    db.refresh(file)
    return _serialize_file(file, include_content=True)


@router.post(
    "/{conversation_id}/assets/import",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def import_remote_asset(
    conversation_id: uuid.UUID,
    payload: AssetImportRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    """Download one public raster image into this conversation's owned storage."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    url = _validate_remote_asset_url(payload.url)
    try:
        # Do not follow redirects before validating the destination; this keeps
        # the authenticated asset proxy closed to redirect-based SSRF.
        async with httpx.AsyncClient(
            follow_redirects=False,
            timeout=10.0,
            trust_env=False,
        ) as client:
            async with client.stream("GET", url, headers={"Accept": "image/*"}) as response:
                if 300 <= response.status_code < 400:
                    raise ApiError(
                        code="ASSET_UNAVAILABLE",
                        message="Redirecting image URLs cannot be imported.",
                        status_code=422,
                    )
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                declared_length = response.headers.get("content-length")
                if declared_length:
                    try:
                        if int(declared_length) > settings.upload_max_bytes:
                            raise ApiError(
                                code="DOC_TOO_LARGE",
                                message="The image exceeds the configured upload limit.",
                                status_code=413,
                            )
                    except ValueError:
                        raise ApiError(
                            code="ASSET_UNAVAILABLE",
                            message="The image server returned an invalid content length.",
                            status_code=422,
                        ) from None
                content = bytearray()
                async for chunk in response.aiter_bytes(64 * 1024):
                    content.extend(chunk)
                    if len(content) > settings.upload_max_bytes:
                        raise ApiError(
                            code="DOC_TOO_LARGE",
                            message="The image exceeds the configured upload limit.",
                            status_code=413,
                        )
                body = bytes(content)
                final_url = str(response.url)
    except ApiError:
        raise
    except httpx.HTTPStatusError as exc:
        raise ApiError(
            code="ASSET_UNAVAILABLE", message="The image URL returned an error.", status_code=422
        ) from exc
    except httpx.HTTPError as exc:
        raise ApiError(
            code="ASSET_UNAVAILABLE", message="The image could not be downloaded.", status_code=422
        ) from exc
    if len(body) > settings.upload_max_bytes:
        raise ApiError(
            code="DOC_TOO_LARGE",
            message="The image exceeds the configured upload limit.",
            status_code=413,
        )
    content_type = _validated_raster_asset_mime(content_type, body)
    _validate_remote_asset_url(final_url)
    from urllib.parse import unquote, urlparse

    path_name = unquote(urlparse(final_url).path.rsplit("/", 1)[-1]) or "image"
    extension = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "image/svg+xml": ".svg",
    }.get(content_type, ".img")
    raw_name = payload.filename or path_name
    if "." not in raw_name:
        raw_name = f"{raw_name}{extension}"
    name = WorkspaceFileCreate.safe_name(raw_name)
    file_id = uuid.uuid4()
    duplicate_name = db.execute(
        select(DeepSpaceWorkspaceFile.id).where(
            DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
            DeepSpaceWorkspaceFile.user_id == auth.user_id,
            DeepSpaceWorkspaceFile.conversation_id == conversation_id,
            DeepSpaceWorkspaceFile.parent_folder_id.is_(None),
            DeepSpaceWorkspaceFile.name == name,
        )
    ).scalar_one_or_none()
    if duplicate_name is not None:
        stem, dot, suffix = name.rpartition(".")
        name = f"{stem if dot else name}-{file_id.hex[:8]}{dot}{suffix if dot else ''}"
    _ensure_storage_capacity(db=db, auth=auth, additional_bytes=len(body))
    stored = LibraryStorageService(settings).store(
        tenant_id=auth.tenant_id,
        file_id=file_id,
        filename=name,
        content_type=content_type,
        payload=body,
    )
    file = DeepSpaceWorkspaceFile(
        id=file_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        name=name,
        content_type=content_type,
        source="temporary_asset" if payload.retention == "temporary" else "remote_asset",
        content="",
        size_bytes=len(body),
        storage_bucket=stored.bucket,
        storage_key=stored.object_key,
        checksum_sha256=hashlib.sha256(body).hexdigest(),
        is_binary=True,
        metadata_json={
            "remote_url": url,
            "validated_url": final_url,
            "asset_status": "owned",
            "retention": payload.retention,
            **(
                {"expires_at": temporary_asset_expiration().isoformat()}
                if payload.retention == "temporary"
                else {}
            ),
        },
    )
    db.add(file)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        StorageService(settings).delete_object(bucket=stored.bucket, object_key=stored.object_key)
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="An owned asset with that name already exists.",
            status_code=409,
        ) from exc
    _add_version(db, file)
    db.commit()
    db.refresh(file)
    return _serialize_file(file, include_content=True)


@router.post(
    "/{conversation_id}/assets/{file_id}/retain",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def retain_temporary_asset(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceFileSchema:
    """Keep a temporary chat image in the visible Library without re-downloading it."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(
        db=db,
        auth=auth,
        conversation_id=conversation_id,
        file_id=file_id,
        for_update=True,
    )
    if file.source == "temporary_asset":
        metadata = dict(file.metadata_json or {})
        metadata.pop("expires_at", None)
        metadata["retention"] = "library"
        file.metadata_json = metadata
        file.source = "remote_asset"
        file.version += 1
        file.updated_at = datetime.now(UTC)
        db.commit()
        _add_version(db, file)
        db.commit()
        db.refresh(file)
    return _serialize_file(file, include_content=True)


@router.patch(
    "/{conversation_id}/files/{file_id}",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_workspace_file(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: WorkspaceFileUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(
        db=db,
        auth=auth,
        conversation_id=conversation_id,
        file_id=file_id,
        for_update=True,
    )
    if payload.expected_version is not None and payload.expected_version != file.version:
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="The file changed since it was opened. Reload before saving.",
            status_code=409,
        )
    parent_was_provided = "parent_folder_id" in payload.model_fields_set
    changed = payload.name is not None or payload.content is not None or parent_was_provided
    if payload.name is not None:
        file.name = payload.name
        if not file.is_binary:
            file.content_type = _content_type_for_name(payload.name)
    if parent_was_provided:
        parent_id = _parse_optional_uuid(payload.parent_folder_id, "parent_folder_id")
        if parent_id:
            _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
        file.parent_folder_id = parent_id
    old_binary_payload: bytes | None = None
    generated_binary: bytes | None = None
    if payload.content is not None:
        if file.is_binary:
            if file.content_type not in {
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }:
                raise ApiError(
                    code="VALIDATION_ERROR",
                    message="This binary format cannot be edited in the browser.",
                    status_code=422,
                )
            if len(payload.content) > _MAX_EDITABLE_OFFICE_CHARS:
                raise ApiError(
                    code="DOCUMENT_TEXT_LIMIT_EXCEEDED",
                    message="The edited document is too large.",
                    status_code=413,
                )
            old_binary_payload = _library_file_payload(file=file, settings=settings)
            if file.content_type.endswith("wordprocessingml.document"):
                generated_binary = text_to_docx(payload.content)
            elif file.content_type.endswith("presentationml.presentation"):
                generated_binary = text_to_pptx(payload.content)
            else:
                generated_binary = text_to_xlsx(payload.content)
            if len(generated_binary) > settings.upload_max_bytes:
                raise ApiError(
                    code="DOC_TOO_LARGE", message="The edited file is too large.", status_code=413
                )
            _ensure_storage_capacity(
                db=db,
                auth=auth,
                additional_bytes=len(generated_binary),
                replacing_bytes=file.size_bytes,
            )
            try:
                stored = StorageService(settings).put_bytes(
                    tenant_id=auth.tenant_id,
                    document_id=file.id,
                    filename=file.name,
                    content_type=file.content_type,
                    payload=generated_binary,
                )
                file.storage_bucket = stored.bucket
                file.storage_key = stored.object_key
            except StorageServiceError as exc:
                raise ApiError(code=exc.code, message=exc.message, status_code=503) from exc
            file.extracted_text = payload.content
            file.size_bytes = len(generated_binary)
            file.checksum_sha256 = hashlib.sha256(generated_binary).hexdigest()
        else:
            encoded_content = payload.content.encode("utf-8")
            _ensure_storage_capacity(
                db=db,
                auth=auth,
                additional_bytes=len(encoded_content),
                replacing_bytes=file.size_bytes,
            )
            file.content = payload.content
            file.size_bytes = len(encoded_content)
            file.checksum_sha256 = hashlib.sha256(encoded_content).hexdigest()
    if changed:
        file.version += 1
        file.updated_at = datetime.now(UTC)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if old_binary_payload is not None:
            try:
                StorageService(settings).put_bytes(
                    tenant_id=auth.tenant_id,
                    document_id=file.id,
                    filename=file.name,
                    content_type=file.content_type,
                    payload=old_binary_payload,
                )
            except StorageServiceError:
                pass
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A file with that name already exists in this workspace",
            status_code=409,
        ) from exc
    _add_version(db, file)
    db.commit()
    db.refresh(file)
    return _serialize_file(file, include_content=True)


@router.post(
    "/{conversation_id}/files/upload",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def upload_workspace_file(
    conversation_id: uuid.UUID,
    file: UploadFile = File(...),  # noqa: B008
    parent_folder_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    name = (file.filename or "upload.bin").strip()
    try:
        name = WorkspaceFileCreate.safe_name(name)
    except ValueError as exc:
        raise ApiError(code="INVALID_UPLOAD_FILENAME", message=str(exc), status_code=422) from exc
    parent_id = _parse_optional_uuid(parent_folder_id, "parent_folder_id")
    if parent_id:
        _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
    payload = await file.read(settings.upload_max_bytes + 1)
    if len(payload) > settings.upload_max_bytes:
        raise ApiError(
            code="DOC_TOO_LARGE",
            message="The file exceeds the configured upload limit.",
            status_code=413,
        )
    _ensure_storage_capacity(
        db=db,
        auth=auth,
        additional_bytes=len(payload),
    )
    content_type = (file.content_type or _content_type_for_name(name)).lower().split(";", 1)[0]
    if content_type not in _LIBRARY_CONTENT_TYPES:
        content_type = _content_type_for_name(name)
    file_id = uuid.uuid4()
    is_binary = not content_type.startswith(
        ("text/", "application/json", "application/xml", "application/yaml")
    )
    extraction_attempted = content_type in _EXTRACTABLE_LIBRARY_TYPES
    extraction = (
        LibraryStorageService(settings).extract(
            filename=name,
            content_type=content_type,
            payload=payload,
            tenant_id=auth.tenant_id,
        )
        if content_type in _EXTRACTABLE_LIBRARY_TYPES
        else {"text": None}
    )
    record = DeepSpaceWorkspaceFile(
        id=file_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        parent_folder_id=parent_id,
        name=name,
        content_type=content_type,
        content="" if is_binary else payload.decode("utf-8", errors="replace"),
        source="user",
        size_bytes=len(payload),
        checksum_sha256=LibraryStorageService.checksum(payload),
        extracted_text=extraction.get("text"),
        is_binary=is_binary,
        metadata_json=_file_metadata_with_extraction_status(
            {}, extraction, attempted=extraction_attempted
        ),
    )
    stored = None
    if is_binary:
        stored = LibraryStorageService(settings).store(
            tenant_id=auth.tenant_id,
            file_id=file_id,
            filename=name,
            content_type=content_type,
            payload=payload,
        )
        record.storage_bucket, record.storage_key = stored.bucket, stored.object_key
    db.add(record)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if stored is not None:
            StorageService(settings).delete_object(
                bucket=stored.bucket, object_key=stored.object_key
            )
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A file with that name already exists in this workspace.",
            status_code=409,
        ) from exc
    _add_version(db, record)
    db.commit()
    db.refresh(record)
    return _serialize_file(record, include_content=True)


@router.post(
    "/{conversation_id}/files/{file_id}/copy",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def copy_workspace_file(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: WorkspaceFileCopy,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    source = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    name = WorkspaceFileCreate.safe_name(
        payload.name or f"{source.name.rsplit('.', 1)[0]} copy.{source.name.rsplit('.', 1)[1]}"
        if "." in source.name
        else f"{source.name} copy"
    )
    parent_id = _parse_optional_uuid(payload.parent_folder_id, "parent_folder_id")
    if parent_id:
        _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
    if payload.mode == "move":
        if payload.name is not None:
            source.name = WorkspaceFileCreate.safe_name(payload.name)
        source.parent_folder_id = parent_id
        source.version += 1
        source.updated_at = datetime.now(UTC)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ApiError(
                code="IDEMPOTENCY_CONFLICT",
                message="A file with that name already exists in this folder.",
                status_code=409,
            ) from exc
        _add_version(db, source)
        db.commit()
        db.refresh(source)
        return _serialize_file(source, include_content=True)
    clone = DeepSpaceWorkspaceFile(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        parent_folder_id=parent_id,
        name=name,
        content_type=source.content_type,
        content=source.content,
        source="user",
        size_bytes=source.size_bytes,
        storage_bucket=source.storage_bucket,
        storage_key=source.storage_key,
        checksum_sha256=source.checksum_sha256,
        extracted_text=source.extracted_text,
        is_binary=source.is_binary,
    )
    _ensure_storage_capacity(
        db=db,
        auth=auth,
        additional_bytes=source.size_bytes,
    )
    stored = None
    if source.is_binary and source.storage_bucket and source.storage_key:
        db.add(clone)
        db.flush()
        stored = StorageService(settings).copy_object(
            bucket=source.storage_bucket,
            source_key=source.storage_key,
            tenant_id=auth.tenant_id,
            document_id=clone.id,
            filename=clone.name,
            content_type=clone.content_type,
        )
        clone.storage_bucket, clone.storage_key = stored.bucket, stored.object_key
        clone.metadata_json = {
            **(source.metadata_json or {}),
            "copied_from": str(source.id),
        }
    else:
        db.add(clone)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if stored is not None:
            StorageService(settings).delete_object(
                bucket=stored.bucket, object_key=stored.object_key
            )
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A file with that name already exists in this workspace.",
            status_code=409,
        ) from exc
    _add_version(db, clone)
    db.commit()
    db.refresh(clone)
    return _serialize_file(clone, include_content=True)


@router.get(
    "/{conversation_id}/files/{file_id}/versions",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_workspace_file_versions(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    versions = (
        db.execute(
            select(DeepSpaceWorkspaceFileVersion)
            .where(
                DeepSpaceWorkspaceFileVersion.file_id == file_id,
                DeepSpaceWorkspaceFileVersion.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFileVersion.user_id == auth.user_id,
            )
            .order_by(DeepSpaceWorkspaceFileVersion.version.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(item.id),
            "version": item.version,
            "name": item.name,
            "content_type": item.content_type,
            "size_bytes": item.size_bytes,
            "checksum_sha256": item.checksum_sha256,
            "created_at": item.created_at,
        }
        for item in versions
    ]


@router.post(
    "/{conversation_id}/files/{file_id}/versions/{version}/restore",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def restore_workspace_file_version(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    version: int,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceFileSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    snapshot = db.execute(
        select(DeepSpaceWorkspaceFileVersion).where(
            DeepSpaceWorkspaceFileVersion.file_id == file.id,
            DeepSpaceWorkspaceFileVersion.version == version,
            DeepSpaceWorkspaceFileVersion.tenant_id == auth.tenant_id,
            DeepSpaceWorkspaceFileVersion.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if snapshot is None:
        raise ApiError(code="NOT_FOUND", message="Library file version not found", status_code=404)
    _ensure_storage_capacity(
        db=db,
        auth=auth,
        additional_bytes=snapshot.size_bytes,
        replacing_bytes=file.size_bytes,
    )
    # SQLAlchemy's class-level Column typing is not precise for ORM instances.
    restored_file = cast(Any, file)
    restored_file.name = snapshot.name
    restored_file.content_type = snapshot.content_type
    restored_file.content = snapshot.content
    restored_file.storage_bucket = snapshot.storage_bucket
    restored_file.storage_key = snapshot.storage_key
    restored_file.checksum_sha256 = snapshot.checksum_sha256
    restored_file.size_bytes = snapshot.size_bytes
    restored_file.is_binary = snapshot.content is None
    file.version += 1
    file.updated_at = datetime.now(UTC)
    _add_version(db, file)
    db.commit()
    db.refresh(file)
    return _serialize_file(file, include_content=True)
