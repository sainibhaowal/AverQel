"""Typed attribute base stub for BrowserAutomationService mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.browser.services.worker_client import BrowserWorkerClient


class BrowserServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Session
    settings: Any
    worker: BrowserWorkerClient

    @staticmethod
    def _error_payload(code: str, message: str) -> dict[str, Any]:
        raise NotImplementedError

    def _pending_payload(self, row: Any) -> dict[str, Any]:
        raise NotImplementedError

    def _sanitize_worker_result(
        self,
        raw: dict[str, Any],
        *,
        action: str,
        site_hint: str,
        scrub_value: str | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
