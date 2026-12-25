"""Dataclass types for QueryService."""

from __future__ import annotations

from app.query.services.orchestration.service.constants import (
    Any,
    ReasoningTraceModel,
    StructuredAnswerResponse,
    dataclass,
    uuid,
)


@dataclass(slots=True)
class DocumentWorkspaceRecord:
    document: Any
    embedding_provider: str | None
    embedding_model: str | None
    embedded_chunk_count: int
    chunk_count: int
    avg_chunk_quality: float | None
    ingestion_job: Any | None
    collections: list[str]


@dataclass(slots=True)
class QueryExecutionResult:
    answer: str | StructuredAnswerResponse
    confidence: float
    citations: list[dict[str, Any]]
    trace_id: str
    cached: bool
    conversation_id: uuid.UUID
    reasoning_trace: ReasoningTraceModel | None = None
