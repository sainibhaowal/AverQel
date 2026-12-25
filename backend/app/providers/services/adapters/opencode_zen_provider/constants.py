from __future__ import annotations

import hashlib
import importlib
import json
import re
import secrets
import string
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import replace
from typing import Any, Final, Literal

from app.providers.services.adapters.anthropic_provider import AnthropicProvider
from app.providers.services.adapters.google_provider import GoogleProvider
from app.providers.services.adapters.openai_compatible import OpenAICompatibleProvider
from app.providers.services.catalog.reasoning_capabilities import (
    model_supports_reasoning,
    reasoning_capabilities,
)
from app.providers.services.core.base import ProviderCapabilityError, ProviderRequestError
from app.providers.services.core.tool_definitions import unique_tool_definitions
from app.providers.services.core.types import (
    ChatGenerateRequest,
    ChatGenerateResponse,
    HealthCheckResult,
    ProviderModelInfo,
)
from app.providers.services.utils.context_window import (
    extract_context_window,
    extract_max_output_tokens,
    resolve_verified_context_window,
)
from app.providers.services.utils.url_resolution import resolve_provider_base_url

__all__ = [
    "AnthropicProvider",
    "Any",
    "AsyncIterator",
    "ChatGenerateRequest",
    "ChatGenerateResponse",
    "Final",
    "GoogleProvider",
    "HealthCheckResult",
    "Iterator",
    "Literal",
    "OpenAICompatibleProvider",
    "ProviderCapabilityError",
    "ProviderModelInfo",
    "ProviderRequestError",
    "Sequence",
    "extract_context_window",
    "extract_max_output_tokens",
    "hashlib",
    "importlib",
    "json",
    "model_supports_reasoning",
    "re",
    "reasoning_capabilities",
    "replace",
    "resolve_provider_base_url",
    "resolve_verified_context_window",
    "secrets",
    "string",
    "time",
    "unique_tool_definitions",
]
