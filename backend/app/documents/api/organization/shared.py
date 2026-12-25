from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.auth.tenancy import require_request_tenant_id
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.documents.models.organization import (
    DocumentAutomationSchedule,
    DocumentAutomationScheduleRule,
    DocumentAutomationScheduleRun,
    DocumentClassificationApplication,
    DocumentClassificationRule,
    DocumentClassificationRun,
    DocumentFolder,
    DocumentFolderAssignment,
    DocumentSavedView,
    DocumentSmartCollection,
    DocumentSmartCollectionEvaluation,
    DocumentTag,
    DocumentTagAssignment,
)
from app.documents.repositories.documents import DocumentsRepository
from app.documents.services.classification_service import ClassificationService
from app.documents.services.schedule_service import next_schedule_run, validate_schedule_settings
from app.documents.services.smart_collection_service import (
    SmartCollectionValidationError,
    new_evaluation,
    normalize_conditions,
)
from app.documents.services.smart_collection_service import (
    evaluate_smart_collection as evaluate_smart_collection_page,
)
from app.infra.database.session import get_db, set_db_tenant_context


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    color: str = Field(default="emerald", max_length=32)
    model_config = ConfigDict(extra="forbid")


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parent_id: uuid.UUID | None = None
    model_config = ConfigDict(extra="forbid")


class RenamePayload(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    model_config = ConfigDict(extra="forbid")


class TagUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    color: str = Field(default="emerald", max_length=32)
    model_config = ConfigDict(extra="forbid")


class SavedViewFilters(BaseModel):
    """The durable, API-safe subset of the Documents Hub filter contract."""

    q: str | None = Field(default=None, max_length=256)
    status: str | None = Field(default=None, max_length=32)
    content_type: str | None = Field(default=None, max_length=128)
    ocr_used: bool | None = None
    quarantined: bool | None = None
    tag_id: uuid.UUID | None = None
    created_from: date | None = None
    created_to: date | None = None
    model_config = ConfigDict(extra="forbid")


class SavedViewCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    filters: SavedViewFilters = Field(default_factory=SavedViewFilters)
    description: str = Field(default="", max_length=2000)
    model_config = ConfigDict(extra="forbid")


class SavedViewUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    filters: SavedViewFilters | None = None
    description: str | None = Field(default=None, max_length=2000)
    model_config = ConfigDict(extra="forbid")


def _saved_view_filters(filters: object) -> SavedViewFilters:
    """Validate persisted JSON too, while keeping old empty records readable."""
    if not isinstance(filters, dict):
        return SavedViewFilters()
    try:
        return SavedViewFilters.model_validate(filters)
    except ValueError as exc:
        raise ApiError(
            code="DOCUMENT_SAVED_VIEW_FILTERS_INVALID",
            message="This saved view contains invalid filters and must be edited before it can run.",
            status_code=422,
        ) from exc


def _saved_view_filter_json(filters: SavedViewFilters) -> dict:
    return filters.model_dump(mode="json", exclude_none=True)


def _validate_classification_targets(
    *,
    tenant_id: uuid.UUID,
    tag_id: uuid.UUID | None,
    folder_id: uuid.UUID | None,
    db: Session,
) -> None:
    if (
        tag_id
        and db.scalar(
            select(DocumentTag.id).where(
                DocumentTag.id == tag_id, DocumentTag.tenant_id == tenant_id
            )
        )
        is None
    ):
        raise ApiError(
            code="DOCUMENT_TAG_NOT_FOUND",
            message="Tag was not found in this organization.",
            status_code=404,
        )
    if (
        folder_id
        and db.scalar(
            select(DocumentFolder.id).where(
                DocumentFolder.id == folder_id, DocumentFolder.tenant_id == tenant_id
            )
        )
        is None
    ):
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND",
            message="Folder was not found in this organization.",
            status_code=404,
        )


def _classification_run_response(run: DocumentClassificationRun) -> dict:
    return {
        "id": run.id,
        "rule_id": run.rule_id,
        "actor_user_id": run.actor_user_id,
        "source": run.source,
        "status": run.status,
        "scanned_count": run.scanned_count,
        "matched_count": run.matched_count,
        "applied_count": run.applied_count,
        "failed_count": run.failed_count,
        "error_message": run.error_message,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


def _classification_rule_response(rule: DocumentClassificationRule, db: Session) -> dict:
    last_run = db.scalar(
        select(DocumentClassificationRun)
        .where(
            DocumentClassificationRun.tenant_id == rule.tenant_id,
            DocumentClassificationRun.rule_id == rule.id,
        )
        .order_by(DocumentClassificationRun.created_at.desc(), DocumentClassificationRun.id.desc())
        .limit(1)
    )
    tag_name = (
        db.scalar(select(DocumentTag.name).where(DocumentTag.id == rule.tag_id))
        if rule.tag_id
        else None
    )
    folder_name = (
        db.scalar(select(DocumentFolder.name).where(DocumentFolder.id == rule.folder_id))
        if rule.folder_id
        else None
    )
    return {
        "id": rule.id,
        "name": rule.name,
        "filename_pattern": rule.filename_pattern,
        "content_type": rule.content_type,
        "tag_id": rule.tag_id,
        "tag_name": tag_name,
        "folder_id": rule.folder_id,
        "folder_name": folder_name,
        "priority": rule.priority,
        "enabled": rule.enabled,
        "last_run": _classification_run_response(last_run) if last_run else None,
    }


class SmartCollectionCondition(BaseModel):
    field: str = Field(
        pattern="^(status|quarantined|ocr_confidence|content_type|filename|tag|folder)$"
    )
    operator: str = Field(
        pattern="^(equals|not_equals|contains|starts_with|greater_than|less_than)$"
    )
    value: str | float | bool
    model_config = ConfigDict(extra="forbid")


class SmartCollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    match_mode: str = Field(default="all", pattern="^(all|any)$")
    conditions: list[SmartCollectionCondition] = Field(min_length=1, max_length=12)
    model_config = ConfigDict(extra="forbid")


class SmartCollectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    match_mode: str | None = Field(default=None, pattern="^(all|any)$")
    conditions: list[SmartCollectionCondition] | None = Field(
        default=None, min_length=1, max_length=12
    )
    enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


class ClassificationRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    filename_pattern: str = Field(default="*", min_length=1, max_length=256)
    content_type: str | None = Field(default=None, max_length=128)
    tag_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    priority: int = Field(default=100, ge=0, le=10000)
    enabled: bool = True
    model_config = ConfigDict(extra="forbid")


class ClassificationRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    filename_pattern: str | None = Field(default=None, min_length=1, max_length=256)
    content_type: str | None = Field(default=None, max_length=128)
    tag_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)
    enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


class AutomationScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    interval_seconds: int = Field(default=3600, ge=60, le=31_536_000)
    cadence: str = Field(default="interval", pattern="^(interval|hourly|daily|weekly)$")
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    run_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    weekday: int | None = Field(default=None, ge=0, le=6)
    rule_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    enabled: bool = True
    model_config = ConfigDict(extra="forbid")


class AutomationScheduleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    interval_seconds: int | None = Field(default=None, ge=60, le=31_536_000)
    cadence: str | None = Field(default=None, pattern="^(interval|hourly|daily|weekly)$")
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    run_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    weekday: int | None = Field(default=None, ge=0, le=6)
    rule_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


def _scope(request_tenant_id: uuid.UUID, auth: AuthContext, db: Session) -> None:
    if request_tenant_id != auth.tenant_id:
        raise ApiError(
            code="TENANT_SCOPE_MISMATCH", message="Tenant scope mismatch.", status_code=403
        )
    set_db_tenant_context(db, auth.tenant_id)


def _smart_collection_evaluation_response(
    evaluation: DocumentSmartCollectionEvaluation | None,
) -> dict | None:
    if evaluation is None:
        return None
    return {
        "id": evaluation.id,
        "collection_id": evaluation.collection_id,
        "collection_name": evaluation.collection_name,
        "actor_user_id": evaluation.actor_user_id,
        "status": evaluation.status,
        "scanned_count": evaluation.scanned_count,
        "matched_count": evaluation.matched_count,
        "duration_ms": evaluation.duration_ms,
        "error_message": evaluation.error_message,
        "created_at": evaluation.created_at,
        "started_at": evaluation.started_at,
        "completed_at": evaluation.completed_at,
    }


def _smart_collection_response(collection: DocumentSmartCollection, db: Session) -> dict:
    latest = db.scalar(
        select(DocumentSmartCollectionEvaluation)
        .where(
            DocumentSmartCollectionEvaluation.tenant_id == collection.tenant_id,
            DocumentSmartCollectionEvaluation.collection_id == collection.id,
        )
        .order_by(
            DocumentSmartCollectionEvaluation.created_at.desc(),
            DocumentSmartCollectionEvaluation.id.desc(),
        )
        .limit(1)
    )
    return {
        "id": collection.id,
        "name": collection.name,
        "match_mode": collection.match_mode,
        "conditions": collection.conditions,
        "enabled": collection.enabled,
        "match_count": latest.matched_count if latest and latest.status == "completed" else None,
        "match_count_stale": latest is None,
        "created_at": collection.created_at,
        "updated_at": collection.updated_at,
        "last_evaluation": _smart_collection_evaluation_response(latest),
    }


def _get_smart_collection(
    collection_id: uuid.UUID, auth: AuthContext, db: Session
) -> DocumentSmartCollection:
    row = db.scalar(
        select(DocumentSmartCollection).where(
            DocumentSmartCollection.id == collection_id,
            DocumentSmartCollection.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="SMART_COLLECTION_NOT_FOUND",
            message="Smart collection was not found.",
            status_code=404,
        )
    return row


def _smart_collection_documents_response(
    *,
    collection: DocumentSmartCollection,
    page_result,
    evaluation: DocumentSmartCollectionEvaluation | None,
) -> dict:
    return {
        "collection_id": collection.id,
        "name": collection.name,
        "enabled": collection.enabled,
        "page": page_result.page,
        "page_size": page_result.page_size,
        "total": page_result.total,
        "scanned_count": page_result.scanned_count,
        "duration_ms": page_result.duration_ms,
        "evaluated_at": page_result.evaluated_at,
        "evaluation": _smart_collection_evaluation_response(evaluation),
        "items": [
            {
                "document_id": document.id,
                "filename": document.filename,
                "status": document.status,
                "content_type": document.content_type,
                "quarantined": document.quarantined,
                "extraction_coverage_score": document.extraction_coverage_score,
            }
            for document in page_result.items
        ],
    }


def _get_classification_rule(
    rule_id: uuid.UUID, auth: AuthContext, db: Session
) -> DocumentClassificationRule:
    rule = db.scalar(
        select(DocumentClassificationRule).where(
            DocumentClassificationRule.id == rule_id,
            DocumentClassificationRule.tenant_id == auth.tenant_id,
        )
    )
    if rule is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_NOT_FOUND",
            message="Classification rule was not found.",
            status_code=404,
        )
    return rule


def _automation_schedule_run_response(run: DocumentAutomationScheduleRun | None) -> dict | None:
    if run is None:
        return None
    return {
        "id": run.id,
        "schedule_id": run.schedule_id,
        "schedule_name": run.schedule_name,
        "actor_user_id": run.actor_user_id,
        "source": run.source,
        "status": run.status,
        "scanned_count": run.scanned_count,
        "matched_count": run.matched_count,
        "applied_count": run.applied_count,
        "failed_count": run.failed_count,
        "error_message": run.error_message,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


def _get_automation_schedule(
    schedule_id: uuid.UUID, auth: AuthContext, db: Session
) -> DocumentAutomationSchedule:
    row = db.scalar(
        select(DocumentAutomationSchedule).where(
            DocumentAutomationSchedule.id == schedule_id,
            DocumentAutomationSchedule.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_NOT_FOUND",
            message="Automation schedule was not found.",
            status_code=404,
        )
    return row


def _validate_schedule_rules(
    *, tenant_id: uuid.UUID, rule_ids: list[uuid.UUID] | None, db: Session
) -> list[uuid.UUID]:
    unique_ids = list(dict.fromkeys(rule_ids or []))
    if not unique_ids:
        return []
    found = db.scalars(
        select(DocumentClassificationRule.id).where(
            DocumentClassificationRule.tenant_id == tenant_id,
            DocumentClassificationRule.id.in_(unique_ids),
        )
    ).all()
    if len(found) != len(unique_ids):
        raise ApiError(
            code="AUTOMATION_SCHEDULE_RULE_NOT_FOUND",
            message="Every selected rule must belong to this organization.",
            status_code=404,
        )
    return unique_ids


def _replace_schedule_rules(
    *, schedule: DocumentAutomationSchedule, rule_ids: list[uuid.UUID], db: Session
) -> None:
    db.query(DocumentAutomationScheduleRule).filter(
        DocumentAutomationScheduleRule.schedule_id == schedule.id,
        DocumentAutomationScheduleRule.tenant_id == schedule.tenant_id,
    ).delete(synchronize_session=False)
    for rule_id in rule_ids:
        db.add(
            DocumentAutomationScheduleRule(
                id=generate_uuid7_with_fallback(),
                tenant_id=schedule.tenant_id,
                schedule_id=schedule.id,
                rule_id=rule_id,
            )
        )


def _automation_schedule_response(schedule: DocumentAutomationSchedule, db: Session) -> dict:
    rule_rows = db.execute(
        select(DocumentAutomationScheduleRule.rule_id, DocumentClassificationRule.name)
        .outerjoin(
            DocumentClassificationRule,
            (DocumentClassificationRule.id == DocumentAutomationScheduleRule.rule_id)
            & (DocumentClassificationRule.tenant_id == schedule.tenant_id),
        )
        .where(
            DocumentAutomationScheduleRule.schedule_id == schedule.id,
            DocumentAutomationScheduleRule.tenant_id == schedule.tenant_id,
        )
        .order_by(DocumentClassificationRule.priority, DocumentClassificationRule.name)
    ).all()
    latest_run = db.scalar(
        select(DocumentAutomationScheduleRun)
        .where(
            DocumentAutomationScheduleRun.tenant_id == schedule.tenant_id,
            DocumentAutomationScheduleRun.schedule_id == schedule.id,
        )
        .order_by(
            DocumentAutomationScheduleRun.created_at.desc(), DocumentAutomationScheduleRun.id.desc()
        )
        .limit(1)
    )
    return {
        "id": schedule.id,
        "name": schedule.name,
        "interval_seconds": schedule.interval_seconds,
        "cadence": schedule.cadence,
        "timezone": schedule.timezone,
        "run_time": schedule.run_time,
        "weekday": schedule.weekday,
        "enabled": schedule.enabled,
        "rule_ids": [rule_id for rule_id, _ in rule_rows],
        "rule_names": [name for _, name in rule_rows if name],
        "runs_all_enabled_rules": not rule_rows,
        "last_run_at": schedule.last_run_at,
        "next_run_at": schedule.next_run_at,
        "last_run": _automation_schedule_run_response(latest_run),
    }


router = APIRouter(prefix="/documents/organization", tags=["documents-organization"])

__all__ = [
    "APIRouter",
    "ApiError",
    "AuthContext",
    "AutomationScheduleCreate",
    "AutomationScheduleUpdate",
    "BaseModel",
    "ClassificationRuleCreate",
    "ClassificationRuleUpdate",
    "ClassificationService",
    "ConfigDict",
    "Depends",
    "DocumentAutomationSchedule",
    "DocumentAutomationScheduleRule",
    "DocumentAutomationScheduleRun",
    "DocumentClassificationApplication",
    "DocumentClassificationRule",
    "DocumentClassificationRun",
    "DocumentFolder",
    "DocumentFolderAssignment",
    "DocumentSavedView",
    "DocumentSmartCollection",
    "DocumentSmartCollectionEvaluation",
    "DocumentTag",
    "DocumentTagAssignment",
    "DocumentsRepository",
    "Field",
    "FolderCreate",
    "Query",
    "RenamePayload",
    "SavedViewCreate",
    "SavedViewFilters",
    "SavedViewUpdate",
    "Session",
    "SmartCollectionCondition",
    "SmartCollectionCreate",
    "SmartCollectionUpdate",
    "SmartCollectionValidationError",
    "TagCreate",
    "TagUpdate",
    "UTC",
    "_automation_schedule_response",
    "_automation_schedule_run_response",
    "_classification_rule_response",
    "_classification_run_response",
    "_get_automation_schedule",
    "_get_classification_rule",
    "_get_smart_collection",
    "_replace_schedule_rules",
    "_saved_view_filter_json",
    "_saved_view_filters",
    "_scope",
    "_smart_collection_documents_response",
    "_smart_collection_evaluation_response",
    "_smart_collection_response",
    "_validate_classification_targets",
    "_validate_schedule_rules",
    "date",
    "datetime",
    "evaluate_smart_collection_page",
    "func",
    "generate_uuid7_with_fallback",
    "get_auth_context",
    "get_db",
    "new_evaluation",
    "next_schedule_run",
    "normalize_conditions",
    "require_permissions",
    "require_request_tenant_id",
    "router",
    "select",
    "set_db_tenant_context",
    "time",
    "uuid",
    "validate_schedule_settings",
]
