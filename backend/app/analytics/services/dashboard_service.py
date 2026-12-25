from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from app.analytics.schemas.dashboard import (
    DashboardActivityItemResponse,
    DashboardCollectionSummaryResponse,
    DashboardDocumentBreakdownResponse,
    DashboardOverviewResponse,
    DashboardProviderRuntimeResponse,
    DashboardProviderTrendPointResponse,
    DashboardQueryStatsResponse,
    DashboardRecentDocumentResponse,
    DashboardStatsResponse,
    DashboardTrendPointResponse,
)
from app.core.config import get_settings
from app.documents.models.document import Document
from app.documents.repositories.collections import CollectionsRepository
from app.documents.repositories.documents import DocumentsRepository
from app.ingestion.repositories.jobs import IngestionJobsRepository
from app.observability.services.metrics_service import observe_db_query
from app.providers.models.health_check import ProviderHealthCheck
from app.providers.repositories.configs import ProviderConfigsRepository
from app.providers.repositories.health_checks import (
    ProviderHealthChecksRepository,
)
from app.providers.services.management.selection_service import ProviderSelectionService
from app.query.models.query import Query
from app.system.models.audit_log import AuditLog

_QUEUED_STATUSES = {"queued", "uploaded", "pending"}
_FAILED_STATUSES = {"failed", "dead_lettered"}
_INDEXED_STATUSES = {"indexed"}
_NOISY_DASHBOARD_ACTIONS = {
    "admin.audit_logs.read",
    "provider.selection.resolve",
    "documents.read",
    "dashboard.read",
    "auth.login",
    "auth.logout",
}


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.documents = DocumentsRepository(db)
        self.collections = CollectionsRepository(db)
        self.jobs = IngestionJobsRepository(db)
        self.provider_configs = ProviderConfigsRepository(db)
        self.provider_health = ProviderHealthChecksRepository(db)
        self.provider_selection = ProviderSelectionService(db=db, settings=get_settings())

    def get_stats(self, *, tenant_id: uuid.UUID) -> DashboardStatsResponse:
        total_docs = self.documents.count_by_tenant(tenant_id=tenant_id)
        total_queries = self._get_total_queries(tenant_id=tenant_id)
        storage_bytes = self.documents.sum_storage_by_tenant(tenant_id=tenant_id)
        active_jobs = self.jobs.count_active_by_tenant(tenant_id=tenant_id)

        return DashboardStatsResponse(
            total_documents=int(total_docs),
            total_queries=int(total_queries),
            storage_used_bytes=int(storage_bytes),
            active_jobs=int(active_jobs),
        )

    def get_overview(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> DashboardOverviewResponse:
        stats = self.get_stats(tenant_id=tenant_id)
        recent_documents = self.documents.list_by_tenant(tenant_id=tenant_id, limit=5)
        collection_names = self.collections.get_document_collection_names(
            tenant_id=tenant_id,
            document_ids=[document.id for document in recent_documents],
        )
        accessible_collections = self.collections.list_accessible_for_user_global(user_id=user_id)

        return DashboardOverviewResponse(
            stats=stats,
            document_breakdown=self._get_document_breakdown(tenant_id=tenant_id),
            recent_documents=[
                DashboardRecentDocumentResponse(
                    document_id=document.id,
                    filename=document.filename,
                    status=document.status,
                    processing_progress=document.processing_progress,
                    size_bytes=document.size_bytes,
                    created_at=document.created_at,
                    extraction_method=document.extraction_method,
                    collection_names=collection_names.get(document.id, []),
                )
                for document in recent_documents
            ],
            provider_runtimes=self._get_provider_runtimes(tenant_id=tenant_id),
            collections=self._get_collection_summaries(
                tenant_id=tenant_id,
                user_id=user_id,
                accessible_collections=accessible_collections[:4],
            ),
            collections_total=len(accessible_collections),
            recent_activity=self._get_recent_activity(tenant_id=tenant_id),
            activity_trend=self._get_activity_trend(tenant_id=tenant_id),
            provider_trend=self._get_provider_trend(tenant_id=tenant_id),
        )

    def get_query_stats(self, *, tenant_id: uuid.UUID) -> DashboardQueryStatsResponse:
        """Build the smaller status snapshot polled by the query workspace."""
        return DashboardQueryStatsResponse(
            stats=self.get_stats(tenant_id=tenant_id),
            document_breakdown=self._get_document_breakdown(tenant_id=tenant_id),
            provider_runtimes=self._get_provider_runtimes(
                tenant_id=tenant_id,
                scopes=("chat", "embeddings"),
            ),
        )

    @staticmethod
    def _last_seven_dates() -> list[datetime]:
        today = datetime.now(UTC).date()
        return [
            datetime.combine(today - timedelta(days=offset), datetime.min.time(), tzinfo=UTC)
            for offset in range(6, -1, -1)
        ]

    def _get_activity_trend(self, *, tenant_id: uuid.UUID) -> list[DashboardTrendPointResponse]:
        dates = self._last_seven_dates()
        start = dates[0]
        document_day = func.date_trunc("day", Document.created_at)
        document_rows = self.db.execute(
            select(document_day, func.count(Document.id))
            .where(
                Document.tenant_id == tenant_id,
                Document.is_deleted.is_(False),
                Document.created_at >= start,
            )
            .group_by(document_day)
        ).all()
        query_day = func.date_trunc("day", Query.created_at)
        query_rows = self.db.execute(
            select(query_day, func.count(Query.id))
            .where(Query.tenant_id == tenant_id, Query.created_at >= start)
            .group_by(query_day)
        ).all()
        failure_day = func.date_trunc("day", AuditLog.created_at)
        failure_rows = self.db.execute(
            select(failure_day, func.count(AuditLog.id))
            .where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.created_at >= start,
                AuditLog.status.in_(["failed", "error"]),
            )
            .group_by(failure_day)
        ).all()

        def index(rows: Sequence[Any]) -> dict[str, int]:
            return {row[0].date().isoformat(): int(row[1] or 0) for row in rows}

        documents, queries, failures = map(index, (document_rows, query_rows, failure_rows))
        return [
            DashboardTrendPointResponse(
                date=day.date().isoformat(),
                documents=documents.get(day.date().isoformat(), 0),
                queries=queries.get(day.date().isoformat(), 0),
                failures=failures.get(day.date().isoformat(), 0),
            )
            for day in dates
        ]

    def _get_provider_trend(
        self, *, tenant_id: uuid.UUID
    ) -> list[DashboardProviderTrendPointResponse]:
        dates = self._last_seven_dates()
        start = dates[0]
        provider_day = func.date_trunc("day", ProviderHealthCheck.checked_at)
        rows = self.db.execute(
            select(
                provider_day,
                func.count(ProviderHealthCheck.id),
                func.sum(func.cast(ProviderHealthCheck.status != "healthy", Integer)),
                func.avg(ProviderHealthCheck.latency_ms),
            )
            .where(
                ProviderHealthCheck.tenant_id == tenant_id,
                ProviderHealthCheck.checked_at >= start,
            )
            .group_by(provider_day)
        ).all()
        grouped = {
            row[0].date().isoformat(): (int(row[1] or 0), int(row[2] or 0), row[3]) for row in rows
        }
        return [
            DashboardProviderTrendPointResponse(
                date=day.date().isoformat(),
                checks=grouped.get(day.date().isoformat(), (0, 0, None))[0],
                failures=grouped.get(day.date().isoformat(), (0, 0, None))[1],
                average_latency_ms=(
                    round(grouped[day.date().isoformat()][2])
                    if grouped.get(day.date().isoformat(), (0, 0, None))[2] is not None
                    else None
                ),
            )
            for day in dates
        ]

    def _get_total_queries(self, *, tenant_id: uuid.UUID) -> int:
        with observe_db_query("dashboard.total_queries"):
            query = select(func.count(AuditLog.id)).where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.action == "queries.create",
            )
            return int(self.db.execute(query).scalar() or 0)

    def _get_document_breakdown(
        self, *, tenant_id: uuid.UUID
    ) -> DashboardDocumentBreakdownResponse:
        with observe_db_query("dashboard.document_breakdown"):
            rows = self.db.execute(
                select(Document.status, Document.quarantined, func.count(Document.id))
                .where(
                    Document.tenant_id == tenant_id,
                    Document.is_deleted.is_(False),
                )
                .group_by(Document.status, Document.quarantined)
            ).all()

        indexed = processing = failed = queued = quarantined = 0
        for status, is_quarantined, count in rows:
            bucket_count = int(count or 0)
            if is_quarantined:
                quarantined += bucket_count
                continue
            normalized = (status or "").lower()
            if normalized in _INDEXED_STATUSES:
                indexed += bucket_count
            elif normalized in _FAILED_STATUSES:
                failed += bucket_count
            elif normalized in _QUEUED_STATUSES:
                queued += bucket_count
            else:
                processing += bucket_count

        return DashboardDocumentBreakdownResponse(
            indexed=indexed,
            processing=processing,
            failed=failed,
            queued=queued,
            quarantined=quarantined,
        )

    def _get_provider_runtimes(
        self,
        *,
        tenant_id: uuid.UUID,
        scopes: tuple[str, ...] = ("chat", "embeddings", "reranking", "web_search"),
    ) -> list[DashboardProviderRuntimeResponse]:
        runtimes: list[DashboardProviderRuntimeResponse] = []

        for scope in scopes:
            if scope == "chat":
                # Dashboard rendering must use cached provider metadata only.
                # Live discovery can make this read-only request wait on an
                # external provider while holding a database connection.
                selection = self.provider_selection.resolve_chat(
                    tenant_id=tenant_id,
                    allow_live_model_discovery=False,
                    record_audit=False,
                )
            elif scope == "embeddings":
                selection = self.provider_selection.resolve_embeddings(
                    tenant_id=tenant_id,
                    record_audit=False,
                )
            elif scope == "reranking":
                selection = self.provider_selection.resolve_reranking(
                    tenant_id=tenant_id,
                    record_audit=False,
                )
            else:
                selection = self.provider_selection.resolve_web_search(
                    tenant_id=tenant_id,
                    record_audit=False,
                )

            candidate = selection.candidates[0] if selection.candidates else None
            if candidate is None:
                runtimes.append(
                    DashboardProviderRuntimeResponse(
                        feature_scope=scope,
                        provider_display_name="No active provider",
                        provider_type="unconfigured",
                        model_name="Not configured",
                    )
                )
                continue

            config = None
            latest_health = None
            if candidate.provider_config_id:
                config = self.provider_configs.get_by_id(
                    tenant_id=tenant_id,
                    provider_config_id=candidate.provider_config_id,
                )
                latest_health = self.provider_health.get_latest_check(
                    tenant_id=tenant_id,
                    provider_config_id=candidate.provider_config_id,
                )
            runtimes.append(
                DashboardProviderRuntimeResponse(
                    feature_scope=scope,
                    provider_display_name=(
                        config.display_name if config else candidate.provider_type
                    ),
                    provider_type=candidate.provider_type,
                    model_name=candidate.model_name,
                    health_status=latest_health.status if latest_health else None,
                    latency_ms=latest_health.latency_ms if latest_health else None,
                )
            )

        return runtimes

    def _get_collection_summaries(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        accessible_collections: Sequence[Any] | None = None,
    ) -> list[DashboardCollectionSummaryResponse]:
        collections = list(
            accessible_collections
            if accessible_collections is not None
            else self.collections.list_accessible_for_user_global(user_id=user_id)[:4]
        )
        collection_ids = [collection.id for collection in collections]
        doc_counts = self.collections.get_collection_document_counts(
            collection_ids=collection_ids,
            user_id=user_id,
        )
        summaries: list[DashboardCollectionSummaryResponse] = []
        for collection in collections:
            doc_count = doc_counts.get(collection.id, 0)
            summaries.append(
                DashboardCollectionSummaryResponse(
                    collection_id=collection.id,
                    name=collection.name,
                    document_count=doc_count,
                    updated_at=collection.updated_at,
                )
            )
        return summaries

    def _get_recent_activity(self, *, tenant_id: uuid.UUID) -> list[DashboardActivityItemResponse]:
        with observe_db_query("dashboard.recent_activity"):
            rows = (
                self.db.execute(
                    select(AuditLog)
                    .where(
                        AuditLog.tenant_id == tenant_id,
                        AuditLog.action.not_in(_NOISY_DASHBOARD_ACTIONS),
                    )
                    .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                    .limit(6)
                )
                .scalars()
                .all()
            )

        return [
            DashboardActivityItemResponse(
                id=row.id,
                action=row.action,
                status=row.status,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                created_at=row.created_at,
            )
            for row in rows
        ]
