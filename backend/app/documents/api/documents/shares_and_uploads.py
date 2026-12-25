"""Documents API — routes part 2 (14 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.documents.shared import (
    SSE_HEADERS,
    UPLOAD_FILE_INPUT,
    UTC,
    Any,
    ApiError,
    AsyncIterator,
    AuthContext,
    ConversionService,
    Document,
    DocumentChunk,
    DocumentMetadataResponse,
    DocumentShareLink,
    DocumentShareLinkCreate,
    DocumentShareLinkResolveResponse,
    DocumentShareLinkResponse,
    DocumentUploadResponse,
    DocumentVersionsResponse,
    Header,
    IngestionService,
    PdfRenderService,
    Query,
    RateLimitService,
    Request,
    Response,
    Session,
    Settings,
    StorageService,
    StreamingResponse,
    UploadFile,
    _attachment_content_disposition,
    _build_stream_auth_context,
    _consume_stream_ticket,
    _document_metadata_response,
    _enforce_tenant_scope,
    _inline_content_disposition,
    _safe_audit_commit,
    _single_chunk_iter,
    asyncio,
    base64,
    cast,
    datetime,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    get_settings,
    hashlib,
    json,
    logger,
    publish_event,
    require_permissions,
    require_request_tenant_id,
    router,
    run_in_threadpool,
    secrets,
    set_db_tenant_context,
    shutil,
    time,
    timedelta,
    uuid,
)


@router.post(
    "/{document_id}/share-links",
    response_model=DocumentShareLinkResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def create_document_share_link(
    document_id: uuid.UUID,
    payload: DocumentShareLinkCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentShareLinkResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_by_id(
        tenant_id=auth.tenant_id, document_id=document_id
    )
    if document is None or document.uploaded_by_user_id != auth.user_id:
        raise ApiError(
            code="SHARE_LINK_FORBIDDEN",
            message="Only the document owner can create share links.",
            status_code=403,
        )
    token = secrets.token_urlsafe(32)
    row = DocumentShareLink(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        document_id=document_id,
        created_by_user_id=auth.user_id,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(seconds=payload.expires_in_seconds),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return DocumentShareLinkResponse(
        id=row.id,
        document_id=row.document_id,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        share_token=token,
    )


@router.get(
    "/{document_id}/share-links",
    response_model=list[DocumentShareLinkResponse],
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_document_share_links(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DocumentShareLinkResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    rows = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.tenant_id == auth.tenant_id,
            DocumentShareLink.document_id == document_id,
        )
        .order_by(DocumentShareLink.created_at.desc())
        .all()
    )
    return [
        DocumentShareLinkResponse(
            id=row.id,
            document_id=row.document_id,
            expires_at=row.expires_at,
            revoked_at=row.revoked_at,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.delete(
    "/share-links/{link_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def revoke_document_share_link(
    link_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.tenant_id == auth.tenant_id,
            DocumentShareLink.created_by_user_id == auth.user_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="SHARE_LINK_NOT_FOUND",
            message="Share link was not found.",
            status_code=404,
        )
    row.revoked_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=204)


@router.get(
    "/share-links/{link_id}/resolve",
    response_model=DocumentShareLinkResolveResponse,
)
def resolve_document_share_link(
    link_id: uuid.UUID,
    token: str = Query(..., min_length=20, max_length=256),
    db: Session = Depends(get_db),
) -> DocumentShareLinkResolveResponse:
    # Token hashes are globally unique and the token is the only bearer
    # credential. Bypass is limited to this exact token lookup and document.
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.token_hash == hashlib.sha256(token.encode()).hexdigest(),
        )
        .first()
    )
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise ApiError(
            code="SHARE_LINK_INVALID",
            message="This share link is invalid or expired.",
            status_code=404,
        )
    document = (
        db.query(Document)
        .filter(
            Document.id == row.document_id,
            Document.tenant_id == row.tenant_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="The shared document is no longer available.",
            status_code=404,
        )
    chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.tenant_id == row.tenant_id,
            DocumentChunk.document_id == row.document_id,
        )
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    return DocumentShareLinkResolveResponse(
        document_id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        expires_at=row.expires_at,
        content="\n\n".join(chunk.content for chunk in chunks),
    )


@router.get("/share-links/{link_id}/download")
def download_shared_document(
    link_id: uuid.UUID,
    token: str = Query(..., min_length=20, max_length=256),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Download the original shared file after validating the bearer token."""
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.token_hash == hashlib.sha256(token.encode()).hexdigest(),
        )
        .first()
    )
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise ApiError(
            code="SHARE_LINK_INVALID",
            message="This share link is invalid or expired.",
            status_code=404,
        )
    document = (
        db.query(Document)
        .filter(
            Document.id == row.document_id,
            Document.tenant_id == row.tenant_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="The shared document is no longer available.",
            status_code=404,
        )
    payload = StorageService(settings).get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )
    return Response(
        content=payload,
        media_type=document.content_type or "application/octet-stream",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": _attachment_content_disposition(document.filename),
        },
    )


@router.get("/share-links/{link_id}/pages/{page_number}")
def render_shared_document_page(
    link_id: uuid.UUID,
    page_number: int,
    token: str = Query(..., min_length=20, max_length=256),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Render a page through the same visual pipeline as authenticated previews.

    The bearer token is checked before storage access. This endpoint deliberately
    exposes only the rendered page bytes, never the tenant, storage key, or
    authenticated document route.
    """
    if page_number < 1:
        raise ApiError(
            code="INVALID_PAGE_NUMBER",
            message="Page number must be positive.",
            status_code=422,
        )
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.token_hash == hashlib.sha256(token.encode()).hexdigest(),
        )
        .first()
    )
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise ApiError(
            code="SHARE_LINK_INVALID",
            message="This share link is invalid or expired.",
            status_code=404,
        )
    document = (
        db.query(Document)
        .filter(
            Document.id == row.document_id,
            Document.tenant_id == row.tenant_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="The shared document is no longer available.",
            status_code=404,
        )
    payload = StorageService(settings).get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )
    is_pdf = document.content_type == "application/pdf" or document.filename.lower().endswith(
        ".pdf"
    )
    if is_pdf:
        rendered = PdfRenderService(settings).render_pdf_pages(
            payload=payload, page_numbers=[page_number]
        )
        return Response(
            content=rendered[0].image_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=300",
                "X-Preview-Mode": "image",
            },
        )
    conversion = ConversionService(settings)
    if conversion.can_render_pdf(document.filename) and (
        shutil.which("soffice") or shutil.which("libreoffice")
    ):
        office_pdf = conversion.convert_to_pdf(filename=document.filename, payload=payload)
        rendered = PdfRenderService(settings).render_pdf_pages(
            payload=office_pdf, page_numbers=[page_number]
        )
        return Response(
            content=rendered[0].image_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=300",
                "X-Preview-Mode": "image",
                "X-Preview-Source": "office-pdf-render",
            },
        )
    if document.content_type.startswith("image/"):
        if page_number != 1:
            raise ApiError(
                code="PAGE_NOT_FOUND",
                message="This image document has one preview page.",
                status_code=404,
            )
        return Response(
            content=payload,
            media_type=document.content_type,
            headers={
                "Cache-Control": "private, max-age=300",
                "X-Preview-Mode": "image",
            },
        )
    raise ApiError(
        code="PREVIEW_NOT_AVAILABLE",
        message="This shared file has no visual page renderer.",
        status_code=422,
    )


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
async def upload_document(
    request: Request,
    file: UploadFile = UPLOAD_FILE_INPUT,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key:
        raise ApiError(
            code="IDEMPOTENCY_KEY_REQUIRED",
            message="Idempotency-Key header is required.",
            status_code=400,
        )
    if len(cleaned_key) > 128:
        raise ApiError(
            code="IDEMPOTENCY_KEY_INVALID",
            message="Idempotency-Key exceeds maximum length.",
            status_code=400,
        )

    await run_in_threadpool(
        RateLimitService(settings).enforce_upload_user_limit,
        request=request,
        user_id=str(auth.user_id),
    )

    payload = await file.read()
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_client_connected(str(auth.tenant_id), str(auth.user_id)):
        payload_b64 = await run_in_threadpool(lambda: base64.b64encode(payload).decode("utf-8"))
        result_data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.documents.upload",
            {
                "idempotency_key": cleaned_key,
                "filename": file.filename or "",
                "content_type": file.content_type or "application/octet-stream",
                "payload_b64": payload_b64,
            },
        )
        response = DocumentUploadResponse(
            document_id=uuid.UUID(result_data["document_id"]),
            status=result_data.get("status", "completed"),
            ingestion_job_id=(
                uuid.UUID(result_data["ingestion_job_id"])
                if result_data.get("ingestion_job_id")
                else None
            ),
        )
    else:

        def persist_upload() -> DocumentUploadResponse:
            service = IngestionService(db=db, settings=settings)
            result = service.upload_document(
                auth=auth,
                idempotency_key=cleaned_key,
                filename=file.filename or "",
                content_type=file.content_type or "application/octet-stream",
                payload=payload,
            )
            _safe_audit_commit(
                db=db,
                tenant_id=auth.tenant_id,
                action="documents.upload",
                resource_type="document",
                resource_id=str(result.document_id),
                actor_user_id=auth.user_id,
                details={"filename": file.filename or ""},
            )
            return DocumentUploadResponse(
                document_id=result.document_id,
                status=result.status,
                ingestion_job_id=result.ingestion_job_id,
            )

        response = await run_in_threadpool(persist_upload)

    try:
        await publish_event(
            settings,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="document.uploaded",
            resource="documents",
            data={"document_id": str(response.document_id), "status": response.status},
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "Could not publish the document upload notification.",
            extra={
                "tenant_id": str(auth.tenant_id),
                "user_id": str(auth.user_id),
                "document_id": str(response.document_id),
            },
            exc_info=True,
        )

    return response


@router.get(
    "/events/ticket",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def create_document_event_stream_ticket(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, int | str]:
    service = IngestionService(db=db, settings=settings)
    ticket = secrets.token_urlsafe(32)
    service.redis.setex(
        f"document_event_stream_ticket:{ticket}",
        settings.document_event_stream_ticket_ttl_seconds,
        json.dumps(
            {
                "user_id": str(auth.user_id),
                "tenant_id": str(auth.tenant_id),
                "roles": sorted(auth.roles),
                "permissions": sorted(getattr(auth, "permissions", frozenset())),
                "token_id": auth.token_id,
            }
        ),
    )
    return {
        "ticket": ticket,
        "expires_in_seconds": settings.document_event_stream_ticket_ttl_seconds,
    }


@router.get("/events/stream")
async def stream_document_events(
    request: Request,
    token: str | None = Query(default=None, min_length=1),
    ticket: str | None = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    if ticket:
        auth = _consume_stream_ticket(ticket=ticket, db=db, settings=settings)
    elif token:
        # Backward-compatible API-key path for existing clients. The web UI
        # uses one-time tickets so bearer tokens never appear in URLs.
        auth = _build_stream_auth_context(token=token, db=db, settings=settings)
    else:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="A document event stream ticket is required.",
            status_code=401,
        )
    service = IngestionService(db=db, settings=settings)
    pubsub = cast(Any, service.redis).pubsub()
    channel = f"document_updates:{auth.tenant_id}:{auth.user_id}"
    pubsub.subscribe(channel)

    async def event_stream() -> AsyncIterator[str]:
        last_heartbeat = time.monotonic()
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break

                message = pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message and message.get("data"):
                    payload = message["data"]
                    if isinstance(payload, bytes):
                        payload = payload.decode("utf-8")
                    yield f"data: {payload}\n\n"
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()

                await asyncio.sleep(0.25)
        finally:
            try:
                pubsub.unsubscribe(channel)
            finally:
                pubsub.close()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentMetadataResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentMetadataResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    response = _document_metadata_response(document)

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.read",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )
    return response


@router.get(
    "/{document_id}/view",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def view_document_file(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    payload = service.storage.get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.view_file",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )

    return StreamingResponse(
        _single_chunk_iter(payload),
        media_type=document.content_type,
        headers={
            "Content-Disposition": _inline_content_disposition(document.filename),
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get(
    "/{document_id}/pages/{page_number}",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def render_document_page(
    document_id: uuid.UUID,
    page_number: int,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    if page_number < 1:
        raise ApiError(
            code="INVALID_PAGE_NUMBER",
            message="Page number must be positive.",
            status_code=422,
        )
    service = IngestionService(db=db, settings=settings)
    document = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found", status_code=404)
    payload = service.storage.get_bytes(
        bucket=document.storage_bucket, object_key=document.storage_object_key
    )

    # PDF pages are rendered as images so the existing zoom/thumbnail UI keeps
    # its exact visual behaviour.
    is_pdf = document.content_type == "application/pdf" or document.filename.lower().endswith(
        ".pdf"
    )
    if is_pdf:
        rendered = PdfRenderService(settings).render_pdf_pages(
            payload=payload, page_numbers=[page_number]
        )
        return Response(
            content=rendered[0].image_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Preview-Mode": "image",
            },
        )

    conversion = ConversionService(settings)
    if conversion.can_render_pdf(document.filename) and (
        shutil.which("soffice") or shutil.which("libreoffice")
    ):
        office_pdf = conversion.convert_to_pdf(filename=document.filename, payload=payload)
        rendered = PdfRenderService(settings).render_pdf_pages(
            payload=office_pdf, page_numbers=[page_number]
        )
        return Response(
            content=rendered[0].image_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=600",
                "X-Preview-Mode": "image",
                "X-Preview-Source": "office-pdf-render",
            },
        )
    # Browser-displayable images are already page-sized visual documents. Do
    # not send them through text extraction or report them as unsupported.
    if document.content_type.startswith("image/"):
        if page_number != 1:
            raise ApiError(
                code="PAGE_NOT_FOUND",
                message="This image document has one preview page.",
                status_code=404,
            )
        return Response(
            content=payload,
            media_type=document.content_type,
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Preview-Mode": "image",
            },
        )

    # Office, CSV, Markdown, JSON, email, and source-code files are extracted
    # into persisted chunks. Returning the requested page's chunks makes the
    # same preview surface useful for every format, even when the source has
    # no reliable visual page renderer (for example XLSX sheets or DOCX flow).
    page_chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.document_id == document_id,
            DocumentChunk.tenant_id == auth.tenant_id,
        )
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    exact_page = [
        chunk
        for chunk in page_chunks
        if isinstance(chunk.chunk_metadata, dict)
        and str(chunk.chunk_metadata.get("page_number", "")) == str(page_number)
    ]
    selected_chunks = exact_page or page_chunks
    if not selected_chunks:
        raise ApiError(
            code="PREVIEW_NOT_READY",
            message="Text preview is not available until document extraction completes.",
            status_code=409,
        )
    content = "\n\n".join(chunk.content for chunk in selected_chunks)
    return Response(
        content=content,
        media_type="text/plain",
        headers={
            "Cache-Control": "private, max-age=60",
            "X-Preview-Mode": "text",
            "X-Preview-Page": str(page_number),
            "X-Preview-Page-Exact": "true" if exact_page else "false",
        },
    )


@router.get(
    "/{document_id}/pages/{page_number}/thumbnail",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def render_document_page_thumbnail(
    document_id: uuid.UUID,
    page_number: int,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Render the same authenticated page surface with a cacheable thumbnail contract."""
    response = render_document_page(document_id, page_number, request_tenant_id, auth, db, settings)
    response.headers["X-Preview-Variant"] = "thumbnail"
    response.headers["Cache-Control"] = "private, max-age=3600"
    return response


@router.get(
    "/{document_id}/versions",
    response_model=DocumentVersionsResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_versions(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentVersionsResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    versions = service.documents.get_version_history(
        tenant_id=auth.tenant_id,
        document_id=document.id,
    )
    accessible_ids = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    versions = [version for version in versions if version.id in accessible_ids]

    from app.documents.schemas.documents import DocumentVersionHistory

    root_id = versions[-1].id if versions else document_id
    return DocumentVersionsResponse(
        root_document_id=root_id,
        versions=[
            DocumentVersionHistory(
                document_id=v.id,
                version=v.version,
                created_at=v.created_at,
                sha256_hash=v.sha256_hash,
                status=v.status,
            )
            for v in versions
        ],
    )
