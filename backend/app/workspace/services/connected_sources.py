"""Shared discovery of connected tenant/user MCP sources for workspace features."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.integrations.models.mcp_connection_policy import MCPConnectionPolicy
from app.integrations.models.mcp_server import MCPServer

logger = logging.getLogger(__name__)

MAIL_KEYWORDS: tuple[str, ...] = ("gmail", "mail", "outlook", "inbox", "email")
CALENDAR_KEYWORDS: tuple[str, ...] = ("calendar", "gcal", "event", "schedule")
MAIL_CALENDAR_KEYWORDS: tuple[str, ...] = MAIL_KEYWORDS + CALENDAR_KEYWORDS
CONNECTED_MCP_STATUSES: tuple[str, ...] = ("connected", "active", "ready")


def list_connected_mcp_servers(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    limit: int = 20,
) -> list[MCPServer]:
    """Return user-owned MCP servers that are enabled, connected, and policy-allowed."""
    if not callable(getattr(db, "execute", None)):
        return []
    try:
        return list(
            db.execute(
                select(MCPServer)
                .outerjoin(
                    MCPConnectionPolicy,
                    and_(
                        MCPConnectionPolicy.server_id == MCPServer.id,
                        MCPConnectionPolicy.tenant_id == MCPServer.tenant_id,
                        MCPConnectionPolicy.user_id == MCPServer.user_id,
                    ),
                )
                .where(
                    MCPServer.tenant_id == tenant_id,
                    MCPServer.user_id == user_id,
                    MCPServer.enabled.is_(True),
                    MCPServer.status.in_(CONNECTED_MCP_STATUSES),
                    or_(
                        MCPConnectionPolicy.id.is_(None),
                        MCPConnectionPolicy.default_enabled.is_(True),
                    ),
                )
                .order_by(MCPServer.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
    except Exception:  # noqa: BLE001
        logger.debug("Unable to query connected MCP servers", exc_info=True)
        return []


def server_matches_keywords(server: MCPServer, keywords: Sequence[str]) -> bool:
    haystack = f"{server.name or ''} {getattr(server, 'provider_slug', '') or ''}".lower()
    return any(keyword in haystack for keyword in keywords)


def connected_mail_calendar_names(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> list[str]:
    """Return unique names of connected mail/calendar MCP servers for briefing summaries."""
    names: list[str] = []
    for server in list_connected_mcp_servers(db, tenant_id=tenant_id, user_id=user_id):
        if not server_matches_keywords(server, MAIL_CALENDAR_KEYWORDS):
            continue
        name = (server.name or "").strip()
        if name and name not in names:
            names.append(name)
    return names
