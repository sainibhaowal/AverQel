"""Typed attribute base stub for ComposioService mixins."""

from __future__ import annotations

from typing import Any


class ComposioServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Any
    settings: Any
    crypto: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
