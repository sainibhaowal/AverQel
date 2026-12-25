"""Typed attribute base stub for OpenAICompatibleProvider mixins."""

from __future__ import annotations

from typing import Any


class OpenAICompatibleMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    _GEMMA_CHANNEL_THOUGHT = "<|channel>thought"
    _GEMMA_CHANNEL_END = "<channel|>"

    provider_name: Any
    supports_embeddings: Any
    base_url: Any
    api_key: Any
    provider_metadata: Any
    model_listing_timeout_seconds: Any
    endpoint_settings: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
