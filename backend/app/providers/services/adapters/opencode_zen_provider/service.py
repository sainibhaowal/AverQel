"""Core OpenCodeZenProvider class composing split mixins."""

from __future__ import annotations

from app.providers.services.adapters.opencode_zen_provider.constants import (
    resolve_provider_base_url,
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

    def __init__(self, *, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = resolve_provider_base_url(base_url or self.DEFAULT_BASE_URL) or (
            base_url or self.DEFAULT_BASE_URL
        )
        self.base_url = self.base_url.rstrip("/")
        self.api_key = api_key
        # OpenCode's free pool requires a client session identifier in the
        # canonical format: ses_ + 12 hex timestamp digits + 14 Base62 characters.
        self.session_id = self.generate_session_id()
