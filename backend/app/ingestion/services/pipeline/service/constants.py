from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import redis
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import Settings
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.documents.models.chunk_embedding import ChunkEmbedding
from app.documents.models.document import Document
from app.documents.models.document_chunk import DocumentChunk
from app.documents.repositories.chunks import ChunksRepository
from app.documents.repositories.documents import DocumentsRepository
from app.documents.services.classification_service import ClassificationService
from app.ingestion.models.job import IngestionJob
from app.ingestion.repositories.jobs import IngestionJobsRepository
from app.ingestion.services.extractors.base import ExtractionResult
from app.ingestion.services.extractors.router import ExtractorRouter
from app.ingestion.services.parsing.extraction_quality import (
    confidence_band,
    fallback_reasons,
    normalize_warnings,
)
from app.ingestion.services.parsing.parser_service import ParserService, sanitize_document_text
from app.ingestion.services.pipeline.chunking_service import ChunkingService
from app.ingestion.services.pipeline.embedding_service import EmbeddingService
from app.ingestion.services.security.malware_scan_service import MalwareScanService
from app.notifications.services.user_notifications import (
    add_user_notification,
    notify_platform_admins,
)
from app.observability.services.metrics_service import (
    EXTRACTION_FAILURE_TOTAL,
    EXTRACTION_FALLBACK_TOTAL,
    EXTRACTION_LOW_CONFIDENCE_TOTAL,
    EXTRACTION_METHOD_TOTAL,
    QUERY_PIPELINE_DURATION_SECONDS,
    WORKER_DEAD_LETTER_TOTAL,
    WORKER_JOB_TRANSITIONS_TOTAL,
    WORKER_RETRIES_TOTAL,
    WORKER_STAGE_DURATION_SECONDS,
    observe_extraction_stage,
)
from app.realtime.services.event_bus import publish_event_sync
from app.storage.services.storage_quota import StorageQuotaExceededError, StorageQuotaService
from app.storage.services.storage_service import StorageService, StorageServiceError
from app.system.repositories.idempotency_keys import IdempotencyKeysRepository
from app.system.services.idempotency_service import IdempotencyService

logger = logging.getLogger(__name__)

UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017


class RetryableIngestionError(Exception):
    pass


@dataclass(slots=True)
class UploadResult:
    document_id: uuid.UUID
    status: str
    ingestion_job_id: uuid.UUID


@dataclass(slots=True)
class DocumentStatusResult:
    document_id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256_hash: str
    language: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    security_scan_result: str | None
    security_scan_reason: str | None
    security_scanned_at: datetime | None
    security_scan_required: bool
    status: str
    processing_progress: int
    quarantined: bool
    information_yield: float | None
    ingestion_job_id: uuid.UUID | None
    ingestion_status: str | None
    attempt_count: int | None
    max_attempts: int | None
    last_error_code: str | None
    last_error_message: str | None
    dead_lettered_at: datetime | None
    extraction_method: str | None
    extraction_coverage_score: float | None
    extraction_ocr_used: bool
    extraction_vision_used: bool
    extraction_warnings: list[str]
    extraction_confidence_band: str
    embedding_provider: str | None
    embedding_model: str | None
    total_chunk_count: int
    embedded_chunk_count: int
    average_chunk_quality: float | None
    active_stage: str
    stage_progress: int
    recovery_available: bool
    recovery_stage: str | None
    recovery_reason: str | None
    last_checkpoint_at: datetime | None
    remaining_chunk_count: int
    resume_count: int


def make_storage_key(*, tenant_id: uuid.UUID, document_id: uuid.UUID, filename: str) -> str:
    safe_name = os.path.basename(filename)
    return f"{tenant_id}/{document_id}/{safe_name}"


__all__ = [
    "ApiError",
    "AuthContext",
    "ChunkEmbedding",
    "ChunkingService",
    "ChunksRepository",
    "ClassificationService",
    "Document",
    "DocumentChunk",
    "DocumentStatusResult",
    "DocumentsRepository",
    "EXTRACTION_FAILURE_TOTAL",
    "EXTRACTION_FALLBACK_TOTAL",
    "EXTRACTION_LOW_CONFIDENCE_TOTAL",
    "EXTRACTION_METHOD_TOTAL",
    "EmbeddingService",
    "ExtractionResult",
    "ExtractorRouter",
    "IdempotencyKeysRepository",
    "IdempotencyService",
    "IngestionJob",
    "IngestionJobsRepository",
    "MalwareScanService",
    "ParserService",
    "Path",
    "QUERY_PIPELINE_DURATION_SECONDS",
    "RetryableIngestionError",
    "Session",
    "Settings",
    "StorageQuotaExceededError",
    "StorageQuotaService",
    "StorageService",
    "StorageServiceError",
    "UTC",
    "UploadResult",
    "WORKER_DEAD_LETTER_TOTAL",
    "WORKER_JOB_TRANSITIONS_TOTAL",
    "WORKER_RETRIES_TOTAL",
    "WORKER_STAGE_DURATION_SECONDS",
    "add_user_notification",
    "cast",
    "confidence_band",
    "dataclass",
    "datetime",
    "fallback_reasons",
    "generate_uuid7_with_fallback",
    "hashlib",
    "json",
    "logger",
    "logging",
    "make_storage_key",
    "normalize_warnings",
    "notify_platform_admins",
    "observe_extraction_stage",
    "os",
    "publish_event_sync",
    "redis",
    "sanitize_document_text",
    "secrets",
    "time",
    "timedelta",
    "timezone",
    "uuid",
]
