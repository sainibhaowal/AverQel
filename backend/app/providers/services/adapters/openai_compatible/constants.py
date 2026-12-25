from __future__ import annotations

import importlib
import json
import math
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import replace
from typing import Any, cast
from urllib.parse import quote, urlsplit, urlunsplit

from app.providers.services.adapters.openai_compatible_config import (
    OpenAICompatibleEndpointSettings,
    openai_compatible_settings,
    set_json_path,
)
from app.providers.services.catalog.reasoning_capabilities import (
    is_deepseek_v4_model,
    merge_reasoning_capabilities,
    model_supports_reasoning,
    supports_required_tool_choice,
    uses_deepseek_reasoning_protocol,
    uses_enable_thinking_controls,
    uses_gemma_think_trigger,
    uses_groq_reasoning_api,
    uses_slash_think_controls,
)
from app.providers.services.core.base import ProviderCapabilityError, ProviderRequestError
from app.providers.services.core.tool_definitions import unique_tool_definitions
from app.providers.services.core.types import (
    ChatGenerateRequest,
    ChatGenerateResponse,
    EmbeddingRequest,
    EmbeddingResponse,
    HealthCheckResult,
    ProviderModelInfo,
)
from app.providers.services.utils.context_window import (
    extract_context_window,
    extract_max_output_tokens,
    resolve_verified_context_window,
)
from app.providers.services.utils.image_inputs import image_data_url
from app.providers.services.utils.url_resolution import resolve_provider_base_url

_STREAM_USAGE_AUTO_PROVIDERS = frozenset(
    {
        "openai",
        "deepseek",
        "larprouter",
        "nvidia-nim",
        "mistral",
        "openrouter",
        "lmstudio",
        "vllm",
    }
)


class _UnsupportedStreamUsageOptionError(Exception):
    """Internal signal to retry a stream without optional usage metadata."""


__all__ = [
    "Any",
    "AsyncIterator",
    "ChatGenerateRequest",
    "ChatGenerateResponse",
    "EmbeddingRequest",
    "EmbeddingResponse",
    "HealthCheckResult",
    "Iterator",
    "OpenAICompatibleEndpointSettings",
    "ProviderCapabilityError",
    "ProviderModelInfo",
    "ProviderRequestError",
    "Sequence",
    "_STREAM_USAGE_AUTO_PROVIDERS",
    "_UnsupportedStreamUsageOptionError",
    "cast",
    "extract_context_window",
    "extract_max_output_tokens",
    "image_data_url",
    "importlib",
    "is_deepseek_v4_model",
    "json",
    "math",
    "merge_reasoning_capabilities",
    "model_supports_reasoning",
    "openai_compatible_settings",
    "quote",
    "replace",
    "resolve_provider_base_url",
    "resolve_verified_context_window",
    "set_json_path",
    "supports_required_tool_choice",
    "time",
    "unique_tool_definitions",
    "urlsplit",
    "urlunsplit",
    "uses_deepseek_reasoning_protocol",
    "uses_enable_thinking_controls",
    "uses_gemma_think_trigger",
    "uses_groq_reasoning_api",
    "uses_slash_think_controls",
]
