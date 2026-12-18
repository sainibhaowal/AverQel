from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DashboardStatsResponse(BaseModel):
    total_documents: int
    total_queries: int
    storage_used_bytes: int
    active_jobs: int

    model_config = ConfigDict(extra="forbid")


class DashboardDocumentBreakdownResponse(BaseModel):
    indexed: int
    processing: int
    failed: int
    queued: int
    quarantined: int

    model_config = ConfigDict(extra="forbid")


class DashboardRecentDocumentResponse(BaseModel):
    document_id: UUID
    filename: str
    status: str
    processing_progress: int
    size_bytes: int
    created_at: datetime
    extraction_method: str | None = None
    collection_names: list[str]

    model_config = ConfigDict(extra="forbid")


class DashboardProviderRuntimeResponse(BaseModel):
    feature_scope: str
    provider_display_name: str
    provider_type: str
    model_name: str
    health_status: str | None = None
    latency_ms: int | None = None

    model_config = ConfigDict(extra="forbid")


class DashboardCollectionSummaryResponse(BaseModel):
    collection_id: UUID
    name: str
    document_count: int
    updated_at: datetime

    model_config = ConfigDict(extra="forbid")


class DashboardActivityItemResponse(BaseModel):
    id: UUID
    action: str
    status: str
    resource_type: str
    resource_id: str | None = None
    created_at: datetime

    model_config = ConfigDict(extra="forbid")


class DashboardTrendPointResponse(BaseModel):
    date: str
    documents: int = 0
    queries: int = 0
    failures: int = 0

    model_config = ConfigDict(extra="forbid")


class DashboardProviderTrendPointResponse(BaseModel):
    date: str
    checks: int = 0
    failures: int = 0
    average_latency_ms: int | None = None

    model_config = ConfigDict(extra="forbid")


class DashboardOverviewResponse(BaseModel):
    stats: DashboardStatsResponse
    document_breakdown: DashboardDocumentBreakdownResponse
    recent_documents: list[DashboardRecentDocumentResponse]
    provider_runtimes: list[DashboardProviderRuntimeResponse]
    collections: list[DashboardCollectionSummaryResponse]
    collections_total: int
    recent_activity: list[DashboardActivityItemResponse]
    activity_trend: list[DashboardTrendPointResponse]
    provider_trend: list[DashboardProviderTrendPointResponse]

    model_config = ConfigDict(extra="forbid")


class DashboardQueryStatsResponse(BaseModel):
    """Small status snapshot used by the grounded-query workspace."""

    stats: DashboardStatsResponse
    document_breakdown: DashboardDocumentBreakdownResponse
    provider_runtimes: list[DashboardProviderRuntimeResponse]

    model_config = ConfigDict(extra="forbid")
