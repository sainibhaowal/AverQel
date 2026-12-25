"""Core QueryService class composing domain mixins."""

from __future__ import annotations

from app.query.services.orchestration.service.constants import (
    AnswerService,
    BillingService,
    ChatRepository,
    ChunksRepository,
    CollectionsRepository,
    DocumentsRepository,
    FollowupService,
    IngestionJobsRepository,
    ProviderSelectionService,
    QueriesRepository,
    QueryCacheService,
    RetrievalService,
    Session,
    Settings,
)
from app.query.services.orchestration.service.execution import QueryExecutionMixin
from app.query.services.orchestration.service.formatting import QueryFormattingMixin
from app.query.services.orchestration.service.inventory import QueryInventoryMixin
from app.query.services.orchestration.service.scope import QueryScopeMixin
from app.query.services.orchestration.service.streaming import QueryStreamingMixin


class QueryService(
    QueryStreamingMixin,
    QueryExecutionMixin,
    QueryInventoryMixin,
    QueryFormattingMixin,
    QueryScopeMixin,
):
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.documents = DocumentsRepository(db)
        self.chunks = ChunksRepository(db)
        self.collections = CollectionsRepository(db)
        self.jobs = IngestionJobsRepository(db)
        self.retrieval = RetrievalService(db, settings)
        self.answer = AnswerService(settings.query_no_result_answer_text, settings)
        self.followups = FollowupService(self.answer)
        self.provider_selection = ProviderSelectionService(db, settings)
        self.cache = QueryCacheService()
        self.queries = QueriesRepository(db)
        self.chat = ChatRepository(db)
        self.billing = BillingService(db)
