from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.billing.services.billing_service import BillingService
from app.core.config import Settings
from app.core.context import get_trace_id
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.documents.repositories.chunks import ChunksRepository
from app.documents.repositories.collections import CollectionsRepository
from app.documents.repositories.documents import DocumentsRepository
from app.ingestion.repositories.jobs import IngestionJobsRepository
from app.observability.services.metrics_service import (
    QUERY_CACHE_EVENTS_TOTAL,
    QUERY_PIPELINE_DURATION_SECONDS,
)
from app.providers.services.core.types import ProviderSelectionCandidate
from app.providers.services.management.selection_service import ProviderSelectionService
from app.query.models.citation import QueryCitation
from app.query.repositories.chat import ChatRepository
from app.query.repositories.queries import QueriesRepository
from app.query.schemas.structured_response import (
    ReasoningTraceModel,
    StructuredAnswerResponse,
)
from app.query.services.generation.answer_service import AnswerService, StreamEvent
from app.query.services.generation.followup_service import FollowupService
from app.query.services.orchestration.classifier import QueryClassifier, QueryType
from app.query.services.orchestration.trace_service import TraceCollector
from app.query.services.retrieval.dataset_indexing import (
    QueryDatasetIndexService,
    execute_dataset_plan,
    is_tabular_document,
)
from app.query.services.retrieval.retrieval_service import RetrievalService, RetrievedChunk
from app.query.services.retrieval.snippet_service import SnippetService
from app.system.services.cache_service import QueryCacheService

logger = logging.getLogger(__name__)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017

_DOCUMENT_COUNT_QUERY_RE = re.compile(
    r"(?i)(?:\bhow many\b|\bnumber of\b|\bcount\b).*\b(?:documents?|files?|pdfs?)\b|"
    r"\b(?:documents?|files?|pdfs?)\b.*\b(?:count|total|number)\b"
)
_DOCUMENT_LIST_QUERY_RE = re.compile(
    r"(?i)\b(?:which|what|list|show)\b.*\b(?:documents?|files?|pdfs?)\b|"
    r"\bwhat documents do you have\b|"
    r"\bwhich documents do you have\b"
)
_DOCUMENT_METADATA_QUERY_RE = re.compile(
    r"(?i)\b(latest|last uploaded|recent|indexed|failed|queued|embedding model|embedder|storage|size|sizes|total storage|uploaded today|uploaded yesterday|this week|this month|named|name contains|filename)\b"
)
_DOC_STATUS_RE = re.compile(
    r"(?i)\b(indexed|failed|dead[_ -]?lettered|queued|embedding|chunking|parsing|downloading)\b"
)
_NAMED_FILTER_RE = re.compile(
    r'(?i)\b(?:named|filename|name contains)\s+"([^"]+)"|\b(?:named|filename|name contains)\s+([^\n]+)$'
)
_COLLECTION_QUERY_RE = re.compile(r"(?i)\bcollection[s]?\b")
_QUALITY_QUERY_RE = re.compile(r"(?i)\b(low quality|quality|confidence|yield|quarantined)\b")
_OCR_VISION_QUERY_RE = re.compile(r"(?i)\b(ocr|vision)\b")
_FAILURE_DIAG_QUERY_RE = re.compile(
    r"(?i)\b(why did .* fail|failed ingestion|failure reason|last error|dead letter)\b"
)
_CONTENT_FILTER_QUERY_RE = re.compile(
    r"(?i)\b(mention|mentions|contains|contain|talk about|discuss|about)\b"
)
_QUOTED_TERM_RE = re.compile(r'"([^"]+)"')
_COMPARISON_QUERY_RE = re.compile(
    r"(?i)\b(compare|comparison|differences?|versus|vs\.?|side[- ]by[- ]side)\b"
)
_DOCUMENT_CONTENT_OVERRIDE_RE = re.compile(
    r"(?i)\b(?:inside|within|from|in)\s+(?:the\s+)?(?:pdf|document|file|paper)\b|"
    r"\b(?:title|topic|summary|abstract|introduction|section)\b.*\b(?:inside|within|from|in)\b|"
    r"\bwhat is the title of\b.*\b(?:pdf|document|paper|content)\b|"
    r"\btext inside\b|\bcontent inside\b|"
    r"\b(?:heading|headings|subheading|subheadings|outline|section headings?)\b"
)
_DOCUMENT_CONTENT_INTENT_RE = re.compile(
    r"(?i)\b("
    r"explain|summari[sz]e|describe|tell me about|walk me through|interpret|analy[sz]e|"
    r"what does|why does|how does|compare|contrast|outline|headings?|subheadings?|"
    r"sections?|table\b|figure\b|diagram\b|chart\b|line\b|paragraph\b|quote\b|passage\b|"
    r"topic\b|abstract\b|introduction\b|conclusion\b|method(?:s)?\b|results?\b|discussion\b"
    r")\b"
)
_DOCUMENT_OPERATIONAL_METADATA_RE = re.compile(
    r"(?i)\b("
    r"how many|number of|count|which documents do you have|what documents do you have|"
    r"list all uploaded|uploaded|latest|last uploaded|recent|indexed|failed|queued|"
    r"storage|size|sizes|total storage|collection|collections|embedding model|embedder|"
    r"provider|runtime|filename|named|name contains|status"
    r")\b"
)
_DOCUMENT_OUTLINE_QUERY_RE = re.compile(
    r"(?i)\b(?:show|list|give|extract|what are)\b.*\b(?:heading|headings|subheading|subheadings|outline|sections?)\b|"
    r"\b(?:heading|headings|subheading|subheadings|outline|table of contents)\b"
)
_SECTION_HEADING_LINE_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:abstract|introduction|background|preliminar(?:y|ies)|related work|method(?:s)?|approach|architecture|experiments?|results?|discussion|conclusion|references|appendix\b.*)$",
    re.IGNORECASE,
)
_TITLE_CANDIDATE_RE = re.compile(r"^[A-Z][A-Za-z0-9,:;()'\"/+& -]{12,140}$")
_COLLECTION_ANALYSIS_QUERY_RE = re.compile(
    r"(?i)\b(best collection|strongest collection|collection summary|qel connect summary|"
    r"summari[sz]e .*(?:collection|qel connect)|strongest coverage|best collection for|"
    r"best collection to|which collection .*coverage|qel connect .*coverage)\b"
)
_COLLECTION_FILTER_RE = re.compile(
    r'(?i)\b(?:in|from|inside)\s+collection\s+"([^"]+)"|'
    r"\bcollection\s+named\s+\"([^\"]+)\"|"
    r"\bcollection\s+([a-z0-9][a-z0-9 _/\-]{1,80})|"
    r'\b(?:in|from|inside)\s+qel\s+connect\s+"([^"]+)"|'
    r"\bqel\s+connect\s+named\s+\"([^\"]+)\"|"
    r"\bqel\s+connect\s+([a-z0-9][a-z0-9 _/\-]{1,80})"
)
_EMBEDDING_MODEL_FILTER_RE = re.compile(
    r'(?i)\b(?:using|use|with)\s+(?:embedding model|embedder)\s+"([^"]+)"|'
    r"\b(?:using|use|with)\s+(?:embedding model|embedder)\s+([a-z0-9._:/\-]+)|"
    r"\b(?:embedding model|embedder)\s+\"([^\"]+)\""
)
_BATCH_QUESTION_SPLIT_RE = re.compile(r"\n+")
_FALLBACK_LIST_RE = re.compile(r"(?i)\b(if not|otherwise|else|if none|if no match)\b")
_EXACT_DATASET_QUERY_RE = re.compile(
    r"(?i)\b(count|how many|sum|total|average|avg|mean|minimum|maximum|min|max|"
    r"filter|sort|order|group|rank|top\s+\d+|bottom\s+\d+|calculate|percentage|"
    r"distinct|unique values?|rows? matching|matching rows?|show|list|display|find|"
    r"select|which|who|where|highest|lowest|largest|smallest|greater than|less than|"
    r"between|breakdown|distribution)\b"
)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017


__all__ = [
    "AnswerService",
    "Any",
    "ApiError",
    "AsyncIterator",
    "AuthContext",
    "BillingService",
    "ChatRepository",
    "ChunksRepository",
    "CollectionsRepository",
    "DocumentsRepository",
    "FollowupService",
    "IngestionJobsRepository",
    "ProviderSelectionCandidate",
    "ProviderSelectionService",
    "QUERY_CACHE_EVENTS_TOTAL",
    "QUERY_PIPELINE_DURATION_SECONDS",
    "QueriesRepository",
    "QueryCacheService",
    "QueryCitation",
    "QueryClassifier",
    "QueryDatasetIndexService",
    "QueryType",
    "ReasoningTraceModel",
    "RetrievalService",
    "RetrievedChunk",
    "Session",
    "Settings",
    "SnippetService",
    "StreamEvent",
    "StructuredAnswerResponse",
    "TraceCollector",
    "UTC",
    "_BATCH_QUESTION_SPLIT_RE",
    "_COLLECTION_ANALYSIS_QUERY_RE",
    "_COLLECTION_FILTER_RE",
    "_COLLECTION_QUERY_RE",
    "_COMPARISON_QUERY_RE",
    "_CONTENT_FILTER_QUERY_RE",
    "_DOCUMENT_CONTENT_INTENT_RE",
    "_DOCUMENT_CONTENT_OVERRIDE_RE",
    "_DOCUMENT_COUNT_QUERY_RE",
    "_DOCUMENT_LIST_QUERY_RE",
    "_DOCUMENT_METADATA_QUERY_RE",
    "_DOCUMENT_OPERATIONAL_METADATA_RE",
    "_DOCUMENT_OUTLINE_QUERY_RE",
    "_DOC_STATUS_RE",
    "_EMBEDDING_MODEL_FILTER_RE",
    "_EXACT_DATASET_QUERY_RE",
    "_FAILURE_DIAG_QUERY_RE",
    "_FALLBACK_LIST_RE",
    "_NAMED_FILTER_RE",
    "_OCR_VISION_QUERY_RE",
    "_QUALITY_QUERY_RE",
    "_QUOTED_TERM_RE",
    "_SECTION_HEADING_LINE_RE",
    "_TITLE_CANDIDATE_RE",
    "asyncio",
    "cast",
    "dataclass",
    "datetime",
    "execute_dataset_plan",
    "generate_uuid7_with_fallback",
    "get_trace_id",
    "hashlib",
    "is_tabular_document",
    "json",
    "logger",
    "logging",
    "re",
    "time",
    "timedelta",
    "timezone",
    "uuid",
]
