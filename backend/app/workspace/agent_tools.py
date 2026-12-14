"""Shared native tool definitions and execution for DeepSpace and Aevora workspace control."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.deepspace.memory.service import MemoryService
from app.workspace.schemas import (
    EmailDraftRequest,
    EmailToTodoRequest,
    WorkspacePersonaCreate,
    WorkspacePinCreate,
    WorkspaceTodoCreate,
    WorkspaceTodoUpdate,
)
from app.workspace.services.inbox_calendar_service import (
    InboxCalendarService,
    build_live_daily_briefing,
)
from app.workspace.services.service import WorkspaceService

WORKSPACE_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "workspace_todos",
            "description": (
                "Manage the user's persistent AverQel Workspace Todos (not the internal run step ledger). "
                "Supports list, create, update, complete, and delete with priority, due_at, project, and tags."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": ["list", "create", "update", "complete", "delete"],
                    },
                    "todo_id": {"type": "string", "maxLength": 120},
                    "title": {"type": "string", "maxLength": 300},
                    "description": {"type": "string", "maxLength": 4000},
                    "status": {
                        "type": "string",
                        "enum": [
                            "pending",
                            "in_progress",
                            "completed",
                            "archived",
                            "all",
                        ],
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "medium", "high", "urgent", "all"],
                    },
                    "due_at": {"type": "string", "maxLength": 64},
                    "project": {"type": "string", "maxLength": 120},
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 20,
                    },
                    "search": {"type": "string", "maxLength": 200},
                },
                "required": ["operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "workspace_briefing",
            "description": (
                "Generate the user's Proactive Daily Briefing: overdue & due-today persistent todos, "
                "unread notifications, active scheduled automations, recent pins, active persona, and "
                "connected mail/calendar status."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "workspace_memory",
            "description": (
                "View, search, save, update, or forget the user's explicit AverQel Workspace Memories "
                "(facts, people, preferences, and ongoing projects)."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": ["list", "search", "remember", "update", "forget"],
                    },
                    "memory_id": {"type": "string", "maxLength": 120},
                    "key": {"type": "string", "maxLength": 200},
                    "value": {"type": "string", "maxLength": 4000},
                    "query": {"type": "string", "maxLength": 500},
                    "scope": {"type": "string", "enum": ["user", "session"]},
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 20,
                    },
                    "importance_score": {
                        "type": "number",
                        "minimum": 0.0,
                        "maximum": 1.0,
                    },
                },
                "required": ["operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "workspace_inbox_calendar",
            "description": (
                "Access the user's Unified Mail & Calendar Workspace via connected MCP accounts: "
                "list_emails, draft_email, list_events, or convert an email into a persistent todo (email_to_todo)."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": [
                            "list_emails",
                            "draft_email",
                            "list_events",
                            "email_to_todo",
                        ],
                    },
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                    "to": {"type": "string", "maxLength": 320},
                    "subject": {"type": "string", "maxLength": 300},
                    "body": {"type": "string", "maxLength": 15000},
                    "sender": {"type": "string", "maxLength": 320},
                    "snippet": {"type": "string", "maxLength": 4000},
                    "message_id": {"type": "string", "maxLength": 255},
                    "priority": {
                        "type": "string",
                        "enum": ["low", "medium", "high", "urgent"],
                    },
                },
                "required": ["operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "workspace_personas",
            "description": (
                "List, create, activate, or run custom AverQel Personas and reusable Playbooks/Skills."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": ["list", "create", "activate", "run_playbook"],
                    },
                    "persona_id": {"type": "string", "maxLength": 120},
                    "kind": {"type": "string", "enum": ["persona", "playbook"]},
                    "name": {"type": "string", "maxLength": 120},
                    "description": {"type": "string", "maxLength": 500},
                    "system_instructions": {"type": "string", "maxLength": 8000},
                    "steps": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 25,
                    },
                },
                "required": ["operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "workspace_pins",
            "description": (
                "List, create, or remove Pinned Messages & Bookmarks across DeepSpace, Grounded Query, and Aevora."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {"type": "string", "enum": ["list", "pin", "unpin"]},
                    "pin_id": {"type": "string", "maxLength": 120},
                    "title": {"type": "string", "maxLength": 240},
                    "excerpt": {"type": "string", "maxLength": 12000},
                    "surface": {
                        "type": "string",
                        "enum": ["deepspace", "query", "aevora", "all"],
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 20,
                    },
                    "search": {"type": "string", "maxLength": 200},
                },
                "required": ["operation"],
            },
        },
    },
]

WORKSPACE_TOOL_NAMES = frozenset(
    item["function"]["name"] for item in WORKSPACE_TOOL_DEFINITIONS
)


def _parse_due(raw: str | None) -> datetime | None:
    if not raw or not str(raw).strip():
        return None
    return datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))


async def execute_workspace_tool(
    *,
    db: Session,
    auth: AuthContext,
    tool_name: str,
    arguments: dict[str, Any],
    source_surface: str = "deepspace",
) -> dict[str, Any]:
    """Execute any AverQel workspace tool with strict tenant/user scoping."""
    ws = WorkspaceService(db, auth.tenant_id, auth.user_id)

    if tool_name == "workspace_todos":
        op = str(arguments.get("operation") or "list").strip().lower()
        if op == "list":
            return ws.list_todos(
                status=arguments.get("status"),
                priority=arguments.get("priority"),
                project=arguments.get("project"),
                search=arguments.get("search"),
            )
        if op == "create":
            title = str(arguments.get("title") or "").strip()
            if not title:
                raise ValueError("workspace_todos(create) requires title.")
            return ws.create_todo(
                WorkspaceTodoCreate(
                    title=title,
                    description=arguments.get("description"),
                    status=arguments.get("status") or "pending",
                    priority=arguments.get("priority") or "medium",
                    due_at=_parse_due(arguments.get("due_at")),
                    project=arguments.get("project"),
                    tags=list(arguments.get("tags") or []),
                    source="aevora" if source_surface == "aevora" else "deepspace",
                )
            )
        if op == "update":
            todo_id = str(arguments.get("todo_id") or "").strip()
            if not todo_id:
                raise ValueError("workspace_todos(update) requires todo_id.")
            patch_kwargs: dict[str, Any] = {}
            for key in (
                "title",
                "description",
                "status",
                "priority",
                "project",
                "tags",
            ):
                if key in arguments and arguments[key] is not None:
                    patch_kwargs[key] = arguments[key]
            if "due_at" in arguments:
                patch_kwargs["due_at"] = _parse_due(arguments.get("due_at"))
            return ws.update_todo(todo_id, WorkspaceTodoUpdate(**patch_kwargs))
        if op == "complete":
            todo_id = str(arguments.get("todo_id") or "").strip()
            if not todo_id:
                raise ValueError("workspace_todos(complete) requires todo_id.")
            return ws.update_todo(todo_id, WorkspaceTodoUpdate(status="completed"))
        if op == "delete":
            todo_id = str(arguments.get("todo_id") or "").strip()
            if not todo_id:
                raise ValueError("workspace_todos(delete) requires todo_id.")
            return ws.delete_todo(todo_id)
        raise ValueError(f"Unsupported workspace_todos operation: {op}")

    if tool_name == "workspace_briefing":
        return await build_live_daily_briefing(db, auth)

    if tool_name == "workspace_memory":
        op = str(arguments.get("operation") or "list").strip().lower()
        mem = MemoryService(db, get_settings())
        t_id = str(auth.tenant_id)
        u_id = str(auth.user_id)
        if op == "list":
            items = await mem.list_all_memories(tenant_id=t_id, user_id=u_id)
            return {"items": items[:50]}
        if op == "search":
            query = str(arguments.get("query") or "").strip()
            items = await mem.search_memories(
                tenant_id=t_id, user_id=u_id, query=query, limit=20
            )
            return {"items": items}
        if op == "remember":
            key = str(arguments.get("key") or "").strip()
            value = str(arguments.get("value") or "").strip()
            if not key or not value:
                raise ValueError("workspace_memory(remember) requires key and value.")
            mem_id = await mem.store_fact(
                tenant_id=t_id,
                user_id=u_id,
                key=key,
                value=value,
                scope=arguments.get("scope") or "user",
                tags=list(arguments.get("tags") or []),
                importance_score=arguments.get("importance_score") or 0.7,
                source=source_surface,
            )
            return {"saved": True, "id": mem_id, "key": key, "value": value}
        if op == "update":
            memory_id = str(arguments.get("memory_id") or "").strip()
            value = str(arguments.get("value") or "").strip()
            if not memory_id or not value:
                raise ValueError(
                    "workspace_memory(update) requires memory_id and value."
                )
            updated = await mem.update_memory(
                tenant_id=t_id,
                user_id=u_id,
                memory_id=memory_id,
                value=value,
                tags=arguments.get("tags"),
                importance_score=arguments.get("importance_score"),
            )
            if updated is None:
                raise ValueError("Memory item not found.")
            return updated
        if op == "forget":
            key = str(arguments.get("key") or "").strip()
            memory_id = str(arguments.get("memory_id") or "").strip()
            if not key and memory_id:
                existing = await mem.get_memory(
                    tenant_id=t_id, user_id=u_id, memory_id=memory_id
                )
                if existing:
                    key = existing["key"]
            if not key:
                raise ValueError("workspace_memory(forget) requires key or memory_id.")
            deleted = await mem.forget_memory(tenant_id=t_id, user_id=u_id, key=key)
            return {"deleted": deleted, "key": key}
        raise ValueError(f"Unsupported workspace_memory operation: {op}")

    if tool_name == "workspace_inbox_calendar":
        op = str(arguments.get("operation") or "list_emails").strip().lower()
        svc = InboxCalendarService(db, auth)
        limit = int(arguments.get("limit") or 15)
        if op == "list_emails":
            return await svc.list_inbox(limit=limit)
        if op == "draft_email":
            return await svc.create_draft(
                EmailDraftRequest(
                    to=str(arguments.get("to") or ""),
                    subject=str(arguments.get("subject") or ""),
                    body=str(arguments.get("body") or ""),
                )
            )
        if op == "list_events":
            return await svc.list_calendar_events(limit=limit)
        if op == "email_to_todo":
            return svc.convert_email_to_todo(
                EmailToTodoRequest(
                    subject=str(arguments.get("subject") or "Email follow-up"),
                    sender=arguments.get("sender"),
                    snippet=arguments.get("snippet"),
                    message_id=arguments.get("message_id"),
                    priority=arguments.get("priority") or "medium",
                )
            )
        raise ValueError(f"Unsupported workspace_inbox_calendar operation: {op}")

    if tool_name == "workspace_personas":
        op = str(arguments.get("operation") or "list").strip().lower()
        if op == "list":
            return ws.list_personas(kind=arguments.get("kind"), include_builtin=True)
        if op == "create":
            return ws.create_persona(
                WorkspacePersonaCreate(
                    kind=arguments.get("kind") or "persona",
                    name=str(arguments.get("name") or "Custom Persona"),
                    description=arguments.get("description"),
                    system_instructions=str(arguments.get("system_instructions") or ""),
                    steps=list(arguments.get("steps") or []),
                )
            )
        if op in {"activate", "run_playbook"}:
            persona_id = str(arguments.get("persona_id") or "").strip()
            if not persona_id:
                raise ValueError("workspace_personas requires persona_id.")
            activated = ws.activate_persona(persona_id)
            if op == "run_playbook":
                steps = list(activated.get("steps") or [])
                return {
                    **activated,
                    "playbook_execution": {
                        "status": "ready_to_execute",
                        "persona_id": activated.get("id"),
                        "name": activated.get("name"),
                        "kind": activated.get("kind"),
                        "system_instructions": activated.get("system_instructions")
                        or "",
                        "steps": steps,
                        "execution_directive": (
                            "Playbook activated. Execute each step in `steps` sequentially "
                            "using available workspace and MCP tools, and report the results."
                        ),
                    },
                }
            return activated
        raise ValueError(f"Unsupported workspace_personas operation: {op}")

    if tool_name == "workspace_pins":
        op = str(arguments.get("operation") or "list").strip().lower()
        if op == "list":
            return ws.list_pins(
                surface=arguments.get("surface"), search=arguments.get("search")
            )
        if op == "pin":
            title = str(arguments.get("title") or "Pinned Note").strip()
            excerpt = str(arguments.get("excerpt") or "").strip()
            if not excerpt:
                raise ValueError("workspace_pins(pin) requires excerpt.")
            return ws.create_pin(
                WorkspacePinCreate(
                    source_surface=(
                        "aevora"
                        if source_surface == "aevora"
                        else (
                            "query"
                            if arguments.get("surface") == "query"
                            else "deepspace"
                        )
                    ),
                    title=title,
                    excerpt=excerpt,
                    tags=list(arguments.get("tags") or []),
                )
            )
        if op == "unpin":
            pin_id = str(arguments.get("pin_id") or "").strip()
            if not pin_id:
                raise ValueError("workspace_pins(unpin) requires pin_id.")
            return ws.delete_pin(pin_id)
        raise ValueError(f"Unsupported workspace_pins operation: {op}")

    raise ValueError(f"Unknown workspace tool: {tool_name}")
