from __future__ import annotations

import asyncio
import base64
import binascii
import csv
import difflib
import hashlib
import io
import json
import logging
import secrets
import shutil
import time
import uuid
import zipfile
from collections.abc import AsyncIterator, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.dependencies import (
    AuthContext,
    build_auth_context_from_jwt,
    decode_access_token,
    get_auth_context,
)
from app.auth.models.user import User
from app.auth.rbac import require_permissions, resolve_permissions
from app.auth.tenancy import require_request_tenant_id
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.documents.models.document import Document
from app.documents.models.document_chunk import DocumentChunk
from app.documents.models.organization import (
    DocumentAIAction,
    DocumentFolder,
    DocumentFolderAssignment,
    DocumentShare,
    DocumentShareLink,
    DocumentSmartCollection,
    DocumentTag,
    DocumentTagAssignment,
    DocumentWebhookDelivery,
    DocumentWebhookSubscription,
)
from app.documents.schemas.documents import (
    BulkDocumentActionRequest,
    BulkDocumentActionResponse,
    BulkDocumentExportRequest,
    DeleteBatchRequest,
    DeleteBatchResponse,
    DocumentAIActionRequest,
    DocumentAIActionResponse,
    DocumentChunksResponse,
    DocumentCommentCreate,
    DocumentCommentResponse,
    DocumentCommentUpdate,
    DocumentCsvPageResponse,
    DocumentListResponse,
    DocumentMetadataResponse,
    DocumentObservabilityResponse,
    DocumentQualityResponse,
    DocumentShareCreate,
    DocumentShareLinkCreate,
    DocumentShareLinkResolveResponse,
    DocumentShareLinkResponse,
    DocumentShareResponse,
    DocumentStatusResponse,
    DocumentUploadResponse,
    DocumentVersionDiffResponse,
    DocumentVersionsResponse,
    DocumentWebhookCreate,
    DocumentWebhookDeliveryResponse,
    DocumentWebhookResponse,
    DocumentWebhookUpdate,
    DuplicateDocumentGroup,
    DuplicateDocumentResponse,
    SupportedFormatEntry,
    SupportedFormatsResponse,
)
from app.documents.services.pdf_render_service import PdfRenderService
from app.documents.services.smart_collection_service import evaluate_smart_collection
from app.documents.services.webhook_security import (
    WebhookEndpointError,
    validate_webhook_endpoint,
)
from app.infra.database.session import get_db, set_db_tenant_context
from app.ingestion.models.job import IngestionJob
from app.ingestion.services.conversion.conversion_service import ConversionService
from app.ingestion.services.parsing.extraction_quality import confidence_band
from app.ingestion.services.pipeline.service import IngestionService
from app.integrations.services.connectors.connector_secret_crypto import (
    ConnectorSecretCrypto,
    ConnectorSecretCryptoError,
)
from app.query.models.comment import Comment
from app.query.services.retrieval.dataset_indexing import QueryDatasetIndexService
from app.realtime.services.event_bus import publish_event
from app.storage.models.storage_cleanup import StorageCleanupJob
from app.storage.services.storage_service import StorageService
from app.system.services.audit_service import AuditService
from app.system.services.rate_limit_service import RateLimitService

logger = logging.getLogger(__name__)

UPLOAD_FILE_INPUT = File(...)

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

_HEAVY_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tiff",
    ".tif",
    ".bmp",
    ".webp",
    ".docx",
    ".pptx",
    ".xlsx",
    ".doc",
    ".ppt",
    ".xls",
}

_MAX_DOCUMENT_EXPORT_BYTES = 50 * 1024 * 1024


def _webhook_response(
    row: DocumentWebhookSubscription, *, secret: str | None = None
) -> DocumentWebhookResponse:
    return DocumentWebhookResponse(
        id=row.id,
        endpoint_url=row.endpoint_url,
        event_types=list(row.event_types or []),
        active=row.active,
        failure_count=row.failure_count,
        last_error=row.last_error,
        disabled_reason=row.disabled_reason,
        secret_rotated_at=row.secret_rotated_at,
        created_at=row.created_at,
        secret=secret,
    )


def _enforce_tenant_scope(request_tenant_id: uuid.UUID, auth: AuthContext) -> None:
    if request_tenant_id != auth.tenant_id:
        raise ApiError(
            code="TENANT_SCOPE_MISMATCH",
            message="Token tenant scope does not match requested tenant.",
            status_code=403,
        )


def _coerce_audit_details(details: dict[str, object] | None) -> dict[str, str] | None:
    if details is None:
        return None
    return {key: str(value) for key, value in details.items()}


def _safe_audit_commit(
    *,
    db: Session,
    tenant_id: uuid.UUID,
    action: str,
    actor_user_id: uuid.UUID,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, object] | None = None,
) -> None:
    try:
        AuditService(db).write_event(
            tenant_id=tenant_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            actor_user_id=actor_user_id,
            details=_coerce_audit_details(details) or {},
        )
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.warning(
            "Failed to persist document audit event.",
            extra={
                "tenant_id": str(tenant_id),
                "actor_user_id": str(actor_user_id),
                "action": action,
                "resource_id": resource_id,
            },
            exc_info=True,
        )


def _delete_document_object_or_queue(
    *,
    db: Session,
    settings: Settings,
    document: Document,
) -> None:
    """Delete a document's private blob, with durable retry on storage failure."""
    if not document.storage_bucket or not document.storage_object_key:
        return

    try:
        StorageService(settings).delete_object(
            bucket=document.storage_bucket,
            object_key=document.storage_object_key,
            raise_on_error=True,
        )
        return
    except Exception:  # noqa: BLE001
        logger.error(
            "Document blob deletion deferred to durable cleanup.",
            extra={
                "tenant_id": str(document.tenant_id),
                "document_id": str(document.id),
            },
        )
        db.add(
            StorageCleanupJob(
                tenant_id=document.tenant_id,
                owner_user_id=document.uploaded_by_user_id,
                bucket=document.storage_bucket,
                object_key=document.storage_object_key,
            )
        )


def _delete_grounded_query_derivatives(
    *,
    db: Session,
    settings: Settings,
    documents: list[Document],
) -> None:
    """Delete table-index metadata and queue derivative blobs for safe cleanup."""
    if not documents:
        return
    tenant_id = documents[0].tenant_id
    service = QueryDatasetIndexService(db=db, settings=settings)
    objects = service.delete_indexes_for_documents(
        tenant_id=tenant_id,
        document_ids=[document.id for document in documents],
    )
    db.commit()
    owners = {document.id: document.uploaded_by_user_id for document in documents}
    storage = StorageService(settings)
    for bucket, object_key in objects:
        # Keys are generated under <tenant>/<document>/ by StorageService.
        try:
            document_id = (
                uuid.UUID(object_key.split("/", 2)[1])
                if object_key.startswith(f"{tenant_id}/")
                else None
            )
        except (IndexError, ValueError):
            document_id = None
        owner_id = owners.get(document_id) if document_id is not None else None
        if owner_id is None:
            logger.error(
                "Refusing to delete a Grounded Query derivative with an unexpected object key."
            )
            continue
        try:
            storage.delete_tenant_object(
                tenant_id=tenant_id,
                bucket=bucket,
                object_key=object_key,
                raise_on_error=True,
            )
        except Exception:  # noqa: BLE001
            logger.warning(
                "Grounded Query derivative cleanup deferred.",
                extra={"tenant_id": str(tenant_id)},
            )
            db.add(
                StorageCleanupJob(
                    tenant_id=tenant_id,
                    owner_user_id=owner_id,
                    bucket=bucket,
                    object_key=object_key,
                )
            )
    db.commit()


def _document_metadata_response(doc: Document) -> DocumentMetadataResponse:
    return DocumentMetadataResponse(
        document_id=doc.id,
        status=doc.status,
        processing_progress=doc.processing_progress,
        quarantined=doc.quarantined,
        information_yield=doc.information_yield,
        extraction_method=doc.extraction_method,
        extraction_coverage_score=doc.extraction_coverage_score,
        extraction_ocr_used=doc.extraction_ocr_used,
        extraction_vision_used=doc.extraction_vision_used,
        extraction_warnings=list(doc.extraction_warnings or []),
        extraction_confidence_band=confidence_band(doc.extraction_coverage_score),
        filename=doc.filename,
        content_type=doc.content_type,
        size_bytes=doc.size_bytes,
        sha256_hash=doc.sha256_hash,
        storage_bucket=doc.storage_bucket,
        storage_object_key=doc.storage_object_key,
        version=doc.version,
        parent_document_id=doc.parent_document_id,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _attach_document_tags(
    db: Session, tenant_id: uuid.UUID, responses: list[DocumentMetadataResponse]
) -> list[DocumentMetadataResponse]:
    """Add tenant-scoped tag names to list responses without changing visibility."""
    if not responses:
        return responses
    document_ids = [item.document_id for item in responses]
    rows = (
        db.query(
            DocumentTagAssignment.document_id,
            DocumentTag.id,
            DocumentTag.name,
            DocumentTag.color,
        )
        .join(DocumentTag, DocumentTag.id == DocumentTagAssignment.tag_id)
        .filter(
            DocumentTagAssignment.tenant_id == tenant_id,
            DocumentTagAssignment.document_id.in_(document_ids),
            DocumentTag.tenant_id == tenant_id,
        )
        .all()
    )
    tags_by_document: dict[uuid.UUID, list[dict[str, str]]] = {}
    for document_id, tag_id, tag_name, tag_color in rows:
        tags_by_document.setdefault(document_id, []).append(
            {"id": str(tag_id), "name": tag_name, "color": tag_color}
        )
    for item in responses:
        item.tags = tags_by_document.get(item.document_id, [])
    return responses


def _choose_ingestion_queue(filename: str | None) -> str:
    suffix = Path(filename or "").suffix.lower()
    return "ingestion_heavy" if suffix in _HEAVY_EXTENSIONS else "ingestion_light"


def _inline_content_disposition(filename: str) -> str:
    safe_name = Path(filename).name.replace("\r", "").replace("\n", "") or "document"
    return f"inline; filename*=UTF-8''{quote(safe_name)}"


def _attachment_content_disposition(filename: str) -> str:
    safe_name = Path(filename).name.replace("\r", "").replace("\n", "") or "document"
    return f"attachment; filename*=UTF-8''{quote(safe_name)}"


def _single_chunk_iter(payload: bytes) -> Iterable[bytes]:
    yield payload


def _build_stream_auth_context(
    *,
    token: str,
    db: Session,
    settings: Settings,
) -> AuthContext:
    cleaned = token.strip()
    if not cleaned:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="Access token is required for document event streaming.",
            status_code=401,
        )

    claims = decode_access_token(cleaned, settings)
    auth = build_auth_context_from_jwt(claims=claims, x_tenant_id=None, db=db)
    granted = resolve_permissions(
        roles=frozenset(auth.roles),
        direct_permissions=getattr(auth, "permissions", frozenset()),
    )
    if "documents:read" not in granted:
        raise ApiError(
            code="FORBIDDEN",
            message="Insufficient permissions for document event streaming.",
            status_code=403,
            details={"missing_permissions": ["documents:read"]},
        )
    return auth


def _consume_stream_ticket(*, ticket: str, db: Session, settings: Settings) -> AuthContext:
    cleaned = ticket.strip()
    if not cleaned:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="A document event stream ticket is required.",
            status_code=401,
        )

    service = IngestionService(db=db, settings=settings)
    key = f"document_event_stream_ticket:{cleaned}"
    raw = service.redis.get(key)
    if raw is None:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The document event stream ticket is invalid or expired.",
            status_code=401,
        )
    service.redis.delete(key)
    try:
        payload = json.loads(raw)
        auth = AuthContext(
            user_id=uuid.UUID(str(payload["user_id"])),
            tenant_id=uuid.UUID(str(payload["tenant_id"])),
            roles=frozenset(str(role) for role in payload.get("roles", [])),
            permissions=frozenset(str(permission) for permission in payload.get("permissions", [])),
            token_id=str(payload.get("token_id") or "document-stream-ticket"),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="The document event stream ticket is invalid.",
            status_code=401,
        ) from exc

    granted = resolve_permissions(
        roles=frozenset(auth.roles),
        direct_permissions=getattr(auth, "permissions", frozenset()),
    )
    if "documents:read" not in granted:
        raise ApiError(
            code="FORBIDDEN",
            message="Insufficient permissions for document event streaming.",
            status_code=403,
            details={"missing_permissions": ["documents:read"]},
        )
    return auth


def get_storage_service(settings: Settings = Depends(get_settings)) -> StorageService:
    return StorageService(settings)


router = APIRouter(prefix="/documents", tags=["documents"])

__all__ = [
    "router",
    "APIRouter",
    "Any",
    "ApiError",
    "AsyncIterator",
    "AuditService",
    "AuthContext",
    "BulkDocumentActionRequest",
    "BulkDocumentActionResponse",
    "BulkDocumentExportRequest",
    "Comment",
    "ConnectorSecretCrypto",
    "ConnectorSecretCryptoError",
    "ConversionService",
    "DeleteBatchRequest",
    "DeleteBatchResponse",
    "Depends",
    "Document",
    "DocumentAIAction",
    "DocumentAIActionRequest",
    "DocumentAIActionResponse",
    "DocumentChunk",
    "DocumentChunksResponse",
    "DocumentCommentCreate",
    "DocumentCommentResponse",
    "DocumentCommentUpdate",
    "DocumentCsvPageResponse",
    "DocumentFolder",
    "DocumentFolderAssignment",
    "DocumentListResponse",
    "DocumentMetadataResponse",
    "DocumentObservabilityResponse",
    "DocumentQualityResponse",
    "DocumentShare",
    "DocumentShareCreate",
    "DocumentShareLink",
    "DocumentShareLinkCreate",
    "DocumentShareLinkResolveResponse",
    "DocumentShareLinkResponse",
    "DocumentShareResponse",
    "DocumentSmartCollection",
    "DocumentStatusResponse",
    "DocumentTag",
    "DocumentTagAssignment",
    "DocumentUploadResponse",
    "DocumentVersionDiffResponse",
    "DocumentVersionsResponse",
    "DocumentWebhookCreate",
    "DocumentWebhookDelivery",
    "DocumentWebhookDeliveryResponse",
    "DocumentWebhookResponse",
    "DocumentWebhookSubscription",
    "DocumentWebhookUpdate",
    "DuplicateDocumentGroup",
    "DuplicateDocumentResponse",
    "File",
    "Header",
    "IngestionJob",
    "IngestionService",
    "Iterable",
    "Path",
    "PdfRenderService",
    "Query",
    "QueryDatasetIndexService",
    "RateLimitService",
    "Request",
    "Response",
    "SSE_HEADERS",
    "Session",
    "Settings",
    "StorageCleanupJob",
    "StorageService",
    "StreamingResponse",
    "SupportedFormatEntry",
    "SupportedFormatsResponse",
    "UPLOAD_FILE_INPUT",
    "UTC",
    "UploadFile",
    "User",
    "WebhookEndpointError",
    "_HEAVY_EXTENSIONS",
    "_MAX_DOCUMENT_EXPORT_BYTES",
    "_attach_document_tags",
    "_attachment_content_disposition",
    "_build_stream_auth_context",
    "_choose_ingestion_queue",
    "_coerce_audit_details",
    "_consume_stream_ticket",
    "_delete_document_object_or_queue",
    "_delete_grounded_query_derivatives",
    "_document_metadata_response",
    "_enforce_tenant_scope",
    "_inline_content_disposition",
    "_safe_audit_commit",
    "_single_chunk_iter",
    "_webhook_response",
    "and_",
    "asyncio",
    "base64",
    "binascii",
    "build_auth_context_from_jwt",
    "cast",
    "confidence_band",
    "csv",
    "datetime",
    "decode_access_token",
    "difflib",
    "evaluate_smart_collection",
    "generate_uuid7_with_fallback",
    "get_auth_context",
    "get_db",
    "get_settings",
    "get_storage_service",
    "hashlib",
    "io",
    "json",
    "logger",
    "logging",
    "or_",
    "publish_event",
    "quote",
    "require_permissions",
    "require_request_tenant_id",
    "resolve_permissions",
    "run_in_threadpool",
    "secrets",
    "select",
    "set_db_tenant_context",
    "shutil",
    "time",
    "timedelta",
    "uuid",
    "validate_webhook_endpoint",
    "zipfile",
]
