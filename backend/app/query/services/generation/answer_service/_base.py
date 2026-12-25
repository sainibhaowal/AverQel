"""Typed attribute base stub for AnswerService mixins."""

from __future__ import annotations

from typing import Any


class AnswerServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    no_result_answer_text: Any
    settings: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
