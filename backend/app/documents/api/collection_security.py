"""Authenticated device, moderation, and notification controls for collections."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.errors import ApiError
from app.documents.api.collections import _enforce_collection_access_global
from app.documents.models.collection import CollectionChatMessage, DocumentCollection
from app.documents.models.collection_notification import CollectionNotification
from app.documents.models.collection_security import (
    CollectionChatBlock,
    CollectionChatReport,
    CollectionDevice,
    CollectionModerationAction,
    CollectionPushSubscription,
)
from app.documents.repositories.collection_notifications import CollectionNotificationsRepository
from app.documents.repositories.collections import CollectionsRepository
from app.documents.schemas.collection_security import (
    CollectionBlockRequest,
    CollectionDeviceResponse,
    CollectionDeviceUpsert,
    CollectionModerationActionResponse,
    CollectionModerationReportDetailResponse,
    CollectionModerationReportSummaryResponse,
    CollectionPushSubscriptionRequest,
    CollectionReportRequest,
    CollectionReportStatusUpdate,
)
from app.infra.database.session import get_db, set_db_tenant_context
from app.integrations.services.connectors.connector_secret_crypto import (
    ConnectorSecretCrypto,
    ConnectorSecretCryptoError,
)
from app.notifications.services.user_notifications import notify_role_assignees
from app.system.services.audit_service import AuditService
from app.system.services.rate_limit_service import RateLimitService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/collections", tags=["collection-security"])


def _rotate_sealed_chat_epoch(db: Session, *, collection: DocumentCollection, reason: str) -> None:
    """Rotate the sealed-chat epoch when encryption is enabled (no-op otherwise)."""
    if not bool(getattr(collection, "chat_encryption_enabled", False)):
        return
    from app.documents.services.collection_chat_encryption import (
        ChatEncryptionNotConfiguredError,
        rotate_epoch,
    )

    try:
        rotate_epoch(db, collection=collection, reason=reason)
    except ChatEncryptionNotConfiguredError:
        logger.warning(
            "Skipping sealed-chat rotation for collection %s: chat keyring is not configured",
            collection.id,
        )


@router.get(
    "/security/push-config", dependencies=[Depends(require_permissions("collections:read"))]
)
def get_push_config() -> dict[str, str | bool | None]:
    """Expose only the public VAPID key; private delivery credentials stay server-side."""
    from app.core.config import get_settings

    settings = get_settings()
    return {
        "enabled": bool(
            settings.web_push_vapid_private_key
            and settings.web_push_vapid_public_key
            and settings.web_push_subject
        ),
        "public_key": settings.web_push_vapid_public_key,
    }


@router.get(
    "/admin/security/reports",
    response_model=list[CollectionModerationReportSummaryResponse],
    dependencies=[Depends(require_permissions("collections:moderation:read"))],
)
def list_moderation_reports(
    response: Response,
    status: str | None = Query(
        default="open", pattern=r"^(open|reviewing|resolved|dismissed|all)$"
    ),
    report_id: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionModerationReportSummaryResponse]:
    query = db.query(CollectionChatReport).filter(CollectionChatReport.tenant_id == auth.tenant_id)
    if report_id is not None:
        query = query.filter(CollectionChatReport.id == report_id)
    elif status != "all":
        query = query.filter(CollectionChatReport.status == status)
    total = int(query.with_entities(func.count(CollectionChatReport.id)).scalar() or 0)
    rows = (
        query.outerjoin(
            DocumentCollection,
            and_(
                DocumentCollection.id == CollectionChatReport.collection_id,
                DocumentCollection.tenant_id == auth.tenant_id,
            ),
        )
        .with_entities(CollectionChatReport, DocumentCollection.name)
        .order_by(CollectionChatReport.created_at.desc(), CollectionChatReport.id.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Has-More"] = "true" if offset + len(rows) < total else "false"
    response.headers["X-Page-Offset"] = str(offset)
    responses = []
    for report, collection_name in rows:
        serialized = CollectionModerationReportSummaryResponse.model_validate(report).model_dump()
        serialized["collection_name"] = collection_name
        responses.append(CollectionModerationReportSummaryResponse.model_validate(serialized))
    AuditService(db).write_admin_read_event(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="admin.collection_moderation.reports.list.read",
        resource_type="collection_moderation_reports",
    )
    return responses


@router.get(
    "/admin/security/reports/{report_id}",
    response_model=CollectionModerationReportDetailResponse,
    dependencies=[Depends(require_permissions("collections:moderation:read"))],
)
def get_moderation_report(
    report_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CollectionModerationReportDetailResponse:
    result = (
        db.query(CollectionChatReport, DocumentCollection.name)
        .outerjoin(
            DocumentCollection,
            and_(
                DocumentCollection.id == CollectionChatReport.collection_id,
                DocumentCollection.tenant_id == auth.tenant_id,
            ),
        )
        .filter(
            CollectionChatReport.id == report_id,
            CollectionChatReport.tenant_id == auth.tenant_id,
        )
        .one_or_none()
    )
    if result is None:
        raise ApiError(
            code="REPORT_NOT_FOUND", message="Moderation report not found.", status_code=404
        )
    report, collection_name = result
    payload = CollectionModerationReportDetailResponse.model_validate(report).model_dump()
    payload["collection_name"] = collection_name
    AuditService(db).write_admin_read_event(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="admin.collection_moderation.report.read",
        resource_type="collection_moderation_report",
        resource_id=str(report_id),
    )
    return CollectionModerationReportDetailResponse.model_validate(payload)


@router.get(
    "/admin/security/reports/{report_id}/history",
    response_model=list[CollectionModerationActionResponse],
    dependencies=[Depends(require_permissions("collections:moderation:read"))],
)
def list_moderation_report_history(
    report_id: uuid.UUID,
    response: Response,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[CollectionModerationActionResponse]:
    report_exists = (
        db.query(CollectionChatReport.id)
        .filter(
            CollectionChatReport.id == report_id,
            CollectionChatReport.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if report_exists is None:
        raise ApiError(
            code="REPORT_NOT_FOUND", message="Moderation report not found.", status_code=404
        )
    query = db.query(CollectionModerationAction).filter(
        CollectionModerationAction.report_id == report_id,
        CollectionModerationAction.tenant_id == auth.tenant_id,
    )
    total = int(query.with_entities(func.count(CollectionModerationAction.id)).scalar() or 0)
    rows = (
        query.order_by(
            CollectionModerationAction.created_at.desc(), CollectionModerationAction.id.desc()
        )
        .limit(limit)
        .offset(offset)
        .all()
    )
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Has-More"] = "true" if offset + len(rows) < total else "false"
    response.headers["X-Page-Offset"] = str(offset)
    AuditService(db).write_admin_read_event(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="admin.collection_moderation.history.read",
        resource_type="collection_moderation_report_history",
        resource_id=str(report_id),
    )
    return [CollectionModerationActionResponse.model_validate(row) for row in rows]


@router.post(
    "/admin/security/reports/{report_id}",
    response_model=CollectionModerationReportSummaryResponse,
    dependencies=[Depends(require_permissions("collections:moderation:write"))],
)
def update_moderation_report(
    report_id: uuid.UUID,
    payload: CollectionReportStatusUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CollectionModerationReportSummaryResponse:
    row = (
        db.query(CollectionChatReport)
        .filter(
            CollectionChatReport.id == report_id, CollectionChatReport.tenant_id == auth.tenant_id
        )
        .with_for_update()
        .first()
    )
    if row is None:
        raise ApiError(
            code="REPORT_NOT_FOUND", message="Moderation report not found.", status_code=404
        )
    previous_status = row.status
    allowed_transitions = {
        "open": {"open", "reviewing", "resolved", "dismissed"},
        "reviewing": {"open", "reviewing", "resolved", "dismissed"},
        "resolved": {"open", "resolved"},
        "dismissed": {"open", "dismissed"},
    }
    if payload.status not in allowed_transitions.get(previous_status, set()):
        raise ApiError(
            code="INVALID_REPORT_STATUS_TRANSITION",
            message=f"A {previous_status} report can’t be changed directly to {payload.status}.",
            status_code=409,
        )
    row.status = payload.status
    if previous_status != payload.status:
        row.resolved_at = datetime.now(UTC) if payload.status in {"resolved", "dismissed"} else None
    if previous_status != payload.status:
        db.add(
            CollectionModerationAction(
                tenant_id=auth.tenant_id,
                report_id=row.id,
                actor_user_id=auth.user_id,
                actor_role="admin" if "admin" in auth.roles else "moderator",
                action_type="status_changed",
                previous_status=previous_status,
                new_status=payload.status,
            )
        )
    note = payload.moderator_note.strip() if payload.moderator_note else ""
    if note:
        db.add(
            CollectionModerationAction(
                tenant_id=auth.tenant_id,
                report_id=row.id,
                actor_user_id=auth.user_id,
                actor_role="admin" if "admin" in auth.roles else "moderator",
                action_type="note_added",
                new_status=payload.status,
                note=note,
            )
        )
    AuditService(db).write_event(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="admin.collection_moderation.report.updated",
        resource_type="collection_moderation_report",
        resource_id=str(report_id),
        details={"status": payload.status},
    )
    db.commit()
    db.refresh(row)
    return CollectionModerationReportSummaryResponse.model_validate(row)


def _collection(db: Session, collection_id: uuid.UUID, auth: AuthContext) -> DocumentCollection:
    repo = CollectionsRepository(db)
    collection = repo.get_by_id_global(collection_id=collection_id)
    if collection is None:
        raise ApiError(
            code="COLLECTION_NOT_FOUND", message="Qel Connect not found.", status_code=404
        )
    _enforce_collection_access_global(repo=repo, collection_id=collection_id, user_id=auth.user_id)
    return collection


def _notify_self(
    db: Session, *, auth: AuthContext, collection: DocumentCollection, event_type: str, message: str
) -> None:
    CollectionNotificationsRepository(db).create(
        CollectionNotification(
            recipient_user_id=auth.user_id,
            actor_user_id=auth.user_id,
            collection_id=collection.id,
            collection_name=collection.name,
            event_type=event_type,
            message=message,
            idempotency_key=f"{event_type}:{auth.user_id}:{collection.id}:{datetime.now(UTC).date().isoformat()}",
        )
    )


@router.get(
    "/security/devices",
    response_model=list[CollectionDeviceResponse],
    dependencies=[Depends(require_permissions("collections:read"))],
)
def list_collection_devices(
    auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> list[CollectionDeviceResponse]:
    rows = (
        db.query(CollectionDevice)
        .filter(
            CollectionDevice.tenant_id == auth.tenant_id, CollectionDevice.user_id == auth.user_id
        )
        .order_by(CollectionDevice.last_seen_at.desc())
        .all()
    )
    return [CollectionDeviceResponse.model_validate(row) for row in rows]


@router.post(
    "/security/devices",
    response_model=CollectionDeviceResponse,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def register_collection_device(
    payload: CollectionDeviceUpsert,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CollectionDeviceResponse:
    if payload.protocol_version not in {"legacy-shared-key", "signal-pattern-v1"}:
        raise ApiError(
            code="VALIDATION_ERROR",
            message="Unsupported Qel Connect protocol version.",
            status_code=422,
        )
    if payload.protocol_version == "signal-pattern-v1":
        if not payload.identity_public_key:
            raise ApiError(
                code="VALIDATION_ERROR",
                message="signal-pattern-v1 devices must register an X25519 identity public key.",
                status_code=422,
            )
        from app.documents.services.collection_chat_crypto import (
            validate_device_public_key,
        )

        try:
            validate_device_public_key(payload.identity_public_key)
        except Exception as exc:
            raise ApiError(
                code="VALIDATION_ERROR",
                message="identity_public_key is not a valid X25519 key.",
                status_code=422,
            ) from exc
    created = False
    row = (
        db.query(CollectionDevice)
        .filter(
            CollectionDevice.tenant_id == auth.tenant_id,
            CollectionDevice.user_id == auth.user_id,
            CollectionDevice.device_id == payload.device_id,
        )
        .first()
    )
    if row is None:
        row = CollectionDevice(
            tenant_id=auth.tenant_id, user_id=auth.user_id, device_id=payload.device_id
        )
        db.add(row)
        created = True
    row.label = payload.label
    row.identity_public_key = payload.identity_public_key
    row.protocol_version = payload.protocol_version
    row.revoked_at = None
    row.last_seen_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    if created:
        CollectionNotificationsRepository(db).create(
            CollectionNotification(
                recipient_user_id=auth.user_id,
                actor_user_id=auth.user_id,
                collection_id=None,
                collection_name="Account Security",
                event_type="device_registered",
                message=f"A new {row.label} device was linked to your account.",
                idempotency_key=f"device-registered:{row.id}",
            )
        )
        db.commit()
    return CollectionDeviceResponse.model_validate(row)


@router.delete(
    "/security/devices/{device_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def revoke_collection_device(
    device_id: str, auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> Response:
    row = (
        db.query(CollectionDevice)
        .filter(
            CollectionDevice.tenant_id == auth.tenant_id,
            CollectionDevice.user_id == auth.user_id,
            CollectionDevice.device_id == device_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(code="DEVICE_NOT_FOUND", message="Device not found.", status_code=404)
    row.revoked_at = datetime.now(UTC)
    db.commit()
    CollectionNotificationsRepository(db).create(
        CollectionNotification(
            recipient_user_id=auth.user_id,
            actor_user_id=auth.user_id,
            collection_id=None,
            collection_name="Account Security",
            event_type="device_revoked",
            message=f"The {row.label} device was revoked.",
            idempotency_key=f"device-revoked:{row.id}:{row.revoked_at.isoformat()}",
        )
    )
    db.commit()
    return Response(status_code=204)


@router.post(
    "/{collection_id}/security/blocks",
    status_code=201,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def block_collection_member(
    collection_id: uuid.UUID,
    payload: CollectionBlockRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    collection = _collection(db, collection_id, auth)
    if payload.user_id == auth.user_id:
        raise ApiError(
            code="VALIDATION_ERROR", message="You cannot block yourself.", status_code=422
        )
    repo = CollectionsRepository(db)
    _enforce_collection_access_global(
        repo=repo, collection_id=collection_id, user_id=payload.user_id
    )
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(CollectionChatBlock)
        .filter(
            CollectionChatBlock.collection_id == collection_id,
            CollectionChatBlock.blocker_user_id == auth.user_id,
            CollectionChatBlock.blocked_user_id == payload.user_id,
        )
        .first()
    )
    if row is None:
        db.add(
            CollectionChatBlock(
                tenant_id=collection.tenant_id,
                collection_id=collection_id,
                blocker_user_id=auth.user_id,
                blocked_user_id=payload.user_id,
                reason=payload.reason,
            )
        )
        _rotate_sealed_chat_epoch(db, collection=collection, reason="member-blocked")
        db.commit()
    return {"status": "blocked"}


@router.delete(
    "/{collection_id}/security/blocks/{user_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def unblock_collection_member(
    collection_id: uuid.UUID,
    user_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    collection = _collection(db, collection_id, auth)
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(CollectionChatBlock)
        .filter(
            CollectionChatBlock.collection_id == collection.id,
            CollectionChatBlock.blocker_user_id == auth.user_id,
            CollectionChatBlock.blocked_user_id == user_id,
        )
        .first()
    )
    if row is not None:
        db.delete(row)
        _rotate_sealed_chat_epoch(db, collection=collection, reason="member-unblocked")
        db.commit()
    return Response(status_code=204)


@router.post(
    "/{collection_id}/security/reports",
    status_code=201,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def report_collection_member(
    collection_id: uuid.UUID,
    payload: CollectionReportRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    from app.core.config import get_settings

    collection = _collection(db, collection_id, auth)
    settings = get_settings()
    RateLimitService(settings).enforce_counter(
        key=f"rate_limit:collection_report:{auth.user_id}:{collection_id}",
        limit=settings.collection_reports_per_user_per_5_minutes,
        window_seconds=300,
        scope="collection_report",
    )
    repo = CollectionsRepository(db)
    if payload.reported_user_id is not None:
        _enforce_collection_access_global(
            repo=repo, collection_id=collection_id, user_id=payload.reported_user_id
        )
    if payload.message_id is not None:
        message = (
            db.query(CollectionChatMessage)
            .filter(
                CollectionChatMessage.id == payload.message_id,
                CollectionChatMessage.collection_id == collection_id,
            )
            .first()
        )
        if message is None:
            raise ApiError(
                code="MESSAGE_NOT_FOUND",
                message="Message not found in this Qel Connect space.",
                status_code=404,
            )
        if payload.reported_user_id is not None and message.user_id != payload.reported_user_id:
            raise ApiError(
                code="REPORT_TARGET_MISMATCH",
                message="The reported user does not own this message.",
                status_code=422,
            )
    set_db_tenant_context(db, "bypass")
    report = CollectionChatReport(
        tenant_id=collection.tenant_id,
        collection_id=collection_id,
        reporter_user_id=auth.user_id,
        reported_user_id=payload.reported_user_id,
        message_id=payload.message_id,
        reason=payload.reason,
        details=payload.details,
    )
    db.add(report)
    db.flush()
    db.add(
        CollectionModerationAction(
            tenant_id=collection.tenant_id,
            report_id=report.id,
            actor_user_id=auth.user_id,
            actor_role="reporter",
            action_type="report_created",
            new_status="open",
        )
    )
    notify_role_assignees(
        db,
        role_name="collection_moderator",
        tenant_id=collection.tenant_id,
        event_domain="collection_moderation",
        event_type="report_created",
        title="New Qel Connect report",
        message="A member submitted a report that needs review.",
        href=f"/dashboard/admin/collections/moderation?report={report.id}",
        resource_id=report.id,
    )
    db.commit()
    return {"status": "reported"}


@router.post(
    "/security/push-subscriptions",
    status_code=201,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def register_push_subscription(
    payload: CollectionPushSubscriptionRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not payload.endpoint.startswith("https://"):
        raise ApiError(
            code="VALIDATION_ERROR", message="Push endpoints must use HTTPS.", status_code=422
        )
    try:
        encrypted = ConnectorSecretCrypto().encrypt(
            payload.auth, aad=f"collection-push:{auth.tenant_id}:{auth.user_id}".encode()
        )
    except ConnectorSecretCryptoError as exc:
        raise ApiError(
            code="PUSH_NOT_CONFIGURED",
            message="Push secret encryption is not configured on this deployment.",
            status_code=503,
        ) from exc
    row = (
        db.query(CollectionPushSubscription)
        .filter(
            CollectionPushSubscription.tenant_id == auth.tenant_id,
            CollectionPushSubscription.user_id == auth.user_id,
            CollectionPushSubscription.endpoint == payload.endpoint,
        )
        .first()
    )
    if row is None:
        row = CollectionPushSubscription(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            device_id=payload.device_id,
            endpoint=payload.endpoint,
            p256dh=payload.p256dh,
            auth_ciphertext=encrypted.ciphertext,
            auth_nonce=encrypted.nonce,
            auth_kid=encrypted.kid,
        )
        db.add(row)
    else:
        row.device_id = payload.device_id
        row.p256dh = payload.p256dh
        row.auth_ciphertext, row.auth_nonce, row.auth_kid = (
            encrypted.ciphertext,
            encrypted.nonce,
            encrypted.kid,
        )
        row.active = True
        row.failure_count = 0
    db.commit()
    return {"status": "registered"}


@router.delete(
    "/security/push-subscriptions",
    status_code=204,
    dependencies=[Depends(require_permissions("collections:write"))],
)
def remove_push_subscription(
    endpoint: str, auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> Response:
    row = (
        db.query(CollectionPushSubscription)
        .filter(
            CollectionPushSubscription.tenant_id == auth.tenant_id,
            CollectionPushSubscription.user_id == auth.user_id,
            CollectionPushSubscription.endpoint == endpoint,
        )
        .first()
    )
    if row is not None:
        row.active = False
        db.commit()
    return Response(status_code=204)
