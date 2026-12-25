"""Typed attribute base stub for IngestionService mixins."""

from __future__ import annotations

from typing import Any


class IngestionServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Any
    settings: Any
    documents: Any
    jobs: Any
    chunks: Any
    idempotency: Any
    storage: Any
    storage_quota: Any
    malware: Any
    parser: Any
    extractor_router: Any
    chunking: Any
    embedding: Any
    redis: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
