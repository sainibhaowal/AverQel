"""Documents API — routes part 4 (13 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.documents.shared import (
    _MAX_DOCUMENT_EXPORT_BYTES,
    ApiError,
    AuthContext,
    BulkDocumentActionRequest,
    BulkDocumentActionResponse,
    BulkDocumentExportRequest,
    DeleteBatchRequest,
    DeleteBatchResponse,
    DocumentChunksResponse,
    DocumentFolder,
    DocumentFolderAssignment,
    DocumentObservabilityResponse,
    DocumentStatusResponse,
    DocumentTag,
    DocumentTagAssignment,
    DocumentUploadResponse,
    IngestionJob,
    IngestionService,
    Path,
    Query,
    Response,
    Session,
    Settings,
    StreamingResponse,
    _choose_ingestion_queue,
    _delete_document_object_or_queue,
    _delete_grounded_query_derivatives,
    _enforce_tenant_scope,
    _safe_audit_commit,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    get_settings,
    io,
    require_permissions,
    require_request_tenant_id,
    router,
    uuid,
    zipfile,
)


@router.post(
    "/bulk/retry",
    response_model=BulkDocumentActionResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def bulk_retry_documents(
    payload: BulkDocumentActionRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BulkDocumentActionResponse:
    """Retry only failed/dead-lettered jobs while preserving checkpointed progress."""
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    accessible = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    accepted: list[uuid.UUID] = []
    failed: dict[str, str] = {}
    for document_id in dict.fromkeys(payload.document_ids):
        if document_id not in accessible:
            failed[str(document_id)] = "Document is not accessible."
            continue
        document = service.documents.get_by_id(tenant_id=auth.tenant_id, document_id=document_id)
        if document is None or document.status not in {
            "failed",
            "dead_lettered",
            "needs_reingestion",
        }:
            failed[str(document_id)] = "Document is not in a retryable state."
            continue
        try:
            service.resume_document_from_checkpoint(
                tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id
            )
            accepted.append(document_id)
        except ApiError as exc:
            failed[str(document_id)] = exc.message
    return BulkDocumentActionResponse(
        requested_count=len(payload.document_ids),
        accepted_ids=accepted,
        failed=failed,
        operation="retry",
    )


@router.post(
    "/bulk/reprocess",
    response_model=BulkDocumentActionResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def bulk_reprocess_documents(
    payload: BulkDocumentActionRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BulkDocumentActionResponse:
    """Queue a bounded batch for a clean, explicit reprocessing pass."""
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    accessible = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    accepted: list[uuid.UUID] = []
    failed: dict[str, str] = {}
    for document_id in dict.fromkeys(payload.document_ids):
        if document_id not in accessible:
            failed[str(document_id)] = "Document is not accessible."
            continue
        document = service.documents.get_accessible_by_id(
            tenant_id=auth.tenant_id,
            document_id=document_id,
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document is None or not document.storage_bucket or not document.storage_object_key:
            failed[str(document_id)] = "Document source is unavailable."
            continue
        document.status = "queued"
        document.processing_progress = 0
        document.quarantined = False
        document.information_yield = None
        document.extraction_coverage_score = None
        document.extraction_ocr_used = False
        document.extraction_vision_used = False
        document.extraction_warnings = []
        service.chunks.delete_by_document_ids(tenant_id=auth.tenant_id, document_ids=[document_id])
        for existing_job in service.jobs.list_by_document_id(
            tenant_id=auth.tenant_id, document_id=document_id
        ):
            if existing_job.status in {
                "queued",
                "downloading",
                "parsing",
                "chunking",
                "embedding",
            }:
                service.jobs.set_status(
                    tenant_id=auth.tenant_id,
                    job=existing_job,
                    status="failed",
                    error_code="SUPERSEDED_JOB",
                    error_message="Superseded by bulk document reprocessing.",
                )
        job = IngestionJob(
            id=generate_uuid7_with_fallback(),
            tenant_id=auth.tenant_id,
            document_id=document.id,
            status="queued",
            attempt_count=0,
            max_attempts=settings.ingestion_max_attempts,
        )
        service.jobs.create(job)
        service._enqueue_ingestion(
            job_id=job.id,
            tenant_id=auth.tenant_id,
            queue=_choose_ingestion_queue(document.filename),
        )
        accepted.append(document_id)
    db.commit()
    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.bulk_reprocess",
        resource_type="document",
        resource_id="batch",
        actor_user_id=auth.user_id,
        details={"accepted_count": len(accepted), "failed_count": len(failed)},
    )
    return BulkDocumentActionResponse(
        requested_count=len(payload.document_ids),
        accepted_ids=accepted,
        failed=failed,
        operation="reprocess",
    )


@router.post(
    "/bulk/export",
    response_model=None,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def bulk_export_documents(
    payload: BulkDocumentExportRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Export accessible source files into a bounded private ZIP archive."""
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    requested_ids = list(dict.fromkeys(payload.document_ids))
    documents = []
    for document_id in requested_ids:
        document = service.documents.get_accessible_by_id(
            tenant_id=auth.tenant_id,
            document_id=document_id,
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document is None:
            raise ApiError(
                code="DOCUMENT_NOT_FOUND",
                message="One or more documents are not accessible.",
                status_code=404,
            )
        documents.append(document)
    if (
        sum(max(0, int(document.size_bytes or 0)) for document in documents)
        > _MAX_DOCUMENT_EXPORT_BYTES
    ):
        raise ApiError(
            code="EXPORT_TOO_LARGE",
            message="The selected documents exceed the safe export size limit.",
            status_code=413,
        )
    archive = io.BytesIO()
    used_names: set[str] = set()
    with zipfile.ZipFile(archive, mode="w", compression=zipfile.ZIP_DEFLATED) as output:
        for document in documents:
            if not document.storage_bucket or not document.storage_object_key:
                raise ApiError(
                    code="DOCUMENT_SOURCE_UNAVAILABLE",
                    message="A selected document has no source object.",
                    status_code=409,
                )
            name = Path(document.filename).name or f"document-{document.id}"
            candidate = name
            index = 2
            while candidate in used_names:
                stem, suffix = Path(name).stem, Path(name).suffix
                candidate = f"{stem} ({index}){suffix}"
                index += 1
            used_names.add(candidate)
            output.writestr(
                candidate,
                service.storage.get_bytes(
                    bucket=document.storage_bucket,
                    object_key=document.storage_object_key,
                ),
            )
    payload_bytes = archive.getvalue()
    return StreamingResponse(
        iter([payload_bytes]),
        media_type="application/zip",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Length": str(len(payload_bytes)),
            "Content-Disposition": "attachment; filename=documents-export.zip",
        },
    )


@router.post(
    "/bulk/tag",
    response_model=BulkDocumentActionResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def bulk_tag_documents(
    payload: BulkDocumentActionRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BulkDocumentActionResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    tag_ids = list(dict.fromkeys(payload.tag_ids or ([payload.tag_id] if payload.tag_id else [])))
    if not tag_ids:
        raise ApiError(code="TAG_REQUIRED", message="tag_id is required.", status_code=422)
    service = IngestionService(db=db, settings=settings)
    valid_tag_ids = {
        row[0]
        for row in db.query(DocumentTag.id)
        .filter(DocumentTag.id.in_(tag_ids), DocumentTag.tenant_id == auth.tenant_id)
        .all()
    }
    if len(valid_tag_ids) != len(tag_ids):
        raise ApiError(code="DOCUMENT_TAG_NOT_FOUND", message="Tag was not found.", status_code=404)
    accessible = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    accepted: list[uuid.UUID] = []
    failed: dict[str, str] = {}
    for document_id in dict.fromkeys(payload.document_ids):
        if document_id not in accessible:
            failed[str(document_id)] = "Document is not accessible."
            continue
        for tag_id in tag_ids:
            exists = (
                db.query(DocumentTagAssignment.id)
                .filter(
                    DocumentTagAssignment.tenant_id == auth.tenant_id,
                    DocumentTagAssignment.document_id == document_id,
                    DocumentTagAssignment.tag_id == tag_id,
                )
                .first()
            )
            if not exists:
                db.add(
                    DocumentTagAssignment(
                        id=generate_uuid7_with_fallback(),
                        tenant_id=auth.tenant_id,
                        document_id=document_id,
                        tag_id=tag_id,
                    )
                )
        accepted.append(document_id)
    db.commit()
    return BulkDocumentActionResponse(
        requested_count=len(payload.document_ids),
        accepted_ids=accepted,
        failed=failed,
        operation="tag",
    )


@router.post(
    "/bulk/untag",
    response_model=BulkDocumentActionResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def bulk_untag_documents(
    payload: BulkDocumentActionRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BulkDocumentActionResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    tag_ids = list(dict.fromkeys(payload.tag_ids or ([payload.tag_id] if payload.tag_id else [])))
    if not tag_ids:
        raise ApiError(
            code="TAG_REQUIRED",
            message="At least one tag is required.",
            status_code=422,
        )
    service = IngestionService(db=db, settings=settings)
    valid_tag_ids = {
        row[0]
        for row in db.query(DocumentTag.id)
        .filter(DocumentTag.id.in_(tag_ids), DocumentTag.tenant_id == auth.tenant_id)
        .all()
    }
    if len(valid_tag_ids) != len(tag_ids):
        raise ApiError(code="DOCUMENT_TAG_NOT_FOUND", message="Tag was not found.", status_code=404)
    accessible = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    accepted: list[uuid.UUID] = []
    failed: dict[str, str] = {}
    for document_id in dict.fromkeys(payload.document_ids):
        if document_id not in accessible:
            failed[str(document_id)] = "Document is not accessible."
            continue
        db.query(DocumentTagAssignment).filter(
            DocumentTagAssignment.tenant_id == auth.tenant_id,
            DocumentTagAssignment.document_id == document_id,
            DocumentTagAssignment.tag_id.in_(tag_ids),
        ).delete(synchronize_session=False)
        accepted.append(document_id)
    db.commit()
    return BulkDocumentActionResponse(
        requested_count=len(payload.document_ids),
        accepted_ids=accepted,
        failed=failed,
        operation="untag",
    )


@router.post(
    "/bulk/move",
    response_model=BulkDocumentActionResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def bulk_move_documents(
    payload: BulkDocumentActionRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BulkDocumentActionResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    if payload.folder_id is None:
        raise ApiError(code="FOLDER_REQUIRED", message="folder_id is required.", status_code=422)
    service = IngestionService(db=db, settings=settings)
    if (
        db.query(DocumentFolder.id)
        .filter(
            DocumentFolder.id == payload.folder_id,
            DocumentFolder.tenant_id == auth.tenant_id,
        )
        .first()
        is None
    ):
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND",
            message="Folder was not found.",
            status_code=404,
        )
    accessible = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    accepted: list[uuid.UUID] = []
    failed: dict[str, str] = {}
    for document_id in dict.fromkeys(payload.document_ids):
        if document_id not in accessible:
            failed[str(document_id)] = "Document is not accessible."
            continue
        db.query(DocumentFolderAssignment).filter(
            DocumentFolderAssignment.tenant_id == auth.tenant_id,
            DocumentFolderAssignment.document_id == document_id,
        ).delete(synchronize_session=False)
        db.add(
            DocumentFolderAssignment(
                id=generate_uuid7_with_fallback(),
                tenant_id=auth.tenant_id,
                document_id=document_id,
                folder_id=payload.folder_id,
            )
        )
        accepted.append(document_id)
    db.commit()
    return BulkDocumentActionResponse(
        requested_count=len(payload.document_ids),
        accepted_ids=accepted,
        failed=failed,
        operation="move",
    )


@router.get(
    "/ops/observability",
    response_model=DocumentObservabilityResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_observability(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentObservabilityResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    status_counts = service.documents.status_counts_by_tenant(tenant_id=auth.tenant_id)
    total = service.documents.count_by_tenant(tenant_id=auth.tenant_id)
    return DocumentObservabilityResponse(
        status_counts=status_counts,
        active_ingestion_jobs=service.jobs.count_active_by_tenant(tenant_id=auth.tenant_id),
        failed_documents=service.documents.count_error_by_tenant(tenant_id=auth.tenant_id),
        quarantined_documents=service.documents.count_quarantined_by_tenant(
            tenant_id=auth.tenant_id
        ),
        total_documents=total,
        indexed_documents=status_counts.get("indexed", 0),
        storage_bytes=service.documents.sum_storage_by_tenant(tenant_id=auth.tenant_id),
    )


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_status(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentStatusResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    status = service.get_document_status(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    response = DocumentStatusResponse(
        document_id=status.document_id,
        filename=status.filename,
        content_type=status.content_type,
        size_bytes=status.size_bytes,
        sha256_hash=status.sha256_hash,
        language=status.language,
        version=status.version,
        created_at=status.created_at,
        updated_at=status.updated_at,
        security_scan_result=status.security_scan_result,
        security_scan_reason=status.security_scan_reason,
        security_scanned_at=status.security_scanned_at,
        security_scan_required=status.security_scan_required,
        status=status.status,
        processing_progress=status.processing_progress,
        active_stage=status.active_stage,
        stage_progress=status.stage_progress,
        quarantined=status.quarantined,
        information_yield=status.information_yield,
        extraction_method=status.extraction_method,
        extraction_coverage_score=status.extraction_coverage_score,
        extraction_ocr_used=status.extraction_ocr_used,
        extraction_vision_used=status.extraction_vision_used,
        extraction_warnings=status.extraction_warnings,
        extraction_confidence_band=status.extraction_confidence_band,
        ingestion_job_id=status.ingestion_job_id,
        ingestion_status=status.ingestion_status,
        attempt_count=status.attempt_count,
        max_attempts=status.max_attempts,
        last_error_code=status.last_error_code,
        last_error_message=status.last_error_message,
        dead_lettered_at=status.dead_lettered_at,
        embedding_provider=status.embedding_provider,
        embedding_model=status.embedding_model,
        total_chunk_count=status.total_chunk_count,
        embedded_chunk_count=status.embedded_chunk_count,
        average_chunk_quality=status.average_chunk_quality,
        recovery_available=status.recovery_available,
        recovery_stage=status.recovery_stage,
        recovery_reason=status.recovery_reason,
        last_checkpoint_at=status.last_checkpoint_at,
        remaining_chunk_count=status.remaining_chunk_count,
        resume_count=status.resume_count,
    )

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.status",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )
    return response


@router.post(
    "/{document_id}/resume",
    response_model=DocumentUploadResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def resume_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    result = IngestionService(db=db, settings=settings).resume_document_from_checkpoint(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    return DocumentUploadResponse(
        document_id=result.document_id,
        status=result.status,
        ingestion_job_id=result.ingestion_job_id,
    )


@router.get(
    "/{document_id}/chunks",
    response_model=DocumentChunksResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_chunks(
    document_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentChunksResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    chunks = service.chunks.get_by_document_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )
    total_chunks = service.chunks.count_by_document_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
    )

    from app.documents.schemas.documents import DocumentChunkPayload

    return DocumentChunksResponse(
        document_id=document_id,
        total_chunks=total_chunks,
        offset=offset,
        limit=limit,
        has_more=(offset + len(chunks)) < total_chunks,
        chunks=[
            DocumentChunkPayload(
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                metadata=chunk.chunk_metadata,
            )
            for chunk in chunks
        ],
    )


@router.delete(
    "/{document_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:delete"))],
)
def delete_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    doc = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if not doc:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )

    service.documents.soft_delete_batch(tenant_id=auth.tenant_id, document_ids=[document_id])
    service.chunks.delete_by_document_ids(tenant_id=auth.tenant_id, document_ids=[document_id])
    db.commit()
    _delete_grounded_query_derivatives(db=db, settings=settings, documents=[doc])
    _delete_document_object_or_queue(db=db, settings=settings, document=doc)
    db.commit()

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.delete",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )
    return Response(status_code=204)


@router.post(
    "/batch/delete",
    response_model=DeleteBatchResponse,
    dependencies=[Depends(require_permissions("documents:delete"))],
)
def batch_delete_documents(
    payload: DeleteBatchRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DeleteBatchResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    if not payload.document_ids:
        return DeleteBatchResponse(deleted_count=0)

    service = IngestionService(db=db, settings=settings)
    accessible = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    to_delete = [doc_id for doc_id in payload.document_ids if doc_id in accessible]
    if not to_delete:
        return DeleteBatchResponse(deleted_count=0)

    documents_to_delete = [
        document
        for document in service.documents.list_by_ids(
            tenant_id=auth.tenant_id,
            document_ids=to_delete,
        )
        if document.id in accessible
    ]
    service.documents.soft_delete_batch(tenant_id=auth.tenant_id, document_ids=to_delete)
    service.chunks.delete_by_document_ids(tenant_id=auth.tenant_id, document_ids=to_delete)
    db.commit()
    _delete_grounded_query_derivatives(
        db=db,
        settings=settings,
        documents=documents_to_delete,
    )
    for document in documents_to_delete:
        _delete_document_object_or_queue(db=db, settings=settings, document=document)
    db.commit()

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.batch_delete",
        resource_type="document",
        resource_id="batch",
        actor_user_id=auth.user_id,
        details={
            "deleted_count": len(to_delete),
            "document_ids": [str(doc_id) for doc_id in to_delete],
        },
    )
    return DeleteBatchResponse(deleted_count=len(to_delete))


@router.post(
    "/{document_id}/reingest",
    response_model=DocumentUploadResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def reingest_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if not document:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )

    document.status = "queued"
    document.processing_progress = 0
    document.quarantined = False
    document.information_yield = None
    document.extraction_coverage_score = None
    document.extraction_ocr_used = False
    document.extraction_vision_used = False
    document.extraction_warnings = []

    service.chunks.delete_by_document_ids(tenant_id=auth.tenant_id, document_ids=[document_id])

    for existing_job in service.jobs.list_by_document_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
    ):
        if existing_job.status in {
            "queued",
            "downloading",
            "parsing",
            "chunking",
            "embedding",
        }:
            service.jobs.set_status(
                tenant_id=auth.tenant_id,
                job=existing_job,
                status="failed",
                error_code="SUPERSEDED_JOB",
                error_message="Superseded by manual document reingest.",
            )

    job = IngestionJob(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        document_id=document.id,
        status="queued",
        attempt_count=0,
        max_attempts=settings.ingestion_max_attempts,
    )
    service.jobs.create(job)
    db.commit()

    service._enqueue_ingestion(
        job_id=job.id,
        tenant_id=auth.tenant_id,
        queue=_choose_ingestion_queue(document.filename),
    )

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.reingest",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )

    return DocumentUploadResponse(
        document_id=document.id,
        status="queued",
        ingestion_job_id=job.id,
    )
