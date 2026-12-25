"""Documents API — routes part 1 (14 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.documents.shared import (
    UTC,
    ApiError,
    AuthContext,
    ConnectorSecretCrypto,
    ConnectorSecretCryptoError,
    DocumentChunk,
    DocumentCsvPageResponse,
    DocumentListResponse,
    DocumentSmartCollection,
    DocumentWebhookCreate,
    DocumentWebhookDelivery,
    DocumentWebhookDeliveryResponse,
    DocumentWebhookResponse,
    DocumentWebhookSubscription,
    DocumentWebhookUpdate,
    DuplicateDocumentGroup,
    DuplicateDocumentResponse,
    IngestionService,
    Path,
    Query,
    Response,
    Session,
    Settings,
    StorageService,
    StreamingResponse,
    SupportedFormatEntry,
    SupportedFormatsResponse,
    WebhookEndpointError,
    _attach_document_tags,
    _document_metadata_response,
    _enforce_tenant_scope,
    _inline_content_disposition,
    _safe_audit_commit,
    _webhook_response,
    and_,
    base64,
    binascii,
    csv,
    datetime,
    evaluate_smart_collection,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    get_settings,
    get_storage_service,
    io,
    json,
    logger,
    or_,
    require_permissions,
    require_request_tenant_id,
    router,
    secrets,
    select,
    uuid,
    validate_webhook_endpoint,
)


@router.get(
    "/supported-formats",
    response_model=SupportedFormatsResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_supported_formats(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SupportedFormatsResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    items = [
        SupportedFormatEntry(
            extension=item.extension,
            category=item.category,
            extraction_method=item.extraction_method,
            needs_conversion=item.needs_conversion,
        )
        for item in service.extractor_router.describe_supported_formats()
    ]
    return SupportedFormatsResponse(
        total_formats=len(items),
        legacy_conversion_enabled=settings.legacy_conversion_enabled,
        items=items,
    )


@router.get(
    "/{document_id}/full-text",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_full_text(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Retrieve the full reconstructed text of a document."""
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    doc = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if not doc:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found", status_code=404)

    # Get all chunks sorted by index
    chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.document_id == document_id,
            DocumentChunk.tenant_id == auth.tenant_id,
        )
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )

    # Chunks may overlap for retrieval quality. A visible boundary keeps OCR
    # lines and neighboring fragments from being merged into made-up words in
    # Reader Mode while retaining the exact persisted chunk text.
    full_text = "\n\n".join(c.content for c in chunks)

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.full_text",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )
    return {"content": full_text, "filename": doc.filename}


@router.get(
    "/{document_id}/csv-page",
    response_model=DocumentCsvPageResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_csv_page(
    document_id: uuid.UUID,
    response: Response,
    offset: int = Query(default=0, ge=0, le=10_000_000),
    limit: int = Query(default=200, ge=1, le=500),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentCsvPageResponse:
    """Return one bounded row page for an accessible stored CSV or TSV document."""
    response.headers["Cache-Control"] = "private, no-store"
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found", status_code=404)
    extension = Path(document.filename).suffix.lower()
    content_type = (document.content_type or "").lower().split(";", 1)[0]
    is_tsv = extension == ".tsv" or content_type == "text/tab-separated-values"
    is_csv = extension == ".csv" or content_type in {"text/csv", "text/x-csv"}
    if not (is_csv or is_tsv):
        raise ApiError(
            code="INVALID_DOCUMENT_FORMAT",
            message="A row preview is available only for CSV or TSV documents.",
            status_code=422,
        )
    if not document.storage_bucket or not document.storage_object_key:
        raise ApiError(
            code="STORAGE_MISSING",
            message="This document does not have a stored source file.",
            status_code=404,
        )

    payload = service.storage.get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )
    try:
        with io.TextIOWrapper(
            io.BytesIO(payload),
            encoding="utf-8-sig",
            errors="replace",
            newline="",
        ) as text_file:
            reader = csv.reader(text_file, delimiter="\t" if is_tsv else ",")
            columns = next(reader, [])
            for _ in range(offset):
                if next(reader, None) is None:
                    return DocumentCsvPageResponse(
                        columns=columns[:50],
                        rows=[],
                        offset=offset,
                        limit=limit,
                        has_more=False,
                    )

            rows: list[list[str]] = []
            for _ in range(limit):
                row = next(reader, None)
                if row is None:
                    return DocumentCsvPageResponse(
                        columns=columns[:50],
                        rows=rows,
                        offset=offset,
                        limit=limit,
                        has_more=False,
                    )
                rows.append(row[:50])
            has_more = next(reader, None) is not None
    except csv.Error as exc:
        raise ApiError(
            code="CSV_PREVIEW_FAILED",
            message="The CSV or TSV file could not be read for preview.",
            status_code=422,
        ) from exc

    return DocumentCsvPageResponse(
        columns=columns[:50], rows=rows, offset=offset, limit=limit, has_more=has_more
    )


@router.get(
    "/{document_id}/download",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def download_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: StorageService = Depends(get_storage_service),
) -> StreamingResponse:
    """Download the original document file."""
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    doc = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    if not doc:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )

    if not doc.storage_bucket or not doc.storage_object_key:
        raise ApiError(
            code="STORAGE_MISSING",
            message="This document does not have a raw storage asset.",
            status_code=404,
        )

    # Stream the file from storage
    file_stream = storage.get_stream(bucket=doc.storage_bucket, object_key=doc.storage_object_key)

    return StreamingResponse(
        file_stream,
        media_type=doc.content_type or "application/octet-stream",
        headers={"Content-Disposition": _inline_content_disposition(doc.filename)},
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_documents(
    q: str | None = Query(default=None, max_length=256),
    status: list[str] | None = Query(default=None),  # noqa: B008
    content_type: str | None = Query(default=None, max_length=128),
    ocr_used: bool | None = Query(default=None),
    quarantined: bool | None = Query(default=None),
    owner_id: uuid.UUID | None = Query(default=None),  # noqa: B008
    created_from: datetime | None = Query(default=None),  # noqa: B008
    created_to: datetime | None = Query(default=None),  # noqa: B008
    tag_id: list[uuid.UUID] | None = Query(default=None),  # noqa: B008
    smart_collection_id: uuid.UUID | None = Query(default=None),  # noqa: B008
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    if smart_collection_id is not None:
        collection = db.scalar(
            select(DocumentSmartCollection).where(
                DocumentSmartCollection.id == smart_collection_id,
                DocumentSmartCollection.tenant_id == auth.tenant_id,
            )
        )
        if collection is None:
            raise ApiError(
                code="SMART_COLLECTION_NOT_FOUND",
                message="Smart collection was not found.",
                status_code=404,
            )
        result = evaluate_smart_collection(
            db,
            collection=collection,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            page=1,
            page_size=limit,
        )
        return DocumentListResponse(
            items=_attach_document_tags(
                db,
                auth.tenant_id,
                [_document_metadata_response(doc) for doc in result.items],
            ),
            total=result.total,
            skip=0,
            limit=limit,
        )
    if any(
        (
            q,
            status,
            content_type,
            ocr_used is not None,
            quarantined is not None,
            owner_id,
            created_from,
            created_to,
            tag_id,
            skip,
            limit != 100,
        )
    ):
        items, total = service.documents.search_accessible_for_user(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query_text=q,
            statuses=status,
            content_type=content_type,
            ocr_used=ocr_used,
            quarantined=quarantined,
            owner_id=owner_id,
            created_from=created_from,
            created_to=created_to,
            tag_ids=tag_id,
            skip=skip,
            limit=limit,
        )
        return DocumentListResponse(
            items=_attach_document_tags(
                db, auth.tenant_id, [_document_metadata_response(doc) for doc in items]
            ),
            total=total,
            skip=skip,
            limit=limit,
        )
    items = service.list_documents(tenant_id=auth.tenant_id, user_id=auth.user_id)
    return DocumentListResponse(
        items=_attach_document_tags(
            db, auth.tenant_id, [_document_metadata_response(doc) for doc in items]
        ),
        total=len(items),
        skip=0,
        limit=100,
    )


@router.get(
    "/duplicates",
    response_model=DuplicateDocumentResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_duplicate_documents(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DuplicateDocumentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    groups = service.documents.list_accessible_duplicate_groups(
        tenant_id=auth.tenant_id, user_id=auth.user_id
    )
    payload = [
        DuplicateDocumentGroup(
            sha256_hash=group[0].sha256_hash,
            size_bytes=group[0].size_bytes,
            documents=[_document_metadata_response(document) for document in group],
        )
        for group in groups
    ]
    return DuplicateDocumentResponse(
        groups=payload,
        total_duplicate_documents=sum(len(group) for group in groups),
    )


@router.get(
    "/webhooks",
    response_model=list[DocumentWebhookResponse],
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_document_webhooks(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DocumentWebhookResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    rows = (
        db.query(DocumentWebhookSubscription)
        .filter(DocumentWebhookSubscription.tenant_id == auth.tenant_id)
        .order_by(DocumentWebhookSubscription.created_at.asc())
        .all()
    )
    return [_webhook_response(row) for row in rows]


@router.post(
    "/webhooks",
    response_model=DocumentWebhookResponse,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def create_document_webhook(
    payload: DocumentWebhookCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentWebhookResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    endpoint = str(payload.endpoint_url)
    try:
        validate_webhook_endpoint(endpoint, environment=settings.env)
    except WebhookEndpointError as exc:
        raise ApiError(code="WEBHOOK_ENDPOINT_INVALID", message=str(exc), status_code=422) from exc
    if (
        db.query(DocumentWebhookSubscription.id)
        .filter(
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
            DocumentWebhookSubscription.endpoint_url == endpoint,
        )
        .first()
    ):
        raise ApiError(
            code="WEBHOOK_EXISTS",
            message="A webhook for this endpoint already exists.",
            status_code=409,
        )
    secret = secrets.token_urlsafe(32)
    try:
        encrypted = ConnectorSecretCrypto(settings).encrypt(
            secret, aad=str(auth.tenant_id).encode()
        )
    except ConnectorSecretCryptoError as exc:
        raise ApiError(
            code="WEBHOOK_SECRET_UNAVAILABLE",
            message="Webhook encryption is not configured.",
            status_code=503,
        ) from exc
    row = DocumentWebhookSubscription(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        endpoint_url=endpoint,
        event_types=list(dict.fromkeys(payload.event_types)),
        secret_ciphertext=encrypted.ciphertext,
        secret_nonce=encrypted.nonce,
        secret_kid=encrypted.kid,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _webhook_response(row, secret=secret)


@router.delete(
    "/webhooks/{webhook_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def delete_document_webhook(
    webhook_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND",
            message="Webhook subscription was not found.",
            status_code=404,
        )
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.patch(
    "/webhooks/{webhook_id}",
    response_model=DocumentWebhookResponse,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def update_document_webhook(
    webhook_id: uuid.UUID,
    payload: DocumentWebhookUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentWebhookResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND",
            message="Webhook subscription was not found.",
            status_code=404,
        )
    if payload.endpoint_url is not None:
        endpoint = str(payload.endpoint_url)
        try:
            validate_webhook_endpoint(endpoint, environment=settings.env)
        except WebhookEndpointError as exc:
            raise ApiError(
                code="WEBHOOK_ENDPOINT_INVALID", message=str(exc), status_code=422
            ) from exc
        duplicate = (
            db.query(DocumentWebhookSubscription.id)
            .filter(
                DocumentWebhookSubscription.tenant_id == auth.tenant_id,
                DocumentWebhookSubscription.endpoint_url == endpoint,
                DocumentWebhookSubscription.id != webhook_id,
            )
            .first()
        )
        if duplicate:
            raise ApiError(
                code="WEBHOOK_EXISTS",
                message="A webhook for this endpoint already exists.",
                status_code=409,
            )
        row.endpoint_url = endpoint
    if payload.event_types is not None:
        row.event_types = list(dict.fromkeys(payload.event_types))
    if payload.active is not None:
        row.active = payload.active
        if payload.active:
            row.disabled_reason = None
    db.commit()
    db.refresh(row)
    return _webhook_response(row)


@router.post(
    "/webhooks/{webhook_id}/rotate-secret",
    response_model=DocumentWebhookResponse,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def rotate_document_webhook_secret(
    webhook_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentWebhookResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND",
            message="Webhook subscription was not found.",
            status_code=404,
        )
    secret = secrets.token_urlsafe(32)
    try:
        encrypted = ConnectorSecretCrypto(settings).encrypt(
            secret, aad=str(auth.tenant_id).encode()
        )
    except ConnectorSecretCryptoError as exc:
        raise ApiError(
            code="WEBHOOK_SECRET_UNAVAILABLE",
            message="Webhook encryption is not configured.",
            status_code=503,
        ) from exc
    row.secret_ciphertext = encrypted.ciphertext
    row.secret_nonce = encrypted.nonce
    row.secret_kid = encrypted.kid
    row.secret_rotated_at = datetime.now(UTC)
    row.last_error = None
    row.disabled_reason = None
    row.failure_count = 0
    row.active = True
    db.commit()
    db.refresh(row)
    return _webhook_response(row, secret=secret)


@router.post(
    "/webhooks/{webhook_id}/test",
    status_code=202,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def test_document_webhook(
    webhook_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND",
            message="Webhook subscription was not found.",
            status_code=404,
        )
    from app.documents.workers.tasks_webhooks import dispatch_document_webhooks

    event_id = str(uuid.uuid4())
    dispatch_document_webhooks.delay(
        tenant_id=str(auth.tenant_id),
        event={
            "event_id": event_id,
            "type": "document.status.updated",
            "resource": "webhook_test",
            "data": {"test": True, "webhook_id": str(webhook_id), "status": "test"},
        },
    )
    return {"event_id": event_id, "status": "queued"}


@router.get(
    "/webhooks/{webhook_id}/deliveries",
    response_model=list[DocumentWebhookDeliveryResponse],
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_document_webhook_deliveries(
    webhook_id: uuid.UUID,
    response: Response,
    limit: int = Query(default=100, ge=1, le=500),
    cursor: str | None = Query(default=None, max_length=512),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DocumentWebhookDeliveryResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    if (
        db.query(DocumentWebhookSubscription.id)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
        is None
    ):
        raise ApiError(
            code="WEBHOOK_NOT_FOUND",
            message="Webhook subscription was not found.",
            status_code=404,
        )
    query = db.query(DocumentWebhookDelivery).filter(
        DocumentWebhookDelivery.tenant_id == auth.tenant_id,
        DocumentWebhookDelivery.subscription_id == webhook_id,
    )
    if cursor:
        try:
            decoded = json.loads(base64.urlsafe_b64decode(cursor.encode() + b"===").decode())
            cursor_created_at = datetime.fromisoformat(str(decoded["created_at"]))
            cursor_id = uuid.UUID(str(decoded["id"]))
        except (
            ValueError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
            UnicodeDecodeError,
            binascii.Error,
        ) as exc:
            raise ApiError(
                code="WEBHOOK_CURSOR_INVALID",
                message="Delivery history cursor is invalid.",
                status_code=422,
            ) from exc
        query = query.filter(
            or_(
                DocumentWebhookDelivery.created_at < cursor_created_at,
                and_(
                    DocumentWebhookDelivery.created_at == cursor_created_at,
                    DocumentWebhookDelivery.id < cursor_id,
                ),
            )
        )
    rows = (
        query.order_by(DocumentWebhookDelivery.created_at.desc(), DocumentWebhookDelivery.id.desc())
        .limit(limit + 1)
        .all()
    )
    if len(rows) > limit:
        next_row = rows[limit - 1]
        next_cursor = base64.urlsafe_b64encode(
            json.dumps(
                {"created_at": next_row.created_at.isoformat(), "id": str(next_row.id)},
                separators=(",", ":"),
            ).encode()
        ).decode()
        response.headers["X-Next-Cursor"] = next_cursor
        rows = rows[:limit]
    return [DocumentWebhookDeliveryResponse.model_validate(row) for row in rows]


@router.post(
    "/webhooks/{webhook_id}/deliveries/{delivery_id}/retry",
    status_code=202,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def retry_document_webhook_delivery(
    webhook_id: uuid.UUID,
    delivery_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _enforce_tenant_scope(request_tenant_id, auth)
    delivery = (
        db.query(DocumentWebhookDelivery)
        .filter(
            DocumentWebhookDelivery.id == delivery_id,
            DocumentWebhookDelivery.subscription_id == webhook_id,
            DocumentWebhookDelivery.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if delivery is None:
        raise ApiError(
            code="WEBHOOK_DELIVERY_NOT_FOUND",
            message="Delivery was not found.",
            status_code=404,
        )
    subscription = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if subscription is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND",
            message="Webhook subscription was not found.",
            status_code=404,
        )
    if not subscription.active:
        raise ApiError(
            code="WEBHOOK_INACTIVE",
            message="Resume the webhook before retrying a delivery.",
            status_code=409,
        )
    if delivery.status == "delivered":
        raise ApiError(
            code="WEBHOOK_DELIVERY_COMPLETE",
            message="This delivery already succeeded.",
            status_code=409,
        )
    delivery.status = "queued"
    delivery.error_message = None
    delivery.completed_at = None
    db.commit()
    from app.documents.workers.tasks_webhooks import deliver_document_webhook

    try:
        deliver_document_webhook.delay(
            subscription_id=str(webhook_id),
            delivery_id=str(delivery_id),
            tenant_id=str(auth.tenant_id),
            event=dict(delivery.payload or {}),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Webhook manual retry remained in the durable outbox")
    return {"id": str(delivery_id), "status": "queued"}
