"""Per-user Composio SDK adapter for catalog, OAuth, and hosted MCP sessions."""

from __future__ import annotations

import base64
import hmac
import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.automations.models.composio_webhook_subscription import ComposioWebhookSubscription
from app.core.config import Settings
from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.integrations.models.composio_credential import ComposioCredential
from app.integrations.models.mcp_server import MCPServer
from app.integrations.services.connectors.connector_secret_crypto import ConnectorSecretCrypto
from app.integrations.services.mcp.mcp_endpoint_security import validate_remote_endpoint

logger = logging.getLogger(__name__)

COMPOSIO_PROVIDER_PREFIX = "composio:"

COMPOSIO_API_HOST = "backend.composio.dev"

COMPOSIO_TOOLKIT_SLUG_PATTERN = re.compile(
    r"^(?:[a-z0-9][a-z0-9_-]{0,127}|_[a-z0-9][a-z0-9_-]{0,126})$"
)

COMPOSIO_TOOL_PAGE_LIMIT = 100

COMPOSIO_SCHEMA_FIELD_LIMIT = 100


class ComposioConfigurationError(RuntimeError):
    """A safe-to-display Composio configuration or catalog error."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        self.status_code = status_code
        super().__init__(message)


def _key_validation_error(exc: Exception) -> ComposioConfigurationError:
    """Map Composio SDK failures to safe, actionable messages without exposing payloads."""
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None)
    if not isinstance(status_code, int):
        status_code = getattr(exc, "status_code", None)

    if status_code == 401:
        return ComposioConfigurationError(
            "Composio rejected this project API key. Check that it is active and copied from the intended project.",
            status_code=401,
        )
    if status_code == 403:
        return ComposioConfigurationError(
            "This Composio project key cannot read the toolkit catalog. Enable Toolkit read access for the key.",
            status_code=403,
        )
    if status_code == 429:
        return ComposioConfigurationError(
            "Composio rate-limited key validation. Wait a moment, then try again.",
            status_code=429,
        )
    if isinstance(status_code, int) and status_code >= 500:
        return ComposioConfigurationError(
            "Composio is temporarily unavailable. Try validating the key again shortly.",
            status_code=502,
        )

    error_name = type(exc).__name__.casefold()
    if "timeout" in error_name:
        return ComposioConfigurationError(
            "Composio key validation timed out. Check the connection and try again.",
            status_code=504,
        )
    if "connection" in error_name or "network" in error_name:
        return ComposioConfigurationError(
            "AverQel could not reach Composio to validate the key. Check outbound HTTPS/DNS and retry.",
            status_code=503,
        )
    return ComposioConfigurationError(
        "Composio could not validate this project API key. Check the key and its Toolkit read permission.",
        status_code=400,
    )


@dataclass(frozen=True, slots=True)
class ComposioConnectionStart:
    server: MCPServer
    authorization_url: str | None
    already_connected: bool = False
    authorization_required: bool = True


def composio_user_id(tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
    """Derive a stable, non-email Composio identity from the authenticated owner."""
    return f"averqel:{tenant_id}:{user_id}"


def composio_provider_slug(toolkit_slug: str) -> str:
    return f"{COMPOSIO_PROVIDER_PREFIX}{toolkit_slug}"


def composio_callback_url(public_origin: str | None, toolkit_slug: str) -> str | None:
    """Build the user-facing OAuth redirect URL from AverQel's configured origin."""
    origin = (public_origin or "").strip().rstrip("/")
    try:
        parsed = urlsplit(origin)
        hostname = (parsed.hostname or "").lower()
        local_http = parsed.scheme == "http" and hostname in {"localhost", "127.0.0.1", "::1"}
        origin_port = parsed.port
        if (
            not origin
            or (parsed.scheme != "https" and not local_http)
            or not hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or origin_port == 0
        ):
            return None
        return urlunsplit(
            (
                parsed.scheme,
                parsed.netloc,
                "/dashboard/mcp/composio/callback",
                urlencode({"toolkit_slug": toolkit_slug}),
                "",
            )
        )
    except ValueError:
        return None


def is_composio_server(server: MCPServer) -> bool:
    return str(getattr(server, "provider_slug", None) or "").startswith(COMPOSIO_PROVIDER_PREFIX)


def _credential_query(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ComposioCredential | None:
    set_db_tenant_context(db, tenant_id)
    set_db_user_context(db, user_id)
    return db.execute(
        select(ComposioCredential).where(
            ComposioCredential.tenant_id == tenant_id,
            ComposioCredential.user_id == user_id,
        )
    ).scalar_one_or_none()


def _sdk(api_key: str) -> Any:
    try:
        from composio import Composio
    except ImportError as exc:  # pragma: no cover - requirements install the SDK
        raise ComposioConfigurationError("The Composio integration is unavailable.") from exc
    return Composio(api_key=api_key)


def _field(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _dump(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    serializer = getattr(value, "model_dump", None)
    if callable(serializer):
        dumped = serializer(mode="json", exclude_none=True)
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _schema_property(value: Any, *, depth: int = 0) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {"type": "string"}
    if depth > 8:
        return {"type": "object", "properties": {}, "additionalProperties": False}
    result: dict[str, Any] = {}
    allowed = {
        "type",
        "description",
        "enum",
        "format",
        "default",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "pattern",
    }
    for key in allowed:
        item = value.get(key)
        if key not in value:
            continue
        if key == "description" and isinstance(item, str):
            result[key] = item[:1200]
        elif key == "enum" and isinstance(item, list):
            result[key] = [
                option
                for option in item[:100]
                if option is None or isinstance(option, str | int | float | bool)
            ]
        elif key == "pattern" and isinstance(item, str):
            result[key] = item[:256]
        elif key in {"type", "format", "default"}:
            if isinstance(item, str | int | float | bool) or item is None:
                result[key] = item
        elif key in {"minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems"}:
            if isinstance(item, int | float):
                result[key] = item
    if isinstance(value.get("properties"), dict):
        result["properties"] = {
            str(key)[:160]: _schema_property(child, depth=depth + 1)
            for key, child in list(value["properties"].items())[:COMPOSIO_SCHEMA_FIELD_LIMIT]
        }
        result["additionalProperties"] = False
        required = value.get("required")
        if isinstance(required, list):
            result["required"] = [
                str(name)[:160]
                for name in required[:COMPOSIO_SCHEMA_FIELD_LIMIT]
                if str(name) in result["properties"]
            ]
    if isinstance(value.get("items"), dict):
        result["items"] = _schema_property(value["items"], depth=depth + 1)
    return result or {"type": "string"}


def _input_schema(raw: Any) -> dict[str, Any]:
    """Normalize Composio's parameter map into the JSON Schema MCP expects."""
    if not isinstance(raw, dict):
        return {"type": "object", "properties": {}, "additionalProperties": False}
    if raw.get("type") == "object" and isinstance(raw.get("properties"), dict):
        object_properties = {
            str(name)[:160]: _schema_property(value)
            for name, value in list(raw["properties"].items())[:COMPOSIO_SCHEMA_FIELD_LIMIT]
        }
        object_required = raw.get("required")
        return {
            "type": "object",
            "properties": object_properties,
            "required": (
                [
                    str(name)[:160]
                    for name in object_required[:COMPOSIO_SCHEMA_FIELD_LIMIT]
                    if str(name) in object_properties
                ]
                if isinstance(object_required, list)
                else []
            ),
            "additionalProperties": False,
        }
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, definition in list(raw.items())[:COMPOSIO_SCHEMA_FIELD_LIMIT]:
        if not isinstance(name, str):
            continue
        name = name[:160]
        properties[name] = _schema_property(definition)
        if isinstance(definition, dict) and definition.get("required") is True:
            required.append(name)
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def classify_composio_tool(name: str, tool: dict[str, Any] | None = None) -> str:
    """Classify Composio actions conservatively for AverQel's approval policy."""
    metadata = tool or {}
    labels = {
        str(item).strip().lower()
        for item in metadata.get("risk_labels", [])
        if isinstance(item, str)
    }
    if "delete" in labels:
        return "delete"
    if "external_message" in labels:
        return "external_message"
    if "write" in labels:
        return "write"
    if "read" in labels:
        return "read"

    normalized = re.sub(r"[^a-z0-9]+", "_", str(name).casefold()).strip("_")
    segments = set(normalized.split("_"))
    if segments & {"delete", "remove", "destroy", "revoke", "trash", "terminate", "cancel"}:
        return "delete"
    read_verbs = {
        "get",
        "list",
        "search",
        "fetch",
        "find",
        "read",
        "view",
        "query",
        "lookup",
        "check",
        "retrieve",
        "download",
    }
    action_verbs = {
        "add",
        "append",
        "cancel",
        "create",
        "delete",
        "destroy",
        "download",
        "edit",
        "fetch",
        "find",
        "get",
        "insert",
        "list",
        "lookup",
        "modify",
        "patch",
        "post",
        "publish",
        "query",
        "read",
        "remove",
        "replace",
        "retrieve",
        "revoke",
        "search",
        "send",
        "submit",
        "update",
        "upload",
        "view",
        "write",
    }
    external_verbs = {
        "comment",
        "email",
        "forward",
        "invite",
        "message",
        "notify",
        "post",
        "publish",
        "reply",
        "send",
    }
    tokens = normalized.split("_")
    first_action = next((token for token in tokens if token in action_verbs | external_verbs), None)
    if first_action in external_verbs:
        return "external_message"
    if first_action in read_verbs:
        return "read"
    return "write"


__all__ = [
    "Any",
    "COMPOSIO_API_HOST",
    "COMPOSIO_PROVIDER_PREFIX",
    "COMPOSIO_SCHEMA_FIELD_LIMIT",
    "COMPOSIO_TOOLKIT_SLUG_PATTERN",
    "COMPOSIO_TOOL_PAGE_LIMIT",
    "ComposioConfigurationError",
    "ComposioConnectionStart",
    "ComposioCredential",
    "ComposioWebhookSubscription",
    "ConnectorSecretCrypto",
    "MCPServer",
    "Session",
    "Settings",
    "_credential_query",
    "_dump",
    "_field",
    "_input_schema",
    "_key_validation_error",
    "_schema_property",
    "_sdk",
    "base64",
    "classify_composio_tool",
    "composio_callback_url",
    "composio_provider_slug",
    "composio_user_id",
    "dataclass",
    "hmac",
    "is_composio_server",
    "logger",
    "logging",
    "parse_qs",
    "re",
    "select",
    "set_db_tenant_context",
    "set_db_user_context",
    "urlencode",
    "urlsplit",
    "urlunsplit",
    "uuid",
    "validate_remote_endpoint",
]
