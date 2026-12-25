"""Core OpenAICompatibleProvider class composing split mixins."""

from __future__ import annotations

from app.providers.services.adapters.openai_compatible.chat_requests import ChatRequestsMixin
from app.providers.services.adapters.openai_compatible.chat_streaming import ChatStreamingMixin
from app.providers.services.adapters.openai_compatible.constants import (
    openai_compatible_settings,
    resolve_provider_base_url,
)
from app.providers.services.adapters.openai_compatible.embeddings_rerank import (
    EmbeddingsRerankMixin,
)
from app.providers.services.adapters.openai_compatible.response_utils import ResponseUtilsMixin


class OpenAICompatibleProvider(
    ChatRequestsMixin,
    ChatStreamingMixin,
    EmbeddingsRerankMixin,
    ResponseUtilsMixin,
):
    provider_name = "openai-compatible"
    MAX_MODEL_LISTING_TIMEOUT_SECONDS = 30.0
    _GEMMA_CHANNEL_THOUGHT = "<|channel>thought"
    _GEMMA_CHANNEL_END = "<channel|>"

    def __init__(
        self,
        *,
        supports_embeddings: bool = False,
        base_url: str | None = None,
        api_key: str | None = None,
        provider_name: str | None = None,
        provider_metadata: dict[str, object] | None = None,
        model_listing_timeout_seconds: float = 8.0,
    ) -> None:
        # Registry-created instances use this to retain the concrete catalog
        # provider (Groq, OpenRouter, vLLM, custom, …) while sharing the
        # OpenAI-compatible transport and stream parser.
        self.provider_name = provider_name or type(self).provider_name
        self.supports_embeddings = supports_embeddings
        self.base_url = resolve_provider_base_url(base_url)
        self.api_key = api_key
        self.provider_metadata = dict(provider_metadata or {})
        self.model_listing_timeout_seconds = min(
            max(float(model_listing_timeout_seconds), 1.0),
            self.MAX_MODEL_LISTING_TIMEOUT_SECONDS,
        )
        self.endpoint_settings = openai_compatible_settings(
            self.provider_metadata, provider_type=self.provider_name
        )
