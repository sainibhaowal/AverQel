"""ConnectorOrchestrator connector sync execution (8 methods)."""

from __future__ import annotations

from app.integrations.services.connectors.connector_orchestrator._base import (
    ConnectorOrchestratorMixinBase,
)
from app.integrations.services.connectors.connector_orchestrator.constants import (
    UTC,
    Any,
    Connector,
    ConnectorHealthStatus,
    ConnectorStatus,
    Session,
    backoff_seconds,
    cast,
    datetime,
    future_iso,
    logger,
    now_iso,
    set_db_tenant_context,
    uuid,
)


class SyncMixin(ConnectorOrchestratorMixinBase):
    @staticmethod
    def _emit_progress(
        progress_callback: Any | None,
        *,
        phase: str,
        message: str,
        **extra: Any,
    ) -> None:
        if not callable(progress_callback):
            return
        try:
            progress_callback({"phase": phase, "message": message, **extra})
        except Exception:
            logger.debug("Connector progress callback failed", exc_info=True)

    @staticmethod
    def _parse_health_datetime(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed

    def _connector_health_state(self, connector: Connector) -> dict[str, Any]:
        config = connector.config if isinstance(connector.config, dict) else {}
        health = config.get(Connector.HEALTH_CONFIG_KEY)
        return dict(health) if isinstance(health, dict) else {}

    def _last_success_snapshot(self, connector: Connector) -> dict[str, Any] | None:
        config = connector.config if isinstance(connector.config, dict) else {}
        snapshot = config.get(Connector.LAST_SUCCESS_SNAPSHOT_KEY)
        return dict(snapshot) if isinstance(snapshot, dict) else None

    def _health_circuit_open(self, connector: Connector) -> bool:
        circuit_open_until = self._parse_health_datetime(
            self._connector_health_state(connector).get("circuit_open_until")
        )
        return bool(circuit_open_until and circuit_open_until > datetime.now(tz=UTC))

    @staticmethod
    def _apply_tenant_context(session: Session, tenant_id: uuid.UUID) -> None:
        set_db_tenant_context(session, tenant_id)

    @staticmethod
    def _normalize_health_report(report: Any) -> dict[str, Any]:
        if not isinstance(report, dict):
            report = {}
        healthy = bool(report.get("healthy"))
        raw_status = (
            str(report.get("status") or ("healthy" if healthy else "degraded")).strip().lower()
        )
        status: ConnectorHealthStatus = cast(
            ConnectorHealthStatus,
            (
                raw_status
                if raw_status in {"healthy", "degraded", "auth_expired", "offline", "stale"}
                else ("healthy" if healthy else "degraded")
            ),
        )
        metadata = report.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        return {
            "healthy": healthy,
            "status": status,
            "error_code": report.get("error_code"),
            "error_message": report.get("error_message") or report.get("message"),
            "http_status": report.get("http_status"),
            "metadata": metadata,
            "checked_at": str(report.get("checked_at") or now_iso()),
            "last_good_at": report.get("last_good_at"),
            "circuit_open_until": report.get("circuit_open_until"),
            "consecutive_failures": int(report.get("consecutive_failures") or 0),
            "latency_ms": report.get("latency_ms"),
        }

    def _apply_health_report(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        report: Any,
        phase: str,
    ) -> dict[str, Any]:
        normalized = self._normalize_health_report(report)
        current_health = self._connector_health_state(connector)
        checked_at = normalized["checked_at"]
        metadata = dict(current_health.get("metadata") or {})
        metadata.update(normalized.get("metadata") or {})

        if normalized["healthy"]:
            consecutive_failures = 0
            circuit_open_until = None
            last_good_at = checked_at
            connector.status = ConnectorStatus.ACTIVE
            connector.last_error = None
            connector.error_count = 0
        else:
            consecutive_failures = max(1, int(current_health.get("consecutive_failures") or 0) + 1)
            circuit_open_until = future_iso(backoff_seconds(consecutive_failures))
            last_good_at = current_health.get("last_good_at")
            connector.error_count = consecutive_failures
            connector.last_error = normalized["error_message"] or normalized["error_code"]
            connector.status = (
                ConnectorStatus.ERROR
                if normalized["status"] == "auth_expired"
                else ConnectorStatus.PAUSED
            )

        health_contract = {
            "status": normalized["status"],
            "healthy": normalized["healthy"],
            "last_checked_at": checked_at,
            "last_good_at": last_good_at,
            "circuit_open_until": circuit_open_until,
            "consecutive_failures": consecutive_failures,
            "last_error_code": normalized["error_code"],
            "last_error_message": normalized["error_message"],
            "http_status": normalized["http_status"],
            "latency_ms": normalized["latency_ms"],
            "metadata": {
                **metadata,
                "integration_slug": integration_slug,
                "phase": phase,
            },
        }
        config = dict(connector.config or {})
        config[Connector.HEALTH_CONFIG_KEY] = health_contract
        connector.config = config
        return health_contract
