"""Typed attribute base stub for ConnectorOrchestrator mixins."""

from __future__ import annotations

from typing import Any


class ConnectorOrchestratorMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    session: Any
    settings: Any
    audit: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
