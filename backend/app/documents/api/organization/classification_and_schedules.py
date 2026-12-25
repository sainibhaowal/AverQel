"""Documents organization API — routes part 3 (12 endpoints)."""

from __future__ import annotations

from fastapi import Depends, Query

from app.documents.api.organization.shared import (
    UTC,
    ApiError,
    AuthContext,
    AutomationScheduleCreate,
    AutomationScheduleUpdate,
    ClassificationRuleUpdate,
    DocumentAutomationSchedule,
    DocumentAutomationScheduleRun,
    DocumentClassificationApplication,
    DocumentClassificationRule,
    DocumentClassificationRun,
    DocumentsRepository,
    Session,
    _automation_schedule_response,
    _automation_schedule_run_response,
    _classification_rule_response,
    _classification_run_response,
    _get_automation_schedule,
    _get_classification_rule,
    _replace_schedule_rules,
    _scope,
    _validate_classification_targets,
    _validate_schedule_rules,
    datetime,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    next_schedule_run,
    require_permissions,
    require_request_tenant_id,
    router,
    select,
    uuid,
    validate_schedule_settings,
)


@router.get(
    "/classification-rules/runs/{run_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def get_classification_run(
    run_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    run = db.scalar(
        select(DocumentClassificationRun).where(
            DocumentClassificationRun.id == run_id,
            DocumentClassificationRun.tenant_id == auth.tenant_id,
        )
    )
    if run is None:
        raise ApiError(
            code="CLASSIFICATION_RUN_NOT_FOUND",
            message="Classification run was not found.",
            status_code=404,
        )
    return _classification_run_response(run)


@router.get(
    "/classification-rules/{rule_id}/runs",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_classification_runs(
    rule_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    _get_classification_rule(rule_id, auth, db)
    rows = db.scalars(
        select(DocumentClassificationRun)
        .where(
            DocumentClassificationRun.rule_id == rule_id,
            DocumentClassificationRun.tenant_id == auth.tenant_id,
        )
        .order_by(DocumentClassificationRun.created_at.desc(), DocumentClassificationRun.id.desc())
        .limit(limit)
    ).all()
    return {"items": [_classification_run_response(row) for row in rows]}


@router.get(
    "/classification-rules/documents/{document_id}/history",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def classification_history_for_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    document = DocumentsRepository(db).get_accessible_by_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        document_id=document_id,
        include_quarantined=True,
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND", message="Document was not found.", status_code=404
        )
    rows = db.execute(
        select(DocumentClassificationApplication, DocumentClassificationRule.name)
        .outerjoin(
            DocumentClassificationRule,
            DocumentClassificationRule.id == DocumentClassificationApplication.rule_id,
        )
        .where(
            DocumentClassificationApplication.tenant_id == auth.tenant_id,
            DocumentClassificationApplication.document_id == document_id,
        )
        .order_by(DocumentClassificationApplication.created_at.desc())
        .limit(100)
    ).all()
    return {
        "document_id": document_id,
        "items": [
            {
                "id": application.id,
                "rule_id": application.rule_id,
                "rule_name": rule_name or application.rule_name,
                "run_id": application.run_id,
                "source": application.source,
                "status": application.status,
                "actions": application.actions,
                "error_message": application.error_message,
                "created_at": application.created_at,
            }
            for application, rule_name in rows
        ],
    }


@router.patch(
    "/classification-rules/{rule_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def update_classification_rule(
    rule_id: uuid.UUID,
    payload: ClassificationRuleUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = db.scalar(
        select(DocumentClassificationRule).where(
            DocumentClassificationRule.id == rule_id,
            DocumentClassificationRule.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_NOT_FOUND",
            message="Classification rule was not found.",
            status_code=404,
        )
    if payload.name is not None:
        if not payload.name.strip():
            raise ApiError(
                code="CLASSIFICATION_RULE_FIELDS_REQUIRED",
                message="Rule name cannot be blank.",
                status_code=422,
            )
        row.name = payload.name.strip()
    if payload.filename_pattern is not None:
        if not payload.filename_pattern.strip():
            raise ApiError(
                code="CLASSIFICATION_RULE_FIELDS_REQUIRED",
                message="Filename pattern cannot be blank.",
                status_code=422,
            )
        row.filename_pattern = payload.filename_pattern.strip()
    if payload.content_type is not None:
        row.content_type = payload.content_type.strip() or None
    next_tag_id = payload.tag_id if "tag_id" in payload.model_fields_set else row.tag_id
    next_folder_id = payload.folder_id if "folder_id" in payload.model_fields_set else row.folder_id
    _validate_classification_targets(
        tenant_id=auth.tenant_id, tag_id=next_tag_id, folder_id=next_folder_id, db=db
    )
    if next_tag_id is None and next_folder_id is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_ACTION_REQUIRED",
            message="Choose a tag or folder action before saving a classification rule.",
            status_code=422,
        )
    if "tag_id" in payload.model_fields_set:
        row.tag_id = payload.tag_id
    if "folder_id" in payload.model_fields_set:
        row.folder_id = payload.folder_id
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.enabled is not None:
        row.enabled = payload.enabled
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


@router.delete(
    "/classification-rules/{rule_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def delete_classification_rule(
    rule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = db.scalar(
        select(DocumentClassificationRule).where(
            DocumentClassificationRule.id == rule_id,
            DocumentClassificationRule.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_NOT_FOUND",
            message="Classification rule was not found.",
            status_code=404,
        )
    db.delete(row)
    db.commit()


@router.get(
    "/automation-schedules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_automation_schedules(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentAutomationSchedule)
        .where(DocumentAutomationSchedule.tenant_id == auth.tenant_id)
        .order_by(DocumentAutomationSchedule.name)
    ).all()
    return {"items": [_automation_schedule_response(row, db) for row in rows]}


@router.post(
    "/automation-schedules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def create_automation_schedule(
    payload: AutomationScheduleCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    if not payload.name.strip():
        raise ApiError(
            code="AUTOMATION_SCHEDULE_NAME_REQUIRED",
            message="Schedule name cannot be blank.",
            status_code=422,
        )
    try:
        validate_schedule_settings(
            cadence=payload.cadence,
            timezone_name=payload.timezone,
            run_time=payload.run_time,
            weekday=payload.weekday,
        )
    except ValueError as exc:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_INVALID", message=str(exc), status_code=422
        ) from exc
    rule_ids = _validate_schedule_rules(tenant_id=auth.tenant_id, rule_ids=payload.rule_ids, db=db)
    row = DocumentAutomationSchedule(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        interval_seconds=payload.interval_seconds,
        cadence=payload.cadence,
        timezone=payload.timezone,
        run_time=payload.run_time,
        weekday=payload.weekday,
        enabled=payload.enabled,
    )
    row.next_run_at = next_schedule_run(row) if row.enabled else None
    db.add(row)
    _replace_schedule_rules(schedule=row, rule_ids=rule_ids, db=db)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="AUTOMATION_SCHEDULE_EXISTS",
            message="A schedule with this name already exists.",
            status_code=409,
        ) from exc
    return _automation_schedule_response(row, db)


@router.post(
    "/automation-schedules/{schedule_id}/run",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def run_automation_schedule(
    schedule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    schedule = _get_automation_schedule(schedule_id, auth, db)
    run = DocumentAutomationScheduleRun(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        schedule_id=schedule.id,
        schedule_name=schedule.name,
        actor_user_id=auth.user_id,
        source="manual",
        status="queued",
    )
    db.add(run)
    db.commit()
    try:
        from app.documents.workers.tasks_classification import run_automation_schedule_task

        run_automation_schedule_task.delay(str(run.id), str(auth.tenant_id))
    except Exception as exc:
        run.status = "failed"
        run.error_message = f"Unable to queue schedule run: {exc}"[:2000]
        run.completed_at = datetime.now(UTC)
        db.commit()
        raise ApiError(
            code="AUTOMATION_SCHEDULE_QUEUE_FAILED",
            message="The schedule run could not be queued.",
            status_code=503,
        ) from exc
    return _automation_schedule_run_response(run)


@router.get(
    "/automation-schedules/runs/{run_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def get_automation_schedule_run(
    run_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    run = db.scalar(
        select(DocumentAutomationScheduleRun).where(
            DocumentAutomationScheduleRun.id == run_id,
            DocumentAutomationScheduleRun.tenant_id == auth.tenant_id,
        )
    )
    if run is None:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_RUN_NOT_FOUND",
            message="Schedule run was not found.",
            status_code=404,
        )
    return _automation_schedule_run_response(run)


@router.get(
    "/automation-schedules/{schedule_id}/runs",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_automation_schedule_runs(
    schedule_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    _get_automation_schedule(schedule_id, auth, db)
    rows = db.scalars(
        select(DocumentAutomationScheduleRun)
        .where(
            DocumentAutomationScheduleRun.schedule_id == schedule_id,
            DocumentAutomationScheduleRun.tenant_id == auth.tenant_id,
        )
        .order_by(
            DocumentAutomationScheduleRun.created_at.desc(), DocumentAutomationScheduleRun.id.desc()
        )
        .limit(limit)
    ).all()
    return {"items": [_automation_schedule_run_response(row) for row in rows]}


@router.patch(
    "/automation-schedules/{schedule_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def update_automation_schedule(
    schedule_id: uuid.UUID,
    payload: AutomationScheduleUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_automation_schedule(schedule_id, auth, db)
    if payload.name is not None:
        if not payload.name.strip():
            raise ApiError(
                code="AUTOMATION_SCHEDULE_NAME_REQUIRED",
                message="Schedule name cannot be blank.",
                status_code=422,
            )
        row.name = payload.name.strip()
    if payload.interval_seconds is not None:
        row.interval_seconds = payload.interval_seconds
    if payload.cadence is not None:
        row.cadence = payload.cadence
    if payload.timezone is not None:
        row.timezone = payload.timezone
    if "run_time" in payload.model_fields_set:
        row.run_time = payload.run_time
    if "weekday" in payload.model_fields_set:
        row.weekday = payload.weekday
    if payload.enabled is not None:
        row.enabled = payload.enabled
    try:
        validate_schedule_settings(
            cadence=row.cadence,
            timezone_name=row.timezone,
            run_time=row.run_time,
            weekday=row.weekday,
        )
    except ValueError as exc:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_INVALID", message=str(exc), status_code=422
        ) from exc
    if payload.rule_ids is not None:
        _replace_schedule_rules(
            schedule=row,
            rule_ids=_validate_schedule_rules(
                tenant_id=auth.tenant_id, rule_ids=payload.rule_ids, db=db
            ),
            db=db,
        )
    if any(
        field in payload.model_fields_set
        for field in ("interval_seconds", "cadence", "timezone", "run_time", "weekday", "enabled")
    ):
        row.next_run_at = next_schedule_run(row) if row.enabled else None
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="AUTOMATION_SCHEDULE_EXISTS",
            message="A schedule with this name already exists.",
            status_code=409,
        ) from exc
    return _automation_schedule_response(row, db)


@router.delete(
    "/automation-schedules/{schedule_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def delete_automation_schedule(
    schedule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_automation_schedule(schedule_id, auth, db)
    db.delete(row)
    db.commit()
