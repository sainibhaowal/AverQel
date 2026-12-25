"""Typed attribute base stub for DeepSpaceTurnQueueStore mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class TurnQueueMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Session

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
