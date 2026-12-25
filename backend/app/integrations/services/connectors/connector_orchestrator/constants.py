import hashlib
import logging
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.deepspace.memory.service import TodoService
from app.deepspace.models.runtime.agent_activity import AgentActivity
from app.documents.models.collection_notification import CollectionNotification
from app.documents.repositories.collection_notifications import (
    CollectionNotificationsRepository,
)
from app.infra.database.session import get_session_factory, set_db_tenant_context
from app.ingestion.services.pipeline.service import IngestionService
from app.integrations.models.connector import Connector, ConnectorStatus
from app.integrations.models.connector_secret import ConnectorSecret
from app.integrations.models.integration import Integration
from app.integrations.services.common.health_utils import (
    ConnectorHealthStatus,
    backoff_seconds,
    build_health_report,
    classify_health_status,
    future_iso,
    now_iso,
)
from app.integrations.services.connectors.connector_secret_crypto import ConnectorSecretCrypto
from app.integrations.services.connectors.connector_service import ConnectorService
from app.integrations.services.mcp.mcp_runtime import UniversalMCPConnector
from app.integrations.services.web.web_connector import WebConnector
from app.storage.services.storage_quota import StorageQuotaService
from app.system.services.audit_service import AuditService

logger = logging.getLogger(__name__)


def _notify_user(
    *,
    session: Session,
    recipient_user_id: uuid.UUID,
    message: str,
    event_type: str = "agent_intervention",
    collection_name: str = "AverQel Proactive",
    actor_user_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
) -> None:
    CollectionNotificationsRepository(session).create(
        CollectionNotification(
            recipient_user_id=recipient_user_id,
            actor_user_id=actor_user_id,
            collection_name=collection_name,
            event_type=event_type,
            idempotency_key=idempotency_key
            or hashlib.sha256(
                "|".join(
                    [
                        str(recipient_user_id),
                        str(actor_user_id or ""),
                        collection_name,
                        event_type,
                        message,
                    ]
                ).encode("utf-8")
            ).hexdigest(),
            message=message,
        )
    )


__all__ = [
    "AgentActivity",
    "Any",
    "AuditService",
    "AuthContext",
    "CollectionNotification",
    "CollectionNotificationsRepository",
    "Connector",
    "ConnectorHealthStatus",
    "ConnectorSecret",
    "ConnectorSecretCrypto",
    "ConnectorService",
    "ConnectorStatus",
    "IngestionService",
    "Integration",
    "Session",
    "SimpleNamespace",
    "StorageQuotaService",
    "TodoService",
    "UTC",
    "UniversalMCPConnector",
    "WebConnector",
    "_notify_user",
    "backoff_seconds",
    "build_health_report",
    "cast",
    "classify_health_status",
    "datetime",
    "future_iso",
    "get_session_factory",
    "get_settings",
    "hashlib",
    "logger",
    "logging",
    "now_iso",
    "select",
    "set_db_tenant_context",
    "text",
    "uuid",
]
