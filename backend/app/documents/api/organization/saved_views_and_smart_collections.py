"""Documents organization API — routes part 2 (13 endpoints)."""

from __future__ import annotations

from fastapi import Depends, Query

from app.documents.api.organization.shared import (
    UTC,
    ApiError,
    AuthContext,
    ClassificationRuleCreate,
    ClassificationService,
    DocumentClassificationRule,
    DocumentClassificationRun,
    DocumentSavedView,
    DocumentSmartCollection,
    DocumentSmartCollectionEvaluation,
    DocumentsRepository,
    Session,
    SmartCollectionCreate,
    SmartCollectionUpdate,
    SmartCollectionValidationError,
    _classification_rule_response,
    _classification_run_response,
    _get_classification_rule,
    _get_smart_collection,
    _saved_view_filter_json,
    _saved_view_filters,
    _scope,
    _smart_collection_documents_response,
    _smart_collection_evaluation_response,
    _smart_collection_response,
    _validate_classification_targets,
    datetime,
    evaluate_smart_collection_page,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    new_evaluation,
    normalize_conditions,
    require_permissions,
    require_request_tenant_id,
    router,
    select,
    time,
    uuid,
)


@router.delete(
    "/saved-views/{view_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def delete_saved_view(
    view_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    view = db.scalar(
        select(DocumentSavedView).where(
            DocumentSavedView.id == view_id,
            DocumentSavedView.tenant_id == auth.tenant_id,
            DocumentSavedView.user_id == auth.user_id,
        )
    )
    if view is None:
        raise ApiError(
            code="DOCUMENT_SAVED_VIEW_NOT_FOUND",
            message="Saved view was not found.",
            status_code=404,
        )
    db.delete(view)
    db.commit()


@router.get(
    "/saved-views/{view_id}/documents",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def evaluate_saved_view(
    view_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Evaluate a saved view against the same tenant/access query used by search."""
    _scope(request_tenant_id, auth, db)
    view = db.scalar(
        select(DocumentSavedView).where(
            DocumentSavedView.id == view_id,
            DocumentSavedView.tenant_id == auth.tenant_id,
            DocumentSavedView.user_id == auth.user_id,
        )
    )
    if view is None:
        raise ApiError(
            code="DOCUMENT_SAVED_VIEW_NOT_FOUND",
            message="Saved view was not found.",
            status_code=404,
        )
    filters = _saved_view_filters(view.filters)
    created_from = (
        datetime.combine(filters.created_from, time.min, tzinfo=UTC)
        if filters.created_from
        else None
    )
    created_to = (
        datetime.combine(filters.created_to, time.max, tzinfo=UTC) if filters.created_to else None
    )
    rows, total = DocumentsRepository(db).search_accessible_for_user(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        query_text=filters.q.strip() if filters.q and filters.q.strip() else None,
        statuses=[filters.status] if filters.status else None,
        content_type=(
            filters.content_type.strip()
            if filters.content_type and filters.content_type.strip()
            else None
        ),
        ocr_used=filters.ocr_used,
        quarantined=filters.quarantined,
        created_from=created_from,
        created_to=created_to,
        tag_ids=[filters.tag_id] if filters.tag_id else None,
        limit=500,
    )
    return {
        "view_id": view.id,
        "name": view.name,
        "description": view.description,
        "filters": _saved_view_filter_json(filters),
        "total": total,
        "items": [
            {
                "document_id": row.id,
                "filename": row.filename,
                "status": row.status,
                "content_type": row.content_type,
                "created_at": row.created_at,
                "processing_progress": row.processing_progress,
                "quarantined": row.quarantined,
            }
            for row in rows
        ],
    }


@router.get(
    "/smart-collections",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_smart_collections(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentSmartCollection)
        .where(DocumentSmartCollection.tenant_id == auth.tenant_id)
        .order_by(DocumentSmartCollection.name)
    ).all()
    return {"items": [_smart_collection_response(row, db) for row in rows]}


@router.post(
    "/smart-collections",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def create_smart_collection(
    payload: SmartCollectionCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    try:
        conditions = normalize_conditions(
            db,
            tenant_id=auth.tenant_id,
            conditions=[condition.model_dump() for condition in payload.conditions],
        )
    except SmartCollectionValidationError as exc:
        raise ApiError(code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422) from exc
    if not payload.name.strip():
        raise ApiError(
            code="SMART_COLLECTION_NAME_REQUIRED",
            message="Collection name cannot be blank.",
            status_code=422,
        )
    row = DocumentSmartCollection(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        match_mode=payload.match_mode,
        conditions=conditions,
    )
    db.add(row)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="SMART_COLLECTION_EXISTS",
            message="A smart collection with this name already exists.",
            status_code=409,
        ) from exc
    db.refresh(row)
    return _smart_collection_response(row, db)


@router.patch(
    "/smart-collections/{collection_id}",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def update_smart_collection(
    collection_id: uuid.UUID,
    payload: SmartCollectionUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    if payload.name is not None:
        if not payload.name.strip():
            raise ApiError(
                code="SMART_COLLECTION_NAME_REQUIRED",
                message="Collection name cannot be blank.",
                status_code=422,
            )
        row.name = payload.name.strip()
    if payload.match_mode is not None:
        row.match_mode = payload.match_mode
    if payload.conditions is not None:
        try:
            row.conditions = normalize_conditions(
                db,
                tenant_id=auth.tenant_id,
                conditions=[condition.model_dump() for condition in payload.conditions],
            )
        except SmartCollectionValidationError as exc:
            raise ApiError(
                code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422
            ) from exc
    if payload.enabled is not None:
        row.enabled = payload.enabled
    row.updated_at = datetime.now(UTC)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="SMART_COLLECTION_EXISTS",
            message="A smart collection with this name already exists.",
            status_code=409,
        ) from exc
    db.refresh(row)
    return _smart_collection_response(row, db)


@router.delete(
    "/smart-collections/{collection_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def delete_smart_collection(
    collection_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    db.delete(row)
    db.commit()


@router.get(
    "/smart-collections/{collection_id}/documents",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def get_smart_collection_documents(
    collection_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    try:
        result = evaluate_smart_collection_page(
            db,
            collection=row,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            page=page,
            page_size=page_size,
        )
    except SmartCollectionValidationError as exc:
        raise ApiError(code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422) from exc
    return _smart_collection_documents_response(collection=row, page_result=result, evaluation=None)


@router.post(
    "/smart-collections/{collection_id}/evaluate",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def run_smart_collection_evaluation(
    collection_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    evaluation = new_evaluation(
        collection=row, tenant_id=auth.tenant_id, actor_user_id=auth.user_id
    )
    db.add(evaluation)
    db.commit()
    try:
        result = evaluate_smart_collection_page(
            db,
            collection=row,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            page=page,
            page_size=page_size,
            evaluation=evaluation,
        )
    except SmartCollectionValidationError as exc:
        raise ApiError(code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422) from exc
    return _smart_collection_documents_response(
        collection=row, page_result=result, evaluation=evaluation
    )


@router.get(
    "/smart-collections/{collection_id}/evaluations",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_smart_collection_evaluations(
    collection_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    evaluations = db.scalars(
        select(DocumentSmartCollectionEvaluation)
        .where(
            DocumentSmartCollectionEvaluation.tenant_id == auth.tenant_id,
            DocumentSmartCollectionEvaluation.collection_id == row.id,
        )
        .order_by(
            DocumentSmartCollectionEvaluation.created_at.desc(),
            DocumentSmartCollectionEvaluation.id.desc(),
        )
        .limit(limit)
    ).all()
    return {"items": [_smart_collection_evaluation_response(item) for item in evaluations]}


@router.get(
    "/classification-rules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_classification_rules(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentClassificationRule)
        .where(DocumentClassificationRule.tenant_id == auth.tenant_id)
        .order_by(DocumentClassificationRule.priority, DocumentClassificationRule.name)
    ).all()
    return {"items": [_classification_rule_response(row, db) for row in rows]}


@router.post(
    "/classification-rules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def create_classification_rule(
    payload: ClassificationRuleCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    if not payload.name.strip() or not payload.filename_pattern.strip():
        raise ApiError(
            code="CLASSIFICATION_RULE_FIELDS_REQUIRED",
            message="Rule name and filename pattern cannot be blank.",
            status_code=422,
        )
    if payload.tag_id is None and payload.folder_id is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_ACTION_REQUIRED",
            message="Choose a tag or folder action before creating a classification rule.",
            status_code=422,
        )
    _validate_classification_targets(
        tenant_id=auth.tenant_id, tag_id=payload.tag_id, folder_id=payload.folder_id, db=db
    )
    row = DocumentClassificationRule(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        filename_pattern=payload.filename_pattern,
        content_type=payload.content_type,
        tag_id=payload.tag_id,
        folder_id=payload.folder_id,
        priority=payload.priority,
        enabled=payload.enabled,
    )
    db.add(row)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="CLASSIFICATION_RULE_EXISTS",
            message="A rule with this name already exists.",
            status_code=409,
        ) from exc
    return _classification_rule_response(row, db)


@router.post(
    "/classification-rules/{rule_id}/preview",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def preview_classification_rule(
    rule_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rule = _get_classification_rule(rule_id, auth, db)
    matched_count, rows = ClassificationService(db).preview_rule(rule=rule, limit=limit)
    return {
        "rule": _classification_rule_response(rule, db),
        "matched_count": matched_count,
        "items": [
            {
                "document_id": row.id,
                "filename": row.filename,
                "content_type": row.content_type,
                "status": row.status,
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }


@router.post(
    "/classification-rules/{rule_id}/run",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def run_classification_rule(
    rule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rule = _get_classification_rule(rule_id, auth, db)
    if not rule.enabled:
        raise ApiError(
            code="CLASSIFICATION_RULE_DISABLED",
            message="Enable the rule before running it.",
            status_code=409,
        )
    run = DocumentClassificationRun(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        rule_id=rule.id,
        actor_user_id=auth.user_id,
        source="manual",
        status="queued",
    )
    db.add(run)
    db.commit()
    try:
        from app.documents.workers.tasks_classification import run_classification_rule_task

        run_classification_rule_task.delay(str(run.id), str(auth.tenant_id))
    except Exception as exc:
        run.status = "failed"
        run.error_message = f"Unable to queue classification run: {exc}"[:2000]
        run.completed_at = datetime.now(UTC)
        db.commit()
        raise ApiError(
            code="CLASSIFICATION_RUN_QUEUE_FAILED",
            message="The classification run could not be queued.",
            status_code=503,
        ) from exc
    return _classification_run_response(run)
