"""Typed attribute base stub for ConnectorOrchestrator mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class ConnectorOrchestratorMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    session: Session
    settings: Any
    audit: Any

    @staticmethod
    def _build_sync_response(
        *,
        status: str,
        message: str,
        run_id: str | None,
        phase: str | None = None,
        attempt: int | None = None,
        duration_ms: int | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        error_code: str | None = None,
        retryable: bool | None = None,
        retry_after_at: str | None = None,
        health: dict[str, Any] | None = None,
        fallback_snapshot: dict[str, Any] | None = None,
        document_id: Any | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _apply_health_report(
        self,
        *,
        connector: Any,
        integration_slug: str,
        report: dict[str, Any],
        phase: str,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _decorate_with_cached_snapshot(
        self, *, connector: Any, report: dict[str, Any]
    ) -> dict[str, Any]:
        raise NotImplementedError

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
