"""Unified Mail & Calendar workspace service backed by connected MCP/OAuth accounts."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.deepspace.services.mcp_bridge import (
    normalize_mcp_result_for_agent,
)
from app.integrations.models.mcp_connection_policy import MCPConnectionPolicy
from app.integrations.models.mcp_server import MCPServer
from app.integrations.services.mcp_runtime import execute_mcp_server_tool
from app.workspace.schemas import EmailDraftRequest, EmailToTodoRequest, WorkspaceTodoCreate
from app.workspace.services.workspace_service import WorkspaceService

logger = logging.getLogger(__name__)

_MAIL_KEYWORDS = ("gmail", "mail", "outlook", "inbox", "email")
_CALENDAR_KEYWORDS = ("calendar", "gcal", "event", "schedule")


class InboxCalendarService:
    """Discover and query user-connected Mail & Calendar MCP integrations."""

    def __init__(self, db: Session, auth: AuthContext):
        self.db = db
        self.auth = auth
        self.settings = get_settings()

    def _connected_servers(self) -> list[MCPServer]:
        if not callable(getattr(self.db, "execute", None)):
            return []
        try:
            return list(
                self.db.execute(
                    select(MCPServer)
                    .join(
                        MCPConnectionPolicy,
                        and_(
                            MCPConnectionPolicy.server_id == MCPServer.id,
                            MCPConnectionPolicy.tenant_id == MCPServer.tenant_id,
                            MCPConnectionPolicy.user_id == MCPServer.user_id,
                        ),
                    )
                    .where(
                        MCPServer.tenant_id == self.auth.tenant_id,
                        MCPServer.user_id == self.auth.user_id,
                        MCPServer.enabled.is_(True),
                        MCPServer.status == "connected",
                        MCPConnectionPolicy.default_enabled.is_(True),
                    )
                    .order_by(MCPServer.created_at.desc())
                    .limit(20)
                )
                .scalars()
                .all()
            )
        except Exception:  # noqa: BLE001
            logger.debug("Unable to query connected MCP servers", exc_info=True)
            return []

    def _find_matching_tools(
        self, domain_keywords: tuple[str, ...], action_keywords: tuple[str, ...]
    ) -> list[tuple[MCPServer, dict[str, Any]]]:
        matches: list[tuple[MCPServer, dict[str, Any]]] = []
        for server in self._connected_servers():
            config = server.config if isinstance(server.config, dict) else {}
            tools = config.get("mcp_tools_cache")
            if not isinstance(tools, list):
                continue
            server_name = str(server.name or "").lower()
            for raw_tool in tools:
                if not isinstance(raw_tool, dict):
                    continue
                t_name = str(raw_tool.get("name") or "").lower()
                t_desc = str(raw_tool.get("description") or "").lower()
                haystack = f"{server_name} {t_name} {t_desc}"
                if any(k in haystack for k in domain_keywords) and any(
                    a in t_name for a in action_keywords
                ):
                    matches.append((server, raw_tool))
        return matches

    async def list_inbox(self, *, limit: int = 15) -> dict[str, Any]:
        servers = [
            {"id": str(s.id), "name": s.name}
            for s in self._connected_servers()
            if any(k in (s.name or "").lower() for k in _MAIL_KEYWORDS)
        ]
        if not servers:
            return {
                "connected": False,
                "servers": [],
                "messages": [],
                "message": "No Mail MCP server connected. Connect Gmail or Outlook in MCP Servers to view and triage emails.",
            }

        candidates = self._find_matching_tools(
            _MAIL_KEYWORDS, ("list_messages", "list_emails", "fetch_emails", "search", "list")
        )
        if not candidates:
            return {
                "connected": True,
                "servers": servers,
                "messages": [],
                "message": "Mail server connected, but no message-listing tool was found in its cached catalog.",
            }

        server, tool = candidates[0]
        try:
            raw = await execute_mcp_server_tool(
                db=self.db,
                settings=self.settings,
                server=server,
                tool_name=str(tool.get("name")),
                arguments={"max_results": max(1, min(limit, 50))},
            )
            normalized = normalize_mcp_result_for_agent(raw)
            return {
                "connected": True,
                "servers": servers,
                "tool_used": tool.get("name"),
                "raw_result": normalized,
                "messages": (
                    normalized.get("data") if isinstance(normalized.get("data"), list) else []
                ),
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Inbox MCP fetch failed: %s", exc)
            return {
                "connected": True,
                "servers": servers,
                "messages": [],
                "error": str(exc),
            }

    async def create_draft(self, payload: EmailDraftRequest) -> dict[str, Any]:
        candidates = self._find_matching_tools(
            _MAIL_KEYWORDS, ("create_draft", "draft_email", "draft")
        )
        if not candidates:
            return {
                "created": False,
                "message": "No connected mail draft tool found. Connect Gmail or Outlook in MCP Servers first.",
            }
        server, tool = candidates[0]
        try:
            raw = await execute_mcp_server_tool(
                db=self.db,
                settings=self.settings,
                server=server,
                tool_name=str(tool.get("name")),
                arguments={"to": payload.to, "subject": payload.subject, "body": payload.body},
            )
            return {"created": True, "result": normalize_mcp_result_for_agent(raw)}
        except Exception as exc:  # noqa: BLE001
            return {"created": False, "error": str(exc)}

    async def list_calendar_events(self, *, limit: int = 15) -> dict[str, Any]:
        servers = [
            {"id": str(s.id), "name": s.name}
            for s in self._connected_servers()
            if any(k in (s.name or "").lower() for k in _CALENDAR_KEYWORDS)
        ]
        if not servers:
            return {
                "connected": False,
                "servers": [],
                "events": [],
                "message": "No Calendar MCP server connected. Connect Google Calendar or Outlook Calendar in MCP Servers to view upcoming events.",
            }

        candidates = self._find_matching_tools(
            _CALENDAR_KEYWORDS, ("list_events", "find_event", "get_events", "list")
        )
        if not candidates:
            return {
                "connected": True,
                "servers": servers,
                "events": [],
                "message": "Calendar server connected, but no event-listing tool was found in its cached catalog.",
            }

        server, tool = candidates[0]
        try:
            raw = await execute_mcp_server_tool(
                db=self.db,
                settings=self.settings,
                server=server,
                tool_name=str(tool.get("name")),
                arguments={"max_results": max(1, min(limit, 50))},
            )
            normalized = normalize_mcp_result_for_agent(raw)
            return {
                "connected": True,
                "servers": servers,
                "tool_used": tool.get("name"),
                "raw_result": normalized,
                "events": (
                    normalized.get("data") if isinstance(normalized.get("data"), list) else []
                ),
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Calendar MCP fetch failed: %s", exc)
            return {
                "connected": True,
                "servers": servers,
                "events": [],
                "error": str(exc),
            }

    def convert_email_to_todo(self, payload: EmailToTodoRequest) -> dict[str, Any]:
        ws = WorkspaceService(self.db, self.auth.tenant_id, self.auth.user_id)
        desc_parts = []
        if payload.sender:
            desc_parts.append(f"From: {payload.sender}")
        if payload.snippet:
            desc_parts.append(payload.snippet.strip())
        return ws.create_todo(
            WorkspaceTodoCreate(
                title=payload.subject.strip(),
                description="\n".join(desc_parts) if desc_parts else None,
                priority=payload.priority,
                due_at=payload.due_at,
                project="Inbox",
                tags=["email"],
                source="mail",
                source_ref=payload.message_id,
            )
        )
