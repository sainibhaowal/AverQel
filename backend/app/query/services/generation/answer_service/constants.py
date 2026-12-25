from __future__ import annotations

import hashlib
import importlib
import ipaddress
import json
import logging
import re
import threading
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Final
from urllib.parse import urlparse
from uuid import UUID

from app.core.brand import APP_ASSISTANT_NAME, APP_BRAND_NAME, APP_ENGINE_NAME
from app.core.config import LOCAL_LLM_PROVIDERS, Settings
from app.observability.services.metrics_service import (
    LLM_PROVIDER_LATENCY_SECONDS,
)
from app.providers.services import (
    ChatGenerateRequest,
    ProviderRegistry,
    ProviderSelectionCandidate,
)
from app.providers.services.core.base import ProviderRequestError
from app.query.schemas.followups import FollowupSuggestions
from app.query.schemas.stream_events import StreamChartPayload, StreamDiagramPayload
from app.query.schemas.structured_response import (
    StructuredAnswerResponse,
    StructuredChartResponse,
    StructuredDiagramResponse,
    StructuredTableResponse,
    is_valid_mermaid_syntax,
    sanitize_mermaid_syntax,
)
from app.query.services.generation.prompt_templates import PromptTemplates
from app.query.services.generation.visual_blocks import normalize_visual_markdown
from app.query.services.orchestration.classifier import QueryType
from app.query.services.retrieval.retrieval_service import RetrievedChunk
from app.query.services.retrieval.snippet_service import SnippetService
from app.system.services.cache_service import get_redis_client

logger = logging.getLogger(__name__)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017

STREAM_EVENT_DELTA: Final[str] = "delta"
STREAM_EVENT_THINKING: Final[str] = "thinking"
STREAM_EVENT_REPLACE: Final[str] = "replace"
STREAM_EVENT_TABLE: Final[str] = "table"
STREAM_EVENT_CHART: Final[str] = "chart"
STREAM_EVENT_CARD: Final[str] = "card"
STREAM_EVENT_DIAGRAM: Final[str] = "diagram"
STREAM_EVENT_FOLLOWUPS: Final[str] = "followups"
STREAM_EVENT_DONE: Final[str] = "done"
STREAM_EVENT_ERROR: Final[str] = "error"

STREAM_BUFFER_MAX_CHARS: Final[int] = 1
STREAM_BUFFER_FLUSH_PUNCTUATION: Final[tuple[str, ...]] = (
    " ",
    "\n",
    ".",
    "!",
    "?",
    ":",
    "|",
    ",",
)
STREAM_PREFILL_READ_TIMEOUT_SECONDS: Final[float] = 300.0
MAX_PROMPT_CONTEXT_CHUNKS: Final[int] = 12
MAX_PROMPT_CONTEXT_SNIPPET_CHARS: Final[int] = 1500
MAX_LOCAL_SNIPPET_COUNT: Final[int] = 3
MAX_STREAM_HISTORY_MESSAGES: Final[int] = 12

_ARCHITECTURE_QUERY_RE = re.compile(
    r"\b(architecture|architectural|workflow|process|pipeline|sequence|diagram|flow|logic|topology|hierarchy|structure)\b",
    re.IGNORECASE,
)
_CHART_QUERY_RE = re.compile(
    r"\b(chart|graph|plot|trend|trajectory|timeline|growth|decline|distribution|breakdown|comparison|metrics|projection|percentage|revenue|share)\b",
    re.IGNORECASE,
)
_CARD_LAYOUT_QUERY_RE = re.compile(
    r"\b(scorecard|evaluation card|referral card|card layout|cards? for (?:evaluation|referral))\b",
    re.IGNORECASE,
)
_GRAPH_CANVAS_QUERY_RE = re.compile(
    r"\b(graph|topology|node|edge|network|dependency|relationship map|system map|canvas|knowledge graph)\b",
    re.IGNORECASE,
)
_FOLLOWUP_NOISY_QUERY_RE = re.compile(
    r"(parse error|expecting\b|```|-->|::=|\[[^\]]*\]|\{[^}]*\}|[;<>]{2,}|got\s+['\"])",
    re.IGNORECASE,
)
_FOLLOWUP_DIRECTIVE_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:can you\s+)?"
    r"(?:explain|summarize|compare|show|give|list|analyze|describe|fix|correct|rewrite|generate|create|provide)\s+",
    re.IGNORECASE,
)
_OPEN_CHAT_CODE_QUERY_RE = re.compile(
    r"\b(code|html|css|javascript|typescript|python|java|sql|bash|shell|script|function|class|component|api)\b",
    re.IGNORECASE,
)


def _unwrap_structured_json_candidate(text: str) -> str:
    candidate = text.strip()
    fenced = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", candidate, flags=re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    prefixed = re.match(
        r"^(?:json|copy)\s*```(?:json)?\s*([\s\S]*?)\s*```$",
        candidate,
        flags=re.IGNORECASE,
    )
    if prefixed:
        return prefixed.group(1).strip()
    return candidate


def _salvage_loose_chart_payload(
    chart: Any, confidence_score: float
) -> StructuredChartResponse | None:
    if not isinstance(chart, dict):
        return None

    raw_type = str(chart.get("chart_type", "") or "").strip().lower()
    chart_type = raw_type if raw_type in {"line", "bar", "pie", "area", "scatter"} else "bar"
    extracted: list[dict[str, float | str]] = []

    def push_point(point: Any) -> None:
        if not isinstance(point, dict):
            return
        label = point.get("label", point.get("name", point.get("x")))
        raw_value = point.get("value", point.get("y", point.get("val")))
        if not isinstance(label, str | int | float):
            return
        if isinstance(raw_value, int | float):
            value = float(raw_value)
        elif isinstance(raw_value, str) and raw_value.strip():
            try:
                value = float(raw_value.replace(",", "").rstrip("%"))
            except ValueError:
                return
        else:
            return
        extracted.append({"label": str(label), "value": value})

    for item in chart.get("series", []):
        if not isinstance(item, dict):
            continue
        nested = item.get("data")
        if isinstance(nested, list):
            for point in nested:
                push_point(point)
            continue
        push_point(item)

    if len(extracted) < 2 and isinstance(chart.get("data"), list):
        for point in chart["data"]:
            push_point(point)

    if len(extracted) < 2:
        return None

    try:
        return StructuredChartResponse.model_validate(
            {
                "title": str(chart.get("title", "") or "Chart Data"),
                "chart_type": chart_type,
                "series": extracted,
            }
        )
    except Exception:
        return None


class RetryableLlmError(Exception):
    """Raised for transient LLM/provider failures."""


class NonRetryableLlmError(Exception):
    """Raised for hard LLM/provider failures."""


# Backward-compatible alias retained for older tests and call sites.
RetryError = RetryableLlmError


@dataclass(slots=True)
class LlmCircuitState:
    failures: int = 0
    opened_until: datetime | None = None


@dataclass(slots=True)
class _InMemoryCounterState:
    requests: dict[str, tuple[int, float]]
    cost_micros: dict[str, int]

    def __init__(self) -> None:
        self.requests = {}
        self.cost_micros = {}


@dataclass(slots=True, frozen=True)
class AnswerCitation:
    document_id: str
    chunk_id: str
    filename: str
    snippet: str
    similarity_score: float
    source_type: str = "text"
    section_header: str | None = None
    page_number: int | None = None
    source_row_numbers: list[int] = field(default_factory=list)
    matched_row_count: int | None = None


@dataclass(slots=True)
class AnswerResult:
    answer: str | StructuredAnswerResponse
    confidence: float
    citations: list[AnswerCitation]
    usage: dict[str, int] | None = None
    provider_type: str | None = None
    model_name: str | None = None
    provider_source: str | None = None
    fallback_used: bool = False


@dataclass(slots=True, frozen=True)
class StreamRenderHints:
    has_table_markdown: bool = False
    has_code_block: bool = False
    has_chart_hint: bool = False
    has_bullets: bool = False
    query_type: str = "factual"


@dataclass(slots=True, frozen=True)
class StreamEvent:
    event: str
    data: dict[str, Any] = field(default_factory=dict)
    # Optional sequence metadata is retained for generic stream consumers.
    sequence: int | None = None


__all__ = [
    "APP_ASSISTANT_NAME",
    "APP_BRAND_NAME",
    "APP_ENGINE_NAME",
    "AnswerCitation",
    "AnswerResult",
    "Any",
    "AsyncIterator",
    "ChatGenerateRequest",
    "Final",
    "FollowupSuggestions",
    "Iterator",
    "LLM_PROVIDER_LATENCY_SECONDS",
    "LOCAL_LLM_PROVIDERS",
    "LlmCircuitState",
    "MAX_LOCAL_SNIPPET_COUNT",
    "MAX_PROMPT_CONTEXT_CHUNKS",
    "MAX_PROMPT_CONTEXT_SNIPPET_CHARS",
    "MAX_STREAM_HISTORY_MESSAGES",
    "NonRetryableLlmError",
    "PromptTemplates",
    "ProviderRegistry",
    "ProviderRequestError",
    "ProviderSelectionCandidate",
    "QueryType",
    "RetrievedChunk",
    "RetryError",
    "RetryableLlmError",
    "STREAM_BUFFER_FLUSH_PUNCTUATION",
    "STREAM_BUFFER_MAX_CHARS",
    "STREAM_EVENT_CARD",
    "STREAM_EVENT_CHART",
    "STREAM_EVENT_DELTA",
    "STREAM_EVENT_DIAGRAM",
    "STREAM_EVENT_DONE",
    "STREAM_EVENT_ERROR",
    "STREAM_EVENT_FOLLOWUPS",
    "STREAM_EVENT_REPLACE",
    "STREAM_EVENT_TABLE",
    "STREAM_EVENT_THINKING",
    "STREAM_PREFILL_READ_TIMEOUT_SECONDS",
    "Settings",
    "SnippetService",
    "StreamChartPayload",
    "StreamDiagramPayload",
    "StreamEvent",
    "StreamRenderHints",
    "StructuredAnswerResponse",
    "StructuredChartResponse",
    "StructuredDiagramResponse",
    "StructuredTableResponse",
    "UTC",
    "UUID",
    "_ARCHITECTURE_QUERY_RE",
    "_CARD_LAYOUT_QUERY_RE",
    "_CHART_QUERY_RE",
    "_FOLLOWUP_DIRECTIVE_PREFIX_RE",
    "_FOLLOWUP_NOISY_QUERY_RE",
    "_GRAPH_CANVAS_QUERY_RE",
    "_InMemoryCounterState",
    "_OPEN_CHAT_CODE_QUERY_RE",
    "_salvage_loose_chart_payload",
    "_unwrap_structured_json_candidate",
    "dataclass",
    "datetime",
    "field",
    "get_redis_client",
    "hashlib",
    "importlib",
    "ipaddress",
    "is_valid_mermaid_syntax",
    "json",
    "logger",
    "logging",
    "normalize_visual_markdown",
    "re",
    "sanitize_mermaid_syntax",
    "threading",
    "time",
    "timedelta",
    "timezone",
    "urlparse",
]
