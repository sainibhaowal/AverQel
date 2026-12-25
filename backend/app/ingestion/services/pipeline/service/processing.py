"""IngestionService job processing, extraction, and embedding (8 methods)."""

from __future__ import annotations

from app.ingestion.services.pipeline.service._base import IngestionServiceMixinBase
from app.ingestion.services.pipeline.service.constants import (
    EXTRACTION_FAILURE_TOTAL,
    WORKER_DEAD_LETTER_TOTAL,
    WORKER_RETRIES_TOTAL,
    ApiError,
    ChunkEmbedding,
    Document,
    IngestionJob,
    RetryableIngestionError,
    add_user_notification,
    generate_uuid7_with_fallback,
    logger,
    notify_platform_admins,
    secrets,
    uuid,
)


class ProcessingMixin(IngestionServiceMixinBase):
    def _resume_embedding_checkpoint(
        self, *, tenant_id: uuid.UUID, document: Document, job: IngestionJob
    ) -> None:
        """Continue from committed chunks/vectors without re-downloading or re-parsing."""
        try:
            chunks = self.chunks.get_all_by_document_id(
                tenant_id=tenant_id, document_id=document.id
            )
            embedded_ids = self.chunks.get_embedded_chunk_ids(
                tenant_id=tenant_id, document_id=document.id
            )
            missing = [chunk for chunk in chunks if chunk.id not in embedded_ids]
            if not missing:
                self.jobs.set_status(tenant_id=tenant_id, job=job, status="indexed")
                self.documents.set_processing_progress(
                    tenant_id=tenant_id, document_id=document.id, progress=100, status="indexed"
                )
                self.db.commit()
                return
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="embedding")
            batch_size = max(self.settings.embedding_batch_size, 1)
            for start in range(0, len(missing), batch_size):
                batch = missing[start : start + batch_size]
                try:
                    result = self.embedding.embed_many_with_metadata(
                        [row.content for row in batch],
                        tenant_id=document.tenant_id,
                        actor_user_id=getattr(document, "uploaded_by_user_id", None),
                    )
                except TypeError as exc:
                    if not any(token in str(exc) for token in ("tenant_id", "actor_user_id")):
                        raise
                    result = self.embedding.embed_many_with_metadata(
                        [row.content for row in batch], tenant_id=document.tenant_id
                    )
                metadata = getattr(result, "metadata", None)
                provider = metadata.provider if metadata else self.settings.embedding_provider
                model = metadata.model if metadata else self.settings.embedding_model
                self.chunks.insert_chunk_embeddings(
                    tenant_id=tenant_id,
                    document_id=document.id,
                    embeddings=[
                        ChunkEmbedding(
                            id=generate_uuid7_with_fallback(),
                            tenant_id=tenant_id,
                            document_id=document.id,
                            chunk_id=row.id,
                            embedding=vector,
                            provider=provider,
                            model=model,
                        )
                        for row, vector in zip(batch, result.vectors, strict=True)
                    ],
                )
                self.db.commit()
                committed = len(
                    self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document.id)
                )
                self.jobs.set_checkpoint(
                    tenant_id=tenant_id, job=job, stage="embedding", cursor=committed
                )
                progress = self._scaled_progress(
                    stage="embedding", current=committed, total=len(chunks)
                )
                self.documents.set_processing_progress(
                    tenant_id=tenant_id,
                    document_id=document.id,
                    progress=progress,
                    status="embedding",
                )
                self.db.commit()
                self._publish_update(tenant_id, document.id, "embedding", progress)
            total = len(chunks)
            committed = len(
                self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document.id)
            )
            extraction_coverage = document.extraction_coverage_score or 1.0
            document.information_yield = round(
                (committed / max(total, 1)) * extraction_coverage * 100, 2
            )
            if document.information_yield < 50.0:
                document.quarantined = True
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="indexed")
            self.jobs.set_checkpoint(
                tenant_id=tenant_id, job=job, stage="indexed", cursor=committed
            )
            self.documents.set_processing_progress(
                tenant_id=tenant_id, document_id=document.id, progress=100, status="indexed"
            )
            self.db.commit()
            self._publish_update(tenant_id, document.id, "indexed", 100)
        except ApiError as exc:
            retryable_codes = {
                "EMBEDDING_PROVIDER_UNAVAILABLE",
                "EMBEDDING_CIRCUIT_OPEN",
                "PROVIDER_CIRCUIT_OPEN",
                "STORAGE_UNAVAILABLE",
            }
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code=exc.code,
                message=exc.message,
                retryable=exc.code in retryable_codes or exc.status_code >= 500,
            )
        except Exception:  # noqa: BLE001
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code="INGESTION_RESUME_FAILED",
                message="Embedding checkpoint recovery failed.",
                retryable=True,
            )

    def compute_retry_delay(self, *, current_attempt: int) -> int:
        base = self.settings.ingestion_retry_backoff_seconds
        exponent = max(current_attempt - 1, 0)
        delay = base * (2**exponent)
        jitter = secrets.randbelow(max(base, 1) + 1)
        return int(delay + jitter)

    def _handle_failure(
        self,
        *,
        tenant_id: uuid.UUID,
        document: Document,
        job: IngestionJob,
        code: str,
        message: str,
        retryable: bool,
    ) -> None:
        # A failure can happen after SQLAlchemy has already marked the
        # transaction as failed (for example during a flush). Reset the
        # session before reading or mutating ORM objects so failure handling
        # can persist the retry/dead-letter state instead of raising a
        # secondary PendingRollbackError and leaving the job queued forever.
        try:
            self.db.rollback()
        except Exception:  # noqa: BLE001
            logger.debug("Ingestion failure rollback failed.", exc_info=True)

        EXTRACTION_FAILURE_TOTAL.labels(code=code).inc()
        if retryable and job.attempt_count < job.max_attempts:
            self.jobs.set_status(
                tenant_id=tenant_id,
                job=job,
                status="failed",
                error_code=code,
                error_message=message,
            )
            self.documents.set_status(tenant_id=tenant_id, document=document, status="failed")
            self.db.commit()
            self._publish_update(
                tenant_id,
                document.id,
                "failed",
                getattr(document, "processing_progress", 0),
            )
            WORKER_RETRIES_TOTAL.labels(stage="ingestion").inc()
            raise RetryableIngestionError(message)

        status = "dead_lettered" if retryable else "failed"
        self.jobs.set_status(
            tenant_id=tenant_id,
            job=job,
            status=status,
            error_code=code,
            error_message=message,
        )
        self.documents.set_status(
            tenant_id=tenant_id,
            document=document,
            status=status,
        )
        add_user_notification(
            self.db,
            tenant_id=tenant_id,
            recipient_user_id=document.uploaded_by_user_id,
            event_domain="documents",
            event_type="document_ingestion_failed",
            title="Document processing needs attention",
            message=f"{document.filename[:350]} could not be processed. Open the document to review its status.",
            href=f"/dashboard/documents/{document.id}",
            resource_id=job.id,
            idempotency_key=f"ingestion:terminal:{job.id}",
        )
        notify_platform_admins(
            self.db,
            event_domain="documents",
            event_type="document_ingestion_failed",
            title="Document processing failed",
            message=f"{document.filename[:350]} reached a terminal processing state ({status}).",
            href=f"/dashboard/admin/documents?document={document.id}",
            resource_id=job.id,
        )
        self.db.commit()
        self._publish_update(
            tenant_id,
            document.id,
            status,
            getattr(document, "processing_progress", 0),
        )
        if status == "dead_lettered":
            WORKER_DEAD_LETTER_TOTAL.labels(stage="ingestion").inc()

    async def set_processing_progress(
        self,
        *,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        progress: int,
        status: str | None = None,
    ) -> None:
        self.documents.set_processing_progress(
            tenant_id=tenant_id,
            document_id=document_id,
            progress=progress,
            status=status,
        )
        self.db.commit()
        # Emit signal for SSE
        if status:
            self._publish_update(tenant_id, document_id, status, progress)

    def list_documents(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> list[Document]:
        items = (
            self.documents.list_accessible_for_user(
                tenant_id=tenant_id,
                user_id=user_id,
                include_quarantined=True,
            )
            if user_id is not None
            else self.documents.list_by_tenant(tenant_id=tenant_id)
        )
        jobs = self.jobs.get_by_document_ids(
            tenant_id=tenant_id,
            document_ids=[item.id for item in items],
        )
        for item in items:
            job = jobs.get(item.id)
            if job is not None:
                self._recover_stale_queued_job_if_needed(
                    tenant_id=tenant_id,
                    document=item,
                    job=job,
                )
        return items

    def _set_progress(
        self,
        *,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        progress: int,
        status: str,
    ) -> None:
        clamped = max(0, min(progress, 100))
        self.documents.set_processing_progress(
            tenant_id=tenant_id,
            document_id=document_id,
            progress=clamped,
            status=status,
        )
        self.db.commit()
        self._publish_update(tenant_id, document_id, status, clamped)

    def _scaled_progress(self, *, stage: str, current: int, total: int) -> int:
        start, end = self._STAGE_PROGRESS_RANGES.get(stage, (0, 100))
        if total <= 0:
            return start
        bounded_current = max(0, min(current, total))
        if bounded_current == 0:
            return start
        span = max(end - start, 1)
        return min(end, start + round((bounded_current / total) * span))

    def _normalize_pipeline_stage(self, status: str | None) -> str:
        normalized = (status or "queued").lower()
        if normalized in {"completed", "indexed"}:
            return "indexed"
        if normalized == "downloading":
            return "queued"
        if normalized in {"queued", "parsing", "chunking", "embedding"}:
            return normalized
        return "queued"
