"""IngestionService status, listing, retries, and recovery (7 methods)."""

from __future__ import annotations

from app.ingestion.services.pipeline.service._base import IngestionServiceMixinBase
from app.ingestion.services.pipeline.service.constants import (
    ApiError,
    ExtractionResult,
    Path,
    logger,
    uuid,
)


class StatusAndRecoveryMixin(IngestionServiceMixinBase):
    def _compute_stage_progress(self, *, active_stage: str, overall_progress: int) -> int:
        start, end = self._STAGE_PROGRESS_RANGES.get(active_stage, (0, 100))
        if end <= start:
            return 100 if active_stage == "indexed" else 0
        normalized = max(start, min(overall_progress, end))
        return round(((normalized - start) / (end - start)) * 100)

    def _validate_upload(self, *, filename: str, content_type: str, payload: bytes) -> None:
        if not filename.strip():
            raise ApiError(
                code="INVALID_UPLOAD_FILENAME",
                message="Uploaded filename is required.",
                status_code=400,
            )

        extension = Path(filename).suffix.lower()
        if extension not in {ext.lower() for ext in self.settings.upload_allowed_extensions}:
            raise ApiError(
                code="INVALID_UPLOAD_TYPE",
                message="Uploaded file extension is not allowed.",
                status_code=400,
                details={"allowed_extensions": self.settings.upload_allowed_extensions},
            )

        import magic

        sniffed_mime = magic.from_buffer(payload, mime=True)
        declared_mime_allowed = self._is_mime_compatible_with_extension(
            extension=extension, mime_type=content_type
        )
        sniffed_mime_allowed = self._is_mime_compatible_with_extension(
            extension=extension, mime_type=sniffed_mime
        )

        if not declared_mime_allowed and not sniffed_mime_allowed:
            raise ApiError(
                code="INVALID_UPLOAD_TYPE",
                message="Uploaded file MIME type is not allowed.",
                status_code=400,
                details={
                    "allowed_mime_types": self.settings.upload_allowed_mime_types,
                    "content_type": content_type,
                    "sniffed_mime": sniffed_mime,
                },
            )
        if declared_mime_allowed and not sniffed_mime_allowed:
            logger.info(
                "Tolerating upload signature mismatch for supported format",
                extra={
                    "upload_filename": filename,
                    "upload_content_type": content_type,
                    "upload_sniffed_mime": sniffed_mime,
                },
            )
        if len(payload) > self.settings.upload_max_bytes:
            raise ApiError(
                code="DOC_TOO_LARGE",
                message="Uploaded file exceeds maximum allowed size.",
                status_code=413,
                details={"max_bytes": self.settings.upload_max_bytes},
            )

        from app.ingestion.services.security.archive_security import (
            ArchiveSecurityService,
        )

        ArchiveSecurityService().validate_payload(filename=filename, payload=payload)

    def _is_mime_compatible_with_extension(self, *, extension: str, mime_type: str | None) -> bool:
        normalized = (mime_type or "").strip().lower()
        if not normalized:
            return False

        if extension == ".pdf":
            return normalized == "application/pdf"

        if extension in self._IMAGE_EXTENSIONS:
            return normalized.startswith("image/")

        if extension in self._TEXT_LIKE_EXTENSIONS | self._CODE_LIKE_EXTENSIONS:
            return (
                normalized.startswith("text/")
                or normalized
                in {
                    "application/json",
                    "application/xml",
                    "text/xml",
                    "text/csv",
                    "text/tab-separated-values",
                    "application/x-ipynb+json",
                    "application/x-sh",
                    "application/javascript",
                    "application/typescript",
                }
                or normalized in self._GENERIC_BINARY_MIME_TYPES
            )

        if extension in self._OOXML_EXTENSIONS:
            return normalized in self._ZIP_MIME_TYPES | self._OOXML_EXTENSION_MIME_TYPES.get(
                extension, frozenset()
            )

        if extension in self._LEGACY_OFFICE_EXTENSIONS:
            return normalized in self._GENERIC_BINARY_MIME_TYPES

        if extension in self._DOWNLOAD_TEXT_FALLBACK_EXTENSIONS:
            return normalized in self._ZIP_MIME_TYPES | self._GENERIC_BINARY_MIME_TYPES

        return False

    def _enqueue_ingestion(
        self, *, job_id: uuid.UUID, tenant_id: uuid.UUID, queue: str = "ingestion_light"
    ) -> None:
        from app.ingestion.workers.tasks import process_ingestion_job

        try:
            process_ingestion_job.apply_async(args=(str(job_id), str(tenant_id)), queue=queue)
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="INGESTION_QUEUE_UNAVAILABLE",
                message="Unable to enqueue ingestion job.",
                status_code=503,
            ) from exc

    @staticmethod
    def _choose_ingestion_queue(filename: str | None) -> str:
        extension = Path(filename or "").suffix.lower()
        heavy_extensions = {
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
        return "ingestion_heavy" if extension in heavy_extensions else "ingestion_light"

    def _extract_document_text(
        self,
        *,
        tenant_id: uuid.UUID | None,
        filename: str,
        content_type: str,
        payload: bytes,
    ) -> ExtractionResult:
        if hasattr(self, "extractor_router"):
            return self.extractor_router.extract(
                filename=filename,
                content_type=content_type,
                payload=payload,
                tenant_id=tenant_id,
            )
        # Backward compatibility for tests that instantiate service via object.__new__.
        parsed = self.parser.parse_bytes(
            filename=filename,
            content_type=content_type,
            payload=payload,
        )
        parsed_text = getattr(parsed, "text", "")
        parsed_page_count = getattr(parsed, "page_count", None)
        return ExtractionResult(
            text=parsed_text,
            page_count=parsed_page_count,
            extraction_method="parser_service",
            coverage_score=1.0 if str(parsed_text).strip() else 0.0,
            warnings=[],
        )

    @staticmethod
    def _chunk_mode_for_extraction(*, extraction_method: str, filename: str) -> str:
        lowered = filename.lower()
        if extraction_method.startswith("xlsx"):
            return "table"
        if extraction_method.startswith("pptx"):
            return "slide"
        if extraction_method.startswith("code") or lowered.endswith(
            (
                ".py",
                ".js",
                ".ts",
                ".java",
                ".go",
                ".rs",
                ".c",
                ".cpp",
                ".cs",
                ".php",
                ".rb",
                ".swift",
                ".kt",
                ".scala",
                ".sql",
                ".yaml",
                ".yml",
                ".json",
                ".xml",
                ".html",
                ".css",
                ".sh",
                ".toml",
                ".ini",
                ".cfg",
                ".log",
            )
        ):
            return "code"
        return "prose"
