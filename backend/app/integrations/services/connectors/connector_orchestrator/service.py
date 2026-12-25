"""Core ConnectorOrchestrator class composing split mixins."""

from __future__ import annotations

from app.integrations.services.connectors.connector_orchestrator.constants import (
    AuditService,
    ConnectorService,
    Session,
    UniversalMCPConnector,
    WebConnector,
    get_settings,
)
from app.integrations.services.connectors.connector_orchestrator.health import HealthMixin
from app.integrations.services.connectors.connector_orchestrator.lifecycle import LifecycleMixin
from app.integrations.services.connectors.connector_orchestrator.sync import SyncMixin


class ConnectorOrchestrator(
    SyncMixin,
    LifecycleMixin,
    HealthMixin,
):
    """
    Main entry point for running connector syncs.
    Maps integration types to their respective services.
    """

    _REGISTRY: dict[str, type[ConnectorService]] = {
        "web-crawler": WebConnector,
        "google-drive": UniversalMCPConnector,
        "github": UniversalMCPConnector,
        "slack": UniversalMCPConnector,
        "notion": UniversalMCPConnector,
        "gmail": UniversalMCPConnector,
        "google-calendar": UniversalMCPConnector,
    }

    def __init__(self, session: Session):
        self.session = session
        self.settings = get_settings()
        self.audit = AuditService(session)
