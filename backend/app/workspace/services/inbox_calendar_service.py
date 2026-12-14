"""Unified Mail & Calendar workspace service backed by connected MCP/OAuth accounts."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.deepspace.services.mcp_bridge import normalize_mcp_result_for_agent
from app.integrations.models.mcp_connection_policy import MCPConnectionPolicy
from app.integrations.models.mcp_server import MCPServer
from app.integrations.services.mcp_runtime import execute_mcp_server_tool
from app.workspace.schemas import (
    EmailDraftRequest,
    EmailToTodoRequest,
    WorkspaceTodoCreate,
)
from app.workspace.services.service import WorkspaceService

logger = logging.getLogger(__name__)

_MAIL_KEYWORDS = ("gmail", "mail", "outlook", "inbox", "email")
_CALENDAR_KEYWORDS = ("calendar", "gcal", "event", "schedule")


def _extract_json_value(raw: Any) -> Any:
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return raw
    return raw


def _extract_record_list(
    normalized: dict[str, Any],
    *,
    preferred_keys: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Recursively extract a list of dicts from varied MCP structured/text payloads."""

    def _walk(node: Any, depth: int = 0) -> list[dict[str, Any]]:
        if depth > 5 or node is None:
            return []
        node = _extract_json_value(node)
        if isinstance(node, list):
            dicts = [item for item in node if isinstance(item, dict)]
            if dicts:
                return dicts
            # Sometimes MCP content is [{"type": "text", "text": "{...}"}]
            for item in node:
                if isinstance(item, dict) and "text" in item:
                    found = _walk(item.get("text"), depth + 1)
                    if found:
                        return found
            return []
        if isinstance(node, dict):
            for key in preferred_keys:
                if key in node:
                    found = _walk(node[key], depth + 1)
                    if found:
                        return found
            for val in node.values():
                if isinstance(val, list | dict | str):
                    found = _walk(val, depth + 1)
                    if found:
                        return found
        return []

    for root_key in ("data", "text", "content"):
        if root_key in normalized:
            records = _walk(normalized[root_key])
            if records:
                return records
    return _walk(normalized)


def _normalize_email_record(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    headers_obj = raw.get("headers")
    headers: dict[str, Any] = headers_obj if isinstance(headers_obj, dict) else {}
    payload_obj = raw.get("payload")
    payload_headers: list[Any] = []
    if isinstance(payload_obj, dict):
        candidate_headers = payload_obj.get("headers")
        if isinstance(candidate_headers, list):
            payload_headers = candidate_headers
    header_map: dict[str, str] = {str(k).lower(): str(v) for k, v in headers.items()}
    for h in payload_headers:
        if isinstance(h, dict) and h.get("name"):
            header_map[str(h["name"]).lower()] = str(h.get("value") or "")

    subject = (
        raw.get("subject") or header_map.get("subject") or raw.get("title") or "Untitled message"
    )
    sender = raw.get("from") or raw.get("sender") or header_map.get("from") or ""
    snippet = raw.get("snippet") or raw.get("preview") or raw.get("body_preview") or ""
    date_val = raw.get("date") or raw.get("received_at") or header_map.get("date") or ""
    return {
        "id": str(raw.get("id") or raw.get("messageId") or raw.get("threadId") or f"msg-{idx}"),
        "subject": str(subject),
        "from": str(sender),
        "snippet": str(snippet),
        "date": str(date_val),
    }


def _normalize_calendar_record(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    start_raw = raw.get("start")
    end_raw = raw.get("end")
    start = (
        start_raw.get("dateTime") or start_raw.get("date")
        if isinstance(start_raw, dict)
        else start_raw
    )
    end = end_raw.get("dateTime") or end_raw.get("date") if isinstance(end_raw, dict) else end_raw
    return {
        "id": str(raw.get("id") or raw.get("eventId") or f"evt-{idx}"),
        "summary": str(raw.get("summary") or raw.get("title") or raw.get("subject") or "Event"),
        "start": str(start or ""),
        "end": str(end or ""),
        "location": str(raw.get("location") or ""),
    }


def _build_limit_args(tool: dict[str, Any], limit: int) -> dict[str, Any]:
    schema_obj = tool.get("inputSchema")
    schema: dict[str, Any] = schema_obj if isinstance(schema_obj, dict) else {}
    props_obj = schema.get("properties")
    props: dict[str, Any] = props_obj if isinstance(props_obj, dict) else {}
    clamped = max(1, min(limit, 50))
    for candidate in (
        "max_results",
        "maxResults",
        "limit",
        "page_size",
        "top",
        "count",
    ):
        if candidate in props:
            return {candidate: clamped}
    return {}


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
                    .outerjoin(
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
                        MCPServer.status.in_(("connected", "active", "ready")),
                        or_(
                            MCPConnectionPolicy.id.is_(None),
                            MCPConnectionPolicy.default_enabled.is_(True),
                        ),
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

    @staticmethod
    def _server_matches_domain(server: MCPServer, keywords: tuple[str, ...]) -> bool:
        haystack = f"{server.name or ''} {server.provider_slug or ''}".lower()
        return any(k in haystack for k in keywords)

    def _find_matching_tools(
        self, domain_keywords: tuple[str, ...], action_keywords: tuple[str, ...]
    ) -> list[tuple[MCPServer, dict[str, Any]]]:
        matches: list[tuple[MCPServer, dict[str, Any]]] = []
        for server in self._connected_servers():
            config = server.config if isinstance(server.config, dict) else {}
            tools = config.get("mcp_tools_cache")
            if not isinstance(tools, list):
                continue
            server_text = f"{server.name or ''} {server.provider_slug or ''}".lower()
            for raw_tool in tools:
                if not isinstance(raw_tool, dict):
                    continue
                t_name = str(raw_tool.get("name") or "").lower()
                t_desc = str(raw_tool.get("description") or "").lower()
                haystack = f"{server_text} {t_name} {t_desc}"
                if any(k in haystack for k in domain_keywords) and any(
                    a in t_name for a in action_keywords
                ):
                    matches.append((server, raw_tool))
        return matches

    async def list_inbox(self, *, limit: int = 15) -> dict[str, Any]:
        servers = [
            {"id": str(s.id), "name": s.name}
            for s in self._connected_servers()
            if self._server_matches_domain(s, _MAIL_KEYWORDS)
        ]
        if not servers:
            return {
                "connected": False,
                "servers": [],
                "messages": [],
                "message": "No Mail MCP server connected. Connect Gmail or Outlook in MCP Servers to view and triage emails.",
            }

        candidates = self._find_matching_tools(
            _MAIL_KEYWORDS,
            (
                "list_messages",
                "list_emails",
                "fetch_emails",
                "list_threads",
                "search",
                "list",
            ),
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
            raw = await asyncio.wait_for(
                execute_mcp_server_tool(
                    db=self.db,
                    settings=self.settings,
                    server=server,
                    tool_name=str(tool.get("name")),
                    arguments=_build_limit_args(tool, limit),
                ),
                timeout=8.0,
            )
            normalized = normalize_mcp_result_for_agent(raw)
            extracted = _extract_record_list(
                normalized,
                preferred_keys=(
                    "messages",
                    "emails",
                    "threads",
                    "items",
                    "results",
                    "data",
                ),
            )
            messages = [
                _normalize_email_record(item, i) for i, item in enumerate(extracted[:limit])
            ]
            return {
                "connected": True,
                "servers": servers,
                "tool_used": tool.get("name"),
                "raw_result": normalized,
                "messages": messages,
            }
        except TimeoutError:
            logger.warning("Inbox MCP fetch timed out after 8s")
            return {
                "connected": True,
                "servers": servers,
                "messages": [],
                "error": "Mail MCP server timed out. Check your connection in MCP Servers or click Refresh.",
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
                arguments={
                    "to": payload.to,
                    "subject": payload.subject,
                    "body": payload.body,
                },
            )
            return {"created": True, "result": normalize_mcp_result_for_agent(raw)}
        except Exception as exc:  # noqa: BLE001
            return {"created": False, "error": str(exc)}

    async def list_calendar_events(self, *, limit: int = 15) -> dict[str, Any]:
        servers = [
            {"id": str(s.id), "name": s.name}
            for s in self._connected_servers()
            if self._server_matches_domain(s, _CALENDAR_KEYWORDS)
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
            raw = await asyncio.wait_for(
                execute_mcp_server_tool(
                    db=self.db,
                    settings=self.settings,
                    server=server,
                    tool_name=str(tool.get("name")),
                    arguments=_build_limit_args(tool, limit),
                ),
                timeout=8.0,
            )
            normalized = normalize_mcp_result_for_agent(raw)
            extracted = _extract_record_list(
                normalized,
                preferred_keys=("events", "items", "results", "data"),
            )
            events = [
                _normalize_calendar_record(item, i) for i, item in enumerate(extracted[:limit])
            ]
            return {
                "connected": True,
                "servers": servers,
                "tool_used": tool.get("name"),
                "raw_result": normalized,
                "events": events,
            }
        except TimeoutError:
            logger.warning("Calendar MCP fetch timed out after 8s")
            return {
                "connected": True,
                "servers": servers,
                "events": [],
                "error": "Calendar MCP server timed out. Check your connection in MCP Servers or click Refresh.",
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


async def build_live_daily_briefing(db: Session, auth: AuthContext) -> dict[str, Any]:
    """Build the workspace briefing and enrich it with live connected Mail & Calendar items."""
    import asyncio

    base = WorkspaceService(db, auth.tenant_id, auth.user_id).build_daily_briefing()
    svc = InboxCalendarService(db, auth)
    inbox_res: Any
    cal_res: Any
    inbox_res, cal_res = await asyncio.gather(
        svc.list_inbox(limit=6),
        svc.list_calendar_events(limit=6),
        return_exceptions=True,
    )

    recent_emails: list[dict[str, Any]] = []
    upcoming_events: list[dict[str, Any]] = []
    live_sources: list[str] = list(base.get("connected_sources") or [])

    if isinstance(inbox_res, dict):
        recent_emails = list(inbox_res.get("messages") or [])
        for srv in inbox_res.get("servers") or []:
            name = str(srv.get("name") or "")
            if name and name not in live_sources:
                live_sources.append(name)

    if isinstance(cal_res, dict):
        upcoming_events = list(cal_res.get("events") or [])
        for srv in cal_res.get("servers") or []:
            name = str(srv.get("name") or "")
            if name and name not in live_sources:
                live_sources.append(name)

    base["connected_sources"] = live_sources
    base["recent_emails"] = recent_emails
    base["upcoming_events"] = upcoming_events
    base["stats"]["recent_emails"] = len(recent_emails)
    base["stats"]["upcoming_events"] = len(upcoming_events)

    if recent_emails or upcoming_events:
        base["summary"] = (
            f"{base['summary']} Fetched {len(recent_emails)} recent emails and "
            f"{len(upcoming_events)} upcoming calendar events."
        )
    return base
