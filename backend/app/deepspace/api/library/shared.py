"""Tenant-scoped files visible in the DeepSpace Library drawer."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import ipaddress
import json
import logging
import posixpath
import re
import socket
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, cast
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.deepspace.integrations.export_service import DeepSpaceExportService
from app.deepspace.models.chat.conversation import Conversation
from app.deepspace.models.library.library_upload import DeepSpaceLibraryUpload
from app.deepspace.models.library.workspace_file import DeepSpaceWorkspaceFile
from app.deepspace.models.library.workspace_file_version import DeepSpaceWorkspaceFileVersion
from app.deepspace.models.library.workspace_folder import DeepSpaceWorkspaceFolder
from app.deepspace.services.library.dataset_derivatives import DatasetDerivativeService
from app.deepspace.services.library.library_storage import (
    LibraryStorageService,
    decode_library_payload,
    read_archive_entry,
    safe_archive_entries,
    safe_extraction_status,
)
from app.deepspace.services.library.library_uploads import unique_library_filename
from app.deepspace.services.library.temporary_assets import temporary_asset_expiration
from app.deepspace.services.runtime.task_loop import DeepSpaceTaskLoopStore
from app.deepspace.workers.library_uploads import (
    extract_library_file,
    finalize_library_upload,
    profile_library_dataset,
)
from app.infra.database.session import get_db
from app.ingestion.services.conversion.conversion_service import ConversionService
from app.ingestion.services.conversion.office_writer import text_to_docx, text_to_pptx, text_to_xlsx
from app.query.schemas.visual_document import VisualDocument
from app.query.services.generation.visual_blocks import validate_visual_block_payload
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import (
    StorageQuotaExceededError,
    StorageQuotaService,
    StorageReservationError,
)
from app.storage.services.storage_service import StorageService, StorageServiceError

logger = logging.getLogger(__name__)

_SAFE_FILE_NAME = re.compile(r"[^\x00-\x1f\x7f/\\]{1,255}")

_MAX_LIBRARY_CONTENT_LENGTH = 8_000_000

_LIBRARY_UPLOAD_CHUNK_SIZE = 2 * 1024 * 1024

_MAX_LIBRARY_INLINE_PREVIEW_CHARS = 512 * 1024

_MAX_LIBRARY_EXPORT_FILES = 100

_MAX_LIBRARY_EXPORT_BYTES = 250 * 1024 * 1024

_MAX_EDITABLE_OFFICE_CHARS = 8_000_000

_MAX_LIBRARY_VISUAL_PREVIEW_BYTES = 100 * 1024 * 1024

_MAX_LIBRARY_IMAGE_PREVIEW_PIXELS = 40_000_000

_LIBRARY_RASTER_PREVIEW_EXTENSIONS = {
    "bmp",
    "gif",
    "jpg",
    "jpeg",
    "png",
    "tif",
    "tiff",
    "webp",
}

_LIBRARY_RASTER_PREVIEW_TYPES = {
    "image/bmp",
    "image/gif",
    "image/jpg",
    "image/jpeg",
    "image/png",
    "image/tiff",
    "image/webp",
}

_LIBRARY_CONTENT_TYPES = {
    "text/css",
    "text/csv",
    "text/html",
    "text/javascript",
    "text/markdown",
    "text/plain",
    "text/sql",
    "text/x-csv",
    "text/x-diff",
    "text/x-java",
    "text/x-python",
    "text/x-yaml",
    "text/x-markdown",
    "text/tab-separated-values",
    "text/xml",
    "application/javascript",
    "application/json",
    "application/sql",
    "application/xml",
    "application/yaml",
    "application/x-yaml",
    "application/x-ipynb+json",
    "application/x-sh",
    "application/typescript",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/msword",
    "application/vnd.ms-word",
    "application/vnd.ms-powerpoint",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.presentation",
    "application/rtf",
    "text/rtf",
    "application/pdf",
    "application/zip",
    "application/gzip",
    "application/x-gzip",
    "application/x-tar",
    "application/x-7z-compressed",
    "application/x-rar-compressed",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.oasis.opendocument.spreadsheet",
    "image/svg+xml",
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/tiff",
    "image/bmp",
    "image/avif",
    "video/mp4",
    "video/webm",
    "video/quicktime",
    "video/x-m4v",
    "video/x-msvideo",
    "video/x-matroska",
    "audio/mpeg",
    "audio/wav",
    "audio/ogg",
    "audio/mp4",
    "audio/x-wav",
    "audio/flac",
    "audio/x-m4a",
    "application/octet-stream",
}


def _ensure_storage_capacity(
    *,
    db: Session,
    auth: AuthContext,
    additional_bytes: int,
    replacing_bytes: int = 0,
) -> None:
    try:
        StorageQuotaService(db).ensure_capacity(
            tenant_id=auth.tenant_id,
            roles=auth.roles,
            additional_bytes=additional_bytes,
            replacing_bytes=replacing_bytes,
        )
    except StorageQuotaExceededError as exc:
        raise ApiError(
            code="STORAGE_QUOTA_EXCEEDED",
            message="Your workspace storage limit has been reached. Choose a larger plan or remove old files.",
            status_code=413,
            details={
                "plan": exc.plan.id,
                "storage_limit_bytes": exc.plan.storage_limit_bytes,
                "usage_bytes": exc.usage_bytes,
                "requested_bytes": exc.requested_bytes,
            },
        ) from exc


_EXTRACTABLE_LIBRARY_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.presentation",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "application/msword",
    "application/vnd.ms-word",
    "text/csv",
    "text/tab-separated-values",
    "text/plain",
    "text/markdown",
    "text/x-markdown",
    "application/json",
    "application/x-ipynb+json",
    "application/xml",
    "application/yaml",
    "application/x-yaml",
    "application/rtf",
    "text/rtf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/tiff",
    "image/webp",
    "image/bmp",
    "image/gif",
}


def _content_type_for_name(name: str) -> str:
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {
        "md": "text/markdown",
        "mdx": "text/markdown",
        "json": "application/json",
        "csv": "text/csv",
        "tsv": "text/tab-separated-values",
        "yaml": "application/yaml",
        "yml": "application/yaml",
        "toml": "text/plain",
        "ini": "text/plain",
        "cfg": "text/plain",
        "log": "text/plain",
        "xml": "application/xml",
        "html": "text/html",
        "htm": "text/html",
        "xhtml": "text/html",
        "css": "text/css",
        "sql": "text/sql",
        "py": "text/x-python",
        "ipynb": "application/x-ipynb+json",
        "js": "text/javascript",
        "ts": "text/javascript",
        "tsx": "text/javascript",
        "jsx": "text/javascript",
        "mjs": "text/javascript",
        "cjs": "text/javascript",
        "sh": "application/x-sh",
        "bash": "application/x-sh",
        "java": "text/x-java",
        "go": "text/plain",
        "rs": "text/plain",
        "c": "text/plain",
        "h": "text/plain",
        "cpp": "text/plain",
        "cc": "text/plain",
        "cxx": "text/plain",
        "diff": "text/x-diff",
        "patch": "text/x-diff",
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "doc": "application/msword",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "ppt": "application/vnd.ms-powerpoint",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xls": "application/vnd.ms-excel",
        "ods": "application/vnd.oasis.opendocument.spreadsheet",
        "odt": "application/vnd.oasis.opendocument.text",
        "odp": "application/vnd.oasis.opendocument.presentation",
        "rtf": "application/rtf",
        "zip": "application/zip",
        "tar": "application/x-tar",
        "gz": "application/gzip",
        "tgz": "application/gzip",
        "7z": "application/x-7z-compressed",
        "rar": "application/x-rar-compressed",
        "svg": "image/svg+xml",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
        "tif": "image/tiff",
        "tiff": "image/tiff",
        "bmp": "image/bmp",
        "avif": "image/avif",
        "mp4": "video/mp4",
        "webm": "video/webm",
        "mov": "video/quicktime",
        "m4v": "video/x-m4v",
        "avi": "video/x-msvideo",
        "mkv": "video/x-matroska",
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "ogg": "audio/ogg",
        "m4a": "audio/x-m4a",
        "flac": "audio/flac",
    }.get(extension, "text/plain")


def _content_disposition(*, disposition: str, filename: str) -> str:
    """Build a Latin-1-safe Content-Disposition for arbitrary Unicode names."""

    clean_name = "".join(char for char in filename if char.isprintable()).strip() or "file"
    ascii_name = "".join(
        char if ord(char) < 128 and char not in {"\\", '"'} and not char.isspace() else "_"
        for char in clean_name
    )
    ascii_name = re.sub(r"_+", "_", ascii_name).strip(" ._") or "file"
    return (
        f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(clean_name, safe='')}"
    )


class ExtractionStatusSchema(BaseModel):
    state: Literal["processing", "extracted", "no_text", "unavailable", "not_attempted"]
    text_available: bool
    extraction_method: str | None = None
    ocr_used: bool = False
    vision_used: bool = False
    coverage_score: float | None = None
    error_code: str | None = None

    model_config = ConfigDict(extra="forbid")


class WorkspaceFileSchema(BaseModel):
    id: str
    name: str
    content_type: str
    source: str
    size_bytes: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    content: str | None = None
    parent_folder_id: str | None = None
    version: int = 1
    is_binary: bool = False
    checksum_sha256: str | None = None
    extracted_text: str | None = None
    content_truncated: bool = False
    download_url: str | None = None
    archive_entries: list[dict[str, object]] | None = None
    dataset_profile: dict[str, object] | None = None
    extraction_status: ExtractionStatusSchema | None = None

    model_config = ConfigDict(extra="forbid")


class WorkspaceCsvPageSchema(BaseModel):
    """A bounded, authorized page of a CSV stored in the Library."""

    columns: list[str]
    rows: list[list[str]]
    offset: int
    limit: int
    has_more: bool

    model_config = ConfigDict(extra="forbid")


class DatasetQuerySchema(BaseModel):
    columns: list[str] | None = Field(default=None, max_length=50)
    limit: int = Field(default=200, ge=1, le=500)
    offset: int = Field(default=0, ge=0, le=10_000_000)
    order_by: str | None = Field(default=None, max_length=255)
    descending: bool = False
    filters: list[DatasetFilterSchema] = Field(default_factory=list, max_length=10)

    model_config = ConfigDict(extra="forbid")


class DatasetQueryResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, object]]
    offset: int
    has_more: bool

    model_config = ConfigDict(extra="forbid")


class DatasetFilterSchema(BaseModel):
    """A parameterized filter; arbitrary SQL is deliberately not accepted."""

    column: str = Field(min_length=1, max_length=255)
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte", "contains"]
    value: str | int | float | bool

    model_config = ConfigDict(extra="forbid")


class DatasetAggregateSchema(BaseModel):
    metric: Literal["count", "sum", "avg", "min", "max"]
    column: str = Field(min_length=1, max_length=255)
    group_by: str | None = Field(default=None, max_length=255)
    filters: list[DatasetFilterSchema] = Field(default_factory=list, max_length=10)
    limit: int = Field(default=100, ge=1, le=500)

    model_config = ConfigDict(extra="forbid")


class DatasetAggregateResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, object]]

    model_config = ConfigDict(extra="forbid")


class DatasetChartSchema(DatasetAggregateSchema):
    title: str = Field(default="Dataset chart", min_length=1, max_length=255)
    chart_type: Literal["bar", "line", "area", "pie", "scatter"] = "bar"
    filename: str = Field(default="dataset-chart.json", min_length=1, max_length=255)


class DatasetJoinSchema(BaseModel):
    right_file_id: uuid.UUID
    left_on: str = Field(min_length=1, max_length=255)
    right_on: str = Field(min_length=1, max_length=255)
    left_columns: list[str] | None = Field(default=None, max_length=50)
    right_columns: list[str] | None = Field(default=None, max_length=50)
    join_type: Literal["inner", "left"] = "inner"
    limit: int = Field(default=500, ge=1, le=500)

    model_config = ConfigDict(extra="forbid")


class DatasetJoinResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, object]]

    model_config = ConfigDict(extra="forbid")


def _text_as_export_html(text: str, title: str) -> str:
    """Convert bounded user text to escaped HTML for the shared exporters."""
    blocks: list[str] = [f"<h1>{html.escape(title)}</h1>"]
    for line in text.splitlines():
        if line.startswith("### "):
            blocks.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            blocks.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            blocks.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.strip():
            blocks.append(f"<p>{html.escape(line)}</p>")
        else:
            blocks.append("<p></p>")
    return "".join(blocks)


class WorkspaceFileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    content: str = Field(default="", max_length=_MAX_LIBRARY_CONTENT_LENGTH)
    content_type: str = Field(default="text/markdown", max_length=127)
    parent_folder_id: str | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str) -> str:
        normalized = value.strip()
        if not _SAFE_FILE_NAME.fullmatch(normalized) or normalized in {".", ".."}:
            raise ValueError(
                "File names may contain only letters, numbers, spaces, dots, underscores, and hyphens."
            )
        return normalized

    @field_validator("content_type")
    @classmethod
    def allowed_content_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _LIBRARY_CONTENT_TYPES:
            raise ValueError("This file type is not supported in the DeepSpace Library.")
        return normalized


class LibraryUploadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)
    content_type: str = Field(default="application/octet-stream", max_length=127)
    parent_folder_id: str | None = None
    rename_on_conflict: bool = False

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str) -> str:
        normalized = value.strip()
        if not _SAFE_FILE_NAME.fullmatch(normalized) or normalized in {".", ".."}:
            raise ValueError(
                "File names may contain only letters, numbers, spaces, dots, underscores, and hyphens."
            )
        return normalized

    @field_validator("content_type")
    @classmethod
    def normalized_content_type(cls, value: str) -> str:
        return value.strip().lower().split(";", 1)[0] or "application/octet-stream"


class LibraryUploadSchema(BaseModel):
    id: str
    name: str
    content_type: str
    expected_size: int
    chunk_size: int
    total_chunks: int
    received_chunks: list[int]
    bytes_received: int
    progress_percent: int
    status: str
    file_id: str | None = None
    extraction_status: ExtractionStatusSchema | None = None
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = ConfigDict(extra="forbid")


class WorkspaceFileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, max_length=_MAX_LIBRARY_CONTENT_LENGTH)
    parent_folder_id: str | None = None
    expected_version: int | None = Field(default=None, ge=1)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return WorkspaceFileCreate.safe_name(value)


class WorkspaceFolderSchema(BaseModel):
    id: str
    name: str
    parent_folder_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = ConfigDict(extra="forbid")


class WorkspaceFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parent_folder_id: str | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str) -> str:
        normalized = value.strip()
        if not _SAFE_FILE_NAME.fullmatch(normalized) or normalized in {".", ".."}:
            raise ValueError(
                "Folder names may contain only letters, numbers, spaces, dots, underscores, and hyphens."
            )
        return normalized


class WorkspaceFolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    parent_folder_id: str | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return WorkspaceFolderCreate.safe_name(value)


class WorkspaceFileCopy(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    parent_folder_id: str | None = None
    mode: Literal["copy", "move"] = "copy"

    model_config = ConfigDict(extra="forbid")


class VisualArtifactCreate(BaseModel):
    """Editable visual document saved as a versioned Library text artifact."""

    block_id: str = Field(min_length=1, max_length=160)
    block: dict[str, object]
    filename: str | None = Field(default=None, max_length=255)
    expected_version: int | None = Field(default=None, ge=1)

    model_config = ConfigDict(extra="forbid")


class AssetImportRequest(BaseModel):
    url: str = Field(min_length=8, max_length=4096)
    filename: str | None = Field(default=None, max_length=255)
    retention: Literal["temporary", "library"] = "library"

    model_config = ConfigDict(extra="forbid")


class LibraryExportRequest(BaseModel):
    """The selected Library files to package for an authenticated download."""

    file_ids: list[uuid.UUID] = Field(
        min_length=1,
        max_length=_MAX_LIBRARY_EXPORT_FILES,
        description="One or more files owned by the current DeepSpace workspace.",
    )

    model_config = ConfigDict(extra="forbid")


def _conversation(*, db: Session, auth: AuthContext, conversation_id: uuid.UUID) -> Conversation:
    conversation = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == auth.tenant_id,
            Conversation.user_id == auth.user_id,
            Conversation.kind == "deepspace",
        )
    ).scalar_one_or_none()
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="DeepSpace workspace not found",
            status_code=404,
        )
    return conversation


def _validate_remote_asset_url(value: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(value.strip())
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ApiError(
            code="INVALID_REQUEST", message="Only HTTP(S) image URLs are allowed.", status_code=422
        )
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"}:
        raise ApiError(
            code="INVALID_REQUEST",
            message="Private network image URLs are not allowed.",
            status_code=422,
        )
    try:
        addresses = {ipaddress.ip_address(info[4][0]) for info in socket.getaddrinfo(host, None)}
    except OSError as exc:
        raise ApiError(
            code="ASSET_UNAVAILABLE",
            message="The image host could not be resolved.",
            status_code=422,
        ) from exc
    if any(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address.is_reserved
        for address in addresses
    ):
        raise ApiError(
            code="INVALID_REQUEST",
            message="Private network image URLs are not allowed.",
            status_code=422,
        )
    return parsed.geturl()


def _validated_raster_asset_mime(content_type: str, payload: bytes) -> str:
    """Accept only common raster image types and verify their file signatures."""
    mime = content_type.split(";", 1)[0].strip().lower()
    signatures: dict[str, Callable[[bytes], bool]] = {
        "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
        "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/gif": lambda data: data.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": lambda data: (
            len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
        ),
        "image/avif": lambda data: (
            len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in {b"avif", b"avis"}
        ),
    }
    signature_check = signatures.get(mime)
    if signature_check is None or not signature_check(payload):
        raise ApiError(
            code="UNSUPPORTED_MEDIA_TYPE",
            message="The URL must return a supported raster image with a matching file type.",
            status_code=415,
        )
    return mime


def _serialize_file(
    file: DeepSpaceWorkspaceFile, *, include_content: bool = False
) -> WorkspaceFileSchema:
    metadata = getattr(file, "metadata_json", None)
    raw_content = file.content if include_content and not file.is_binary else None
    raw_extracted_text = file.extracted_text if include_content else None
    content_truncated = bool(
        (raw_content and len(raw_content) > _MAX_LIBRARY_INLINE_PREVIEW_CHARS)
        or (raw_extracted_text and len(raw_extracted_text) > _MAX_LIBRARY_INLINE_PREVIEW_CHARS)
    )
    content = raw_content[:_MAX_LIBRARY_INLINE_PREVIEW_CHARS] if raw_content is not None else None
    extracted_text = (
        raw_extracted_text[:_MAX_LIBRARY_INLINE_PREVIEW_CHARS]
        if raw_extracted_text is not None
        else None
    )
    return WorkspaceFileSchema(
        id=str(file.id),
        name=file.name,
        content_type=file.content_type,
        source=file.source,
        size_bytes=file.size_bytes,
        created_at=file.created_at,
        updated_at=file.updated_at,
        content=content,
        parent_folder_id=str(file.parent_folder_id) if file.parent_folder_id else None,
        version=file.version,
        is_binary=file.is_binary,
        checksum_sha256=file.checksum_sha256,
        extracted_text=extracted_text,
        content_truncated=content_truncated,
        download_url=(
            f"/api/v1/deepspace/library/{file.conversation_id}/files/{file.id}/content"
            if file.is_binary
            else None
        ),
        dataset_profile=(
            cast(dict[str, object], metadata.get("dataset_profile"))
            if isinstance(metadata, dict) and isinstance(metadata.get("dataset_profile"), dict)
            else None
        ),
        extraction_status=(
            safe_extraction_status(cast(dict[str, Any], metadata["extraction_status"]))
            if isinstance(metadata, dict) and isinstance(metadata.get("extraction_status"), dict)
            else None
        ),
    )


def _file_metadata_with_extraction_status(
    existing: dict[str, Any] | None,
    extraction: dict[str, Any],
    *,
    attempted: bool,
) -> dict[str, Any]:
    metadata = dict(existing or {})
    metadata["extraction_status"] = safe_extraction_status(extraction, attempted=attempted)
    return metadata


def _queue_missing_library_extraction(
    *, db: Session, file: DeepSpaceWorkspaceFile, auth: AuthContext
) -> None:
    """Queue one legacy extraction without doing OCR or document parsing in a request."""
    if (
        not file.is_binary
        or file.content_type not in _EXTRACTABLE_LIBRARY_TYPES
        or not file.storage_bucket
        or not file.storage_key
        or file.extracted_text
    ):
        return

    current = db.execute(
        select(DeepSpaceWorkspaceFile)
        .where(
            DeepSpaceWorkspaceFile.id == file.id,
            DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
            DeepSpaceWorkspaceFile.user_id == auth.user_id,
            DeepSpaceWorkspaceFile.conversation_id == file.conversation_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if current is None or current.extracted_text:
        return

    metadata = dict(current.metadata_json or {})
    existing_status = metadata.get("extraction_status")
    state = (
        safe_extraction_status(existing_status, attempted=False)["state"]
        if isinstance(existing_status, dict)
        else "not_attempted"
    )
    if state != "not_attempted":
        return

    metadata["extraction_status"] = safe_extraction_status(
        {"state": "processing", "text_available": False}, attempted=False
    )
    current.metadata_json = metadata
    db.commit()
    try:
        extract_library_file.delay(file_id=str(current.id), tenant_id=str(auth.tenant_id))
    except Exception:  # noqa: BLE001
        logger.exception(
            "Legacy Library extraction could not be queued",
            extra={"file_id": str(current.id)},
        )
        metadata["extraction_status"] = safe_extraction_status(
            {
                "state": "unavailable",
                "text_available": False,
                "error_code": "EXTRACTION_QUEUE_UNAVAILABLE",
            }
        )
        current.metadata_json = metadata
        db.commit()


def _render_library_visual_preview(
    *, filename: str, content_type: str, payload: bytes, settings: Settings
) -> tuple[bytes, str, str]:
    """Return a browser-ready PDF/image preview for an authorized Library file."""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    normalized_type = content_type.lower().split(";", 1)[0]
    safe_filename = posixpath.basename(filename)

    if normalized_type == "application/pdf" or extension == "pdf":
        return payload, "application/pdf", safe_filename

    conversion = ConversionService(settings)
    if conversion.can_render_pdf(safe_filename):
        pdf_payload = conversion.convert_to_pdf(filename=safe_filename, payload=payload)
        pdf_name = f"{posixpath.splitext(safe_filename)[0] or 'preview'}.pdf"
        return pdf_payload, "application/pdf", pdf_name

    if normalized_type == "image/svg+xml" or extension == "svg":
        return payload, "image/svg+xml", safe_filename

    if normalized_type == "image/avif" or extension == "avif":
        # AVIF is not OCR-covered and Pillow support varies by deployment.
        # Chromium/Electron can display AVIF directly.
        return payload, "image/avif", safe_filename

    if (
        normalized_type not in _LIBRARY_RASTER_PREVIEW_TYPES
        and extension not in _LIBRARY_RASTER_PREVIEW_EXTENSIONS
    ):
        raise ApiError(
            code="PREVIEW_UNSUPPORTED",
            message="Visual preview is not available for this file type.",
            status_code=415,
        )

    try:
        import warnings

        from PIL import Image, ImageOps, UnidentifiedImageError

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(payload))
            image.seek(0)  # GIF and multi-page TIFF previews show their first frame.
            if image.width * image.height > _MAX_LIBRARY_IMAGE_PREVIEW_PIXELS:
                raise ApiError(
                    code="PAYLOAD_TOO_LARGE",
                    message="This image is too large to render safely in the Library preview.",
                    status_code=413,
                )
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
            has_alpha = "A" in oriented.getbands() or "transparency" in oriented.info
            output = io.BytesIO()
            if has_alpha or extension == "png" or normalized_type == "image/png":
                oriented.convert("RGBA" if has_alpha else "RGB").save(output, format="PNG")
                preview_type = "image/png"
            else:
                oriented.convert("RGB").save(output, format="JPEG", quality=90, progressive=True)
                preview_type = "image/jpeg"
            return output.getvalue(), preview_type, safe_filename
    except ApiError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ApiError(
            code="PREVIEW_RENDER_FAILED",
            message="The image could not be decoded for preview.",
            status_code=422,
        ) from exc


def _folder_schema(folder: DeepSpaceWorkspaceFolder) -> WorkspaceFolderSchema:
    return WorkspaceFolderSchema(
        id=str(folder.id),
        name=folder.name,
        parent_folder_id=(str(folder.parent_folder_id) if folder.parent_folder_id else None),
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


def _owned_file(
    *,
    db: Session,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    for_update: bool = False,
) -> DeepSpaceWorkspaceFile:
    statement = select(DeepSpaceWorkspaceFile).where(
        DeepSpaceWorkspaceFile.id == file_id,
        DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
        DeepSpaceWorkspaceFile.user_id == auth.user_id,
        DeepSpaceWorkspaceFile.conversation_id == conversation_id,
    )
    if for_update:
        statement = statement.with_for_update()
    file = db.execute(statement).scalar_one_or_none()
    if file is None:
        raise ApiError(code="NOT_FOUND", message="DeepSpace file not found", status_code=404)
    return file


def _owned_folder(
    *, db: Session, auth: AuthContext, conversation_id: uuid.UUID, folder_id: uuid.UUID
) -> DeepSpaceWorkspaceFolder:
    folder = db.execute(
        select(DeepSpaceWorkspaceFolder).where(
            DeepSpaceWorkspaceFolder.id == folder_id,
            DeepSpaceWorkspaceFolder.tenant_id == auth.tenant_id,
            DeepSpaceWorkspaceFolder.user_id == auth.user_id,
            DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
        )
    ).scalar_one_or_none()
    if folder is None:
        raise ApiError(code="NOT_FOUND", message="DeepSpace folder not found", status_code=404)
    return folder


def _library_file_payload(*, file: DeepSpaceWorkspaceFile, settings: Settings) -> bytes:
    """Read a file's original bytes without exposing object-storage URLs."""
    if not file.is_binary:
        return (file.content or "").encode("utf-8")
    if not file.storage_bucket or not file.storage_key:
        raise ApiError(
            code="STORAGE_OBJECT_NOT_FOUND",
            message="Library file payload is missing.",
            status_code=404,
        )
    try:
        return StorageService(settings).get_bytes(
            bucket=file.storage_bucket, object_key=file.storage_key
        )
    except StorageServiceError as exc:
        raise ApiError(code=exc.code, message=exc.message, status_code=503) from exc


def _library_folder_path(
    file: DeepSpaceWorkspaceFile,
    folders: dict[uuid.UUID, DeepSpaceWorkspaceFolder],
) -> str:
    """Build a safe relative ZIP path from the Library folder hierarchy."""
    parts: list[str] = [file.name]
    current = file.parent_folder_id
    visited: set[uuid.UUID] = set()
    while current is not None and current not in visited and len(parts) < 256:
        visited.add(current)
        folder = folders.get(current)
        if folder is None:
            break
        parts.append(folder.name)
        current = folder.parent_folder_id
    path = posixpath.normpath("/".join(reversed(parts)))
    if path.startswith("/") or path == "." or path == ".." or path.startswith("../"):
        return file.name
    return path


def _parse_optional_uuid(value: str | None, label: str) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ApiError(
            code="INVALID_REQUEST", message=f"Invalid {label}.", status_code=422
        ) from exc


def _add_version(db: Session, file: DeepSpaceWorkspaceFile) -> None:
    db.add(
        DeepSpaceWorkspaceFileVersion(
            file_id=file.id,
            tenant_id=file.tenant_id,
            user_id=file.user_id,
            conversation_id=file.conversation_id,
            version=file.version,
            name=file.name,
            content_type=file.content_type,
            content=file.content if not file.is_binary else None,
            storage_bucket=file.storage_bucket,
            storage_key=file.storage_key,
            checksum_sha256=file.checksum_sha256 or hashlib.sha256(b"").hexdigest(),
            size_bytes=file.size_bytes,
            metadata_json={
                "is_binary": file.is_binary,
                **(
                    {"extraction_status": file.metadata_json["extraction_status"]}
                    if isinstance(file.metadata_json, dict)
                    and isinstance(file.metadata_json.get("extraction_status"), dict)
                    else {}
                ),
            },
        )
    )
    StorageLifecycleService(db).touch_source(
        tenant_id=file.tenant_id,
        category="library",
        source_type="workspace_file",
        source_id=str(file.id),
        owner_user_id=file.user_id,
        dependency_group_id=str(file.conversation_id),
        activity_kind="library_file_written",
    )


def _serialize_upload(upload: DeepSpaceLibraryUpload) -> LibraryUploadSchema:
    return LibraryUploadSchema(
        id=str(upload.id),
        name=upload.filename,
        content_type=upload.content_type,
        expected_size=upload.expected_size,
        chunk_size=upload.chunk_size,
        total_chunks=upload.total_chunks,
        received_chunks=sorted(int(index) for index in (upload.received_chunks or [])),
        bytes_received=upload.bytes_received,
        progress_percent=(
            min(100, int(upload.bytes_received * 100 / upload.expected_size))
            if upload.expected_size
            else 0
        ),
        status=upload.status,
        file_id=str(upload.file_id) if upload.file_id else None,
        extraction_status=(
            safe_extraction_status(cast(dict[str, Any], upload.metadata_json["extraction_status"]))
            if isinstance(upload.metadata_json, dict)
            and isinstance(upload.metadata_json.get("extraction_status"), dict)
            else None
        ),
        error=upload.error_message,
        created_at=upload.created_at,
        updated_at=upload.updated_at,
    )


def _owned_upload(
    *, db: Session, auth: AuthContext, conversation_id: uuid.UUID, upload_id: uuid.UUID
) -> DeepSpaceLibraryUpload:
    upload = db.execute(
        select(DeepSpaceLibraryUpload).where(
            DeepSpaceLibraryUpload.id == upload_id,
            DeepSpaceLibraryUpload.tenant_id == auth.tenant_id,
            DeepSpaceLibraryUpload.user_id == auth.user_id,
            DeepSpaceLibraryUpload.conversation_id == conversation_id,
        )
    ).scalar_one_or_none()
    if upload is None:
        raise ApiError(code="NOT_FOUND", message="Library upload not found.", status_code=404)
    return upload


router = APIRouter(prefix="/deepspace/library", tags=["deepspace-library"])

__all__ = [
    "router",
    "APIRouter",
    "Any",
    "ApiError",
    "AssetImportRequest",
    "AuthContext",
    "BaseModel",
    "Callable",
    "ConfigDict",
    "Conversation",
    "ConversionService",
    "DatasetAggregateResponse",
    "DatasetAggregateSchema",
    "DatasetChartSchema",
    "DatasetDerivativeService",
    "DatasetFilterSchema",
    "DatasetJoinResponse",
    "DatasetJoinSchema",
    "DatasetQueryResponse",
    "DatasetQuerySchema",
    "DeepSpaceExportService",
    "DeepSpaceLibraryUpload",
    "DeepSpaceTaskLoopStore",
    "DeepSpaceWorkspaceFile",
    "DeepSpaceWorkspaceFileVersion",
    "DeepSpaceWorkspaceFolder",
    "Depends",
    "ExtractionStatusSchema",
    "Field",
    "File",
    "IntegrityError",
    "LibraryExportRequest",
    "LibraryStorageService",
    "LibraryUploadCreate",
    "LibraryUploadSchema",
    "Literal",
    "PlainTextResponse",
    "Query",
    "Request",
    "Response",
    "Session",
    "Settings",
    "StorageLifecycleService",
    "StorageQuotaExceededError",
    "StorageQuotaService",
    "StorageReservationError",
    "StorageService",
    "StorageServiceError",
    "StreamingResponse",
    "UTC",
    "UploadFile",
    "VisualArtifactCreate",
    "VisualDocument",
    "WorkspaceCsvPageSchema",
    "WorkspaceFileCopy",
    "WorkspaceFileCreate",
    "WorkspaceFileSchema",
    "WorkspaceFileUpdate",
    "WorkspaceFolderCreate",
    "WorkspaceFolderSchema",
    "WorkspaceFolderUpdate",
    "_EXTRACTABLE_LIBRARY_TYPES",
    "_LIBRARY_CONTENT_TYPES",
    "_LIBRARY_RASTER_PREVIEW_EXTENSIONS",
    "_LIBRARY_RASTER_PREVIEW_TYPES",
    "_LIBRARY_UPLOAD_CHUNK_SIZE",
    "_MAX_EDITABLE_OFFICE_CHARS",
    "_MAX_LIBRARY_CONTENT_LENGTH",
    "_MAX_LIBRARY_EXPORT_BYTES",
    "_MAX_LIBRARY_EXPORT_FILES",
    "_MAX_LIBRARY_IMAGE_PREVIEW_PIXELS",
    "_MAX_LIBRARY_INLINE_PREVIEW_CHARS",
    "_MAX_LIBRARY_VISUAL_PREVIEW_BYTES",
    "_SAFE_FILE_NAME",
    "_add_version",
    "_content_disposition",
    "_content_type_for_name",
    "_conversation",
    "_ensure_storage_capacity",
    "_file_metadata_with_extraction_status",
    "_folder_schema",
    "_library_file_payload",
    "_library_folder_path",
    "_owned_file",
    "_owned_folder",
    "_owned_upload",
    "_parse_optional_uuid",
    "_queue_missing_library_extraction",
    "_render_library_visual_preview",
    "_serialize_file",
    "_serialize_upload",
    "_text_as_export_html",
    "_validate_remote_asset_url",
    "_validated_raster_asset_mime",
    "cast",
    "csv",
    "datetime",
    "decode_library_payload",
    "extract_library_file",
    "field_validator",
    "finalize_library_upload",
    "get_auth_context",
    "get_db",
    "get_settings",
    "hashlib",
    "html",
    "httpx",
    "io",
    "ipaddress",
    "json",
    "logger",
    "logging",
    "posixpath",
    "profile_library_dataset",
    "quote",
    "re",
    "read_archive_entry",
    "require_permissions",
    "sa_func",
    "safe_archive_entries",
    "safe_extraction_status",
    "select",
    "socket",
    "temporary_asset_expiration",
    "text_to_docx",
    "text_to_pptx",
    "text_to_xlsx",
    "unique_library_filename",
    "uuid",
    "validate_visual_block_payload",
    "zipfile",
]
