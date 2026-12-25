"""Typed attribute base stub for ProviderManagementService mixins."""

from __future__ import annotations

from typing import Any


class ProviderManagementMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
