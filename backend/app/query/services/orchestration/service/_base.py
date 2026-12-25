"""Shared runtime base class providing typed attribute declarations for QueryService mixins."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.documents.repositories.collections import CollectionsRepository
from app.documents.repositories.documents import DocumentsRepository
from app.ingestion.repositories.jobs import IngestionJobsRepository
from app.providers.repositories.assignments import ProviderAssignmentsRepository
from app.providers.repositories.configs import ProviderConfigsRepository
from app.providers.repositories.health_checks import ProviderHealthChecksRepository
from app.providers.services.management.selection_service import ProviderSelectionService
from app.query.repositories.chat import ChatRepository
from app.query.repositories.queries import QueriesRepository
from app.query.services.generation.answer_service import AnswerService
from app.query.services.generation.followup_service import FollowupService
from app.query.services.retrieval.dataset_indexing import QueryDatasetIndexService
from app.query.services.retrieval.retrieval_service import RetrievalService
from app.storage.services.storage_service import StorageService


class QueryServiceMixinBase:
    """Base stub so mypy resolves cross-mixin attributes without circular imports."""

    db: Session
    settings: Settings
    queries: QueriesRepository
    chat: ChatRepository
    documents: DocumentsRepository
    collections: CollectionsRepository
    ingestion_jobs: IngestionJobsRepository
    provider_configs: ProviderConfigsRepository
    provider_assignments: ProviderAssignmentsRepository
    provider_health_checks: ProviderHealthChecksRepository
    provider_selection: ProviderSelectionService
    retrieval: RetrievalService
    answer: AnswerService
    followups: FollowupService
    storage: StorageService
    dataset_indexes: QueryDatasetIndexService

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
