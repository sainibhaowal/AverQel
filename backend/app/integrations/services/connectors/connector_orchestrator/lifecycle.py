"""ConnectorOrchestrator CRUD, auth, and token handling (8 methods)."""

from __future__ import annotations

from app.integrations.services.connectors.connector_orchestrator._base import (
    ConnectorOrchestratorMixinBase,
)
from app.integrations.services.connectors.connector_orchestrator.constants import (
    UTC,
    Any,
    Connector,
    datetime,
    future_iso,
    now_iso,
)
from app.integrations.services.connectors.connector_orchestrator.sync import SyncMixin


class LifecycleMixin(ConnectorOrchestratorMixinBase):
    def _decorate_with_cached_snapshot(
        self,
        *,
        connector: Connector,
        report: dict[str, Any],
    ) -> dict[str, Any]:
        snapshot = self._last_success_snapshot(connector)
        if not snapshot:
            return report

        decorated = dict(report)
        metadata = dict(decorated.get("metadata") or {})
        metadata.update(
            {
                "has_fallback_snapshot": True,
                "fallback_mode": "last_success_snapshot",
                "last_success_snapshot_document_id": snapshot.get("document_id"),
                "last_success_snapshot_title": snapshot.get("title"),
                "last_success_snapshot_synced_at": snapshot.get("synced_at"),
            }
        )
        decorated["metadata"] = metadata
        if not decorated.get("healthy"):
            decorated["status"] = "stale"
        return decorated

    def _persist_success_snapshot(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        result: dict[str, Any],
        document_id: Any | None,
    ) -> dict[str, Any]:
        snapshot = {
            "integration_slug": integration_slug,
            "document_id": str(document_id) if document_id is not None else None,
            "filename": result.get("filename"),
            "title": result.get("title") or connector.name,
            "summary": result.get("summary") or result.get("description"),
            "hash": result.get("hash"),
            "synced_at": now_iso(),
        }
        config = dict(connector.config or {})
        config[Connector.LAST_SUCCESS_SNAPSHOT_KEY] = snapshot
        connector.config = config
        return snapshot

    def _update_sync_checkpoint(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        run_id: str,
        phase: str,
        attempt: int = 1,
        status: str = "running",
        error_code: str | None = None,
        error_message: str | None = None,
        retryable: bool | None = None,
        retry_after_at: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        checkpoint = {
            "run_id": run_id,
            "connector_id": str(connector.id),
            "connector_name": connector.name,
            "integration_slug": integration_slug,
            "phase": phase,
            "status": status,
            "attempt": attempt,
            "updated_at": now_iso(),
            "error_code": error_code,
            "error_message": error_message,
            "retryable": retryable,
            "retry_after_at": retry_after_at,
            **dict(extra or {}),
        }
        config = dict(connector.config or {})
        config[Connector.SYNC_CHECKPOINT_CONFIG_KEY] = checkpoint
        connector.config = config
        self.session.flush()
        return checkpoint

    @staticmethod
    def _compute_retry_after_at(*, attempt: int | None) -> str | None:
        if attempt is None:
            return None
        delay_seconds = min(15 * 60, max(30, 30 * (2 ** max(0, int(attempt) - 1))))
        return future_iso(delay_seconds)

    @staticmethod
    def _retry_after_seconds(retry_after_at: str | None) -> int | None:
        if not retry_after_at:
            return None
        parsed = SyncMixin._parse_health_datetime(retry_after_at)
        if parsed is None:
            return None
        remaining = int((parsed - datetime.now(tz=UTC)).total_seconds())
        return max(0, remaining)

    @staticmethod
    def _sync_error_domain(
        *, error_code: str | None, phase: str | None, retryable: bool | None = None
    ) -> str:
        normalized_code = str(error_code or "").strip().lower()
        normalized_phase = str(phase or "").strip().lower()
        if normalized_code in {"credential_decryption_failed"}:
            return "credentials"
        if normalized_code in {"integration_not_found", "integration_service_missing"}:
            return "configuration"
        if normalized_code in {"validation_failed", "invalid_config"}:
            return "validation"
        if normalized_code in {"auth_expired", "unauthorized"}:
            return "authorization"
        if normalized_code in {
            "connectivity_failure",
            "rate_limited",
            "provider_timeout",
            "temporary_failure",
        }:
            return "upstream"
        if normalized_phase in {"credentials"}:
            return "credentials"
        if normalized_phase in {"sync_preflight"}:
            return "health"
        if normalized_phase in {"fetch"}:
            return "fetch"
        if normalized_phase in {"ingest", "finalize", "sync_error"}:
            return "execution" if retryable is not False else "execution"
        return "unknown"

    @staticmethod
    def _is_retryable_connector_error(error_code: str | None) -> bool:
        return str(error_code or "") in {
            "connectivity_failure",
            "rate_limited",
            "provider_timeout",
            "temporary_failure",
        }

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
        response: dict[str, Any] = {
            "status": status,
            "message": message,
            "sync": {
                "run_id": run_id,
                "phase": phase,
                "attempt": attempt,
                "duration_ms": duration_ms,
                "started_at": started_at,
                "completed_at": completed_at,
                "error_code": error_code,
                "retryable": retryable,
                "retry_after_at": retry_after_at,
                "retry_after_seconds": LifecycleMixin._retry_after_seconds(retry_after_at),
                "error_domain": LifecycleMixin._sync_error_domain(
                    error_code=error_code, phase=phase, retryable=retryable
                ),
            },
        }
        if health is not None:
            response["health"] = health
        if fallback_snapshot is not None:
            response["fallback_snapshot"] = fallback_snapshot
        if document_id is not None:
            response["document_id"] = document_id
        if extra:
            nested_sync = extra.pop("sync", None)
            response.update(extra)
            if isinstance(nested_sync, dict):
                response.setdefault("sync", {}).update(nested_sync)
                sync_payload = response.setdefault("sync", {})
                if sync_payload.get("retry_after_at") is not None:
                    sync_payload["retry_after_seconds"] = LifecycleMixin._retry_after_seconds(
                        str(sync_payload.get("retry_after_at"))
                    )
        return response
