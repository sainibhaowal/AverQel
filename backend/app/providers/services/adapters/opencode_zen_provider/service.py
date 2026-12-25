"""Core OpenCodeZenProvider class composing split mixins."""

from __future__ import annotations

from app.providers.services.adapters.opencode_zen_provider.constants import (
    Final,
    re,
    resolve_provider_base_url,
    string,
)
from app.providers.services.adapters.opencode_zen_provider.parsing_and_utils import (
    ParsingAndUtilsMixin,
)
from app.providers.services.adapters.opencode_zen_provider.requests_and_stream import (
    RequestsAndStreamMixin,
)


class OpenCodeZenProvider(
    RequestsAndStreamMixin,
    ParsingAndUtilsMixin,
):
    provider_name = "opencode-zen"
    DEFAULT_BASE_URL = "https://opencode.ai/zen/v1"
    _MODEL_DISCOVERY_ATTEMPTS = 3
    _MODEL_DISCOVERY_RETRY_DELAYS = (0.25, 0.5)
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

    def __init__(self, *, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = resolve_provider_base_url(base_url or self.DEFAULT_BASE_URL) or (
            base_url or self.DEFAULT_BASE_URL
        )
        self.base_url = self.base_url.rstrip("/")
        self.api_key = api_key
        # OpenCode's free pool requires a client session identifier in the
        # canonical format: ses_ + 12 hex timestamp digits + 14 Base62 characters.
        self.session_id = self.generate_session_id()
