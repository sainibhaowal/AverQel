"""Typed attribute base stub for OpenCodeZenProvider mixins."""

from __future__ import annotations

import re
import string
from typing import Any, Final


class OpenCodeZenMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    base_url: str
    api_key: str | None
    session_id: str

    _GPT_MODEL_PREFIXES: Final[tuple[str, ...]] = ("gpt-", "muse-", "grok-")
    _CLAUDE_MODEL_PREFIXES: Final[tuple[str, ...]] = ("claude-", "qwen")
    _GEMINI_MODEL_PREFIXES: Final[tuple[str, ...]] = ("gemini-",)
    _OPENAI_COMPATIBLE_MODEL_PREFIXES: Final[tuple[str, ...]] = (
        "minimax",
        "glm",
        "kimi",
        "big-pickle",
        "ling",
        "hy3",
        "nemotron",
    )
    _MODEL_NAME_KEYS: Final[tuple[str, ...]] = (
        "id",
        "modelKey",
        "model_key",
        "name",
        "displayName",
        "display_name",
    )
    _MODEL_PAYLOAD_KEYS: Final[tuple[str, ...]] = (
        "data",
        "models",
        "loaded_models",
        "items",
    )
    _CONTEXT_WINDOW_KEYS: Final[tuple[str, ...]] = (
        "context_window",
        "context_length",
        "contextWindow",
        "contextLength",
        "max_context_length",
        "maxContextLength",
        "max_input_tokens",
        "maxInputTokens",
        "input_token_limit",
        "inputTokenLimit",
        "n_ctx",
        "max_model_len",
        "maxModelLen",
    )
    BASE62_CHARS: Final[str] = string.digits + string.ascii_uppercase + string.ascii_lowercase
    OPENCODE_SESSION_RE: Final[re.Pattern[str]] = re.compile(r"^ses_[0-9a-f]{12}[0-9A-Za-z]{14}$")
    OPENCODE_REQUEST_RE: Final[re.Pattern[str]] = re.compile(r"^msg_[0-9a-f]{12}[0-9A-Za-z]{14}$")
    OPENCODE_UA: Final[str] = "opencode/1.18.31"

    @classmethod
    def _extract_text_from_content(cls, content: Any) -> str:
        raise NotImplementedError

    @classmethod
    def model_supports_reasoning(cls, model_name: str) -> bool:
        raise NotImplementedError

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
