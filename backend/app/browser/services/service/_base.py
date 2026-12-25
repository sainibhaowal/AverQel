"""Typed attribute base stub for BrowserAutomationService mixins."""

from __future__ import annotations

from typing import Any


class BrowserServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Any
    settings: Any
    worker: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
