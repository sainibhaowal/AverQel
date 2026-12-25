"""Typed attribute base stub for OpenCodeZenProvider mixins."""

from __future__ import annotations

from typing import Any


class OpenCodeZenMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    base_url: Any
    api_key: Any
    session_id: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
