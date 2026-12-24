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
                "Generate the user's Proactive Daily Briefing and manage its automatic schedule. "
                "Without an operation, returns the live briefing (overdue/due-today todos, unread "
                "notifications, active schedules, recent pins, connected mail/calendar status). "
                "With an operation, manages the daily briefing schedule: get_schedule, create_schedule, "
                "pause_schedule, resume_schedule, delete_schedule, or update_interval. "
                "Reply drafts are drafts only — never sends."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": [
                            "get_briefing",
                            "get_schedule",
                            "create_schedule",
                            "pause_schedule",
                            "resume_schedule",
                            "delete_schedule",
                            "update_interval",
                        ],
                        "description": (
                            "Operation to perform. Defaults to get_briefing (returns the live briefing). "
                            "Schedule operations manage the automatic daily briefing schedule."
                        ),
                    },
                    "name": {
                        "type": "string",
                        "maxLength": 160,
                        "description": "Schedule name (for create_schedule / update_interval).",
                    },
                    "interval_minutes": {
                        "type": "integer",
                        "minimum": 60,
                        "maximum": 43_200,
                        "description": "Repeat interval in minutes (default 1440 = daily).",
                    },
                },
                "required": [],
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
    {
        "type": "function",
        "function": {
            "name": "workspace_automations",
            "description": (
                "Draft, create, list, inspect, pause, resume, delete, and confirm AverQel "
                "time-based or event-triggered automations (/dashboard/automations). "
                "Use operation='draft' with natural_language to turn plain English into a draft. "
                "External event triggers created with operation='create' ALWAYS start in "
                "'pending_confirmation' and never run until explicitly confirmed. Ask the user "
                "to confirm before calling operation='confirm' with user_confirmed=true."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": [
                            "list",
                            "get",
                            "draft",
                            "create",
                            "confirm",
                            "pause",
                            "resume",
                            "delete",
                            "runs",
                        ],
                    },
                    "automation_id": {"type": "string", "maxLength": 120},
                    "natural_language": {"type": "string", "maxLength": 2000},
                    "name": {"type": "string", "maxLength": 160},
                    "description": {"type": "string", "maxLength": 2000},
                    "trigger_kind": {"type": "string", "enum": ["time", "event"]},
                    "cadence": {
                        "type": "string",
                        "enum": ["interval", "hourly", "daily", "weekly"],
                    },
                    "interval_seconds": {"type": "integer", "minimum": 60, "maximum": 2678400},
                    "timezone": {"type": "string", "maxLength": 64},
                    "run_time": {"type": "string", "maxLength": 8},
                    "weekday": {"type": "integer", "minimum": 0, "maximum": 6},
                    "target_product": {
                        "type": "string",
                        "enum": ["query", "deepspace", "aevora"],
                    },
                    "target_prompt": {"type": "string", "maxLength": 20000},
                    "target_conversation_id": {"type": "string", "maxLength": 120},
                    "trigger_slug": {"type": "string", "maxLength": 256},
                    "connected_account_id": {"type": "string", "maxLength": 256},
                    "event_filter": {"type": "object"},
                    "trigger_config": {"type": "object"},
                    "user_confirmed": {"type": "boolean"},
                },
                "required": ["operation"],
            },
        },
    },
]

WORKSPACE_TOOL_NAMES = frozenset(item["function"]["name"] for item in WORKSPACE_TOOL_DEFINITIONS)


def _parse_due(raw: str | None) -> datetime | None:
    if not raw or not str(raw).strip():
        return None
    return datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))


def _require_briefing_schedule(schedule: dict[str, Any] | None, operation: str) -> dict[str, Any]:
    if schedule is None:
        raise ValueError(f"No daily briefing schedule exists; create one before {operation}.")
    return schedule


async def execute_workspace_tool(
    *,
    db: Session,
    auth: AuthContext,
    tool_name: str,
    arguments: dict[str, Any],
    source_surface: str = "deepspace",
) -> dict[str, Any] | None:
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
        op = str(arguments.get("operation") or "get_briefing").strip().lower()
        if op == "get_briefing":
            return await build_live_daily_briefing(db, auth)
        if op == "get_schedule":
            return ws.get_briefing_schedule()
        if op == "create_schedule":
            name = arguments.get("name")
            interval = arguments.get("interval_minutes")
            return _require_briefing_schedule(
                ws.ensure_briefing_schedule(
                    name=name,
                    interval_minutes=int(interval) if interval is not None else None,
                ),
                "creating it",
            )
        if op == "pause_schedule":
            return _require_briefing_schedule(
                ws.update_briefing_schedule(status="paused"), "pausing it"
            )
        if op == "resume_schedule":
            return _require_briefing_schedule(
                ws.update_briefing_schedule(status="active"), "resuming it"
            )
        if op == "update_interval":
            interval = arguments.get("interval_minutes")
            if interval is None:
                raise ValueError("workspace_briefing(update_interval) requires interval_minutes.")
            return _require_briefing_schedule(
                ws.update_briefing_schedule(interval_minutes=int(interval)),
                "changing its interval",
            )
        if op == "delete_schedule":
            deleted = ws.delete_briefing_schedule()
            return {"deleted": deleted}
        raise ValueError(f"Unsupported workspace_briefing operation: {op}")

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
            items = await mem.search_memories(tenant_id=t_id, user_id=u_id, query=query, limit=20)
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
                raise ValueError("workspace_memory(update) requires memory_id and value.")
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
                existing = await mem.get_memory(tenant_id=t_id, user_id=u_id, memory_id=memory_id)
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
                        "system_instructions": activated.get("system_instructions") or "",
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
            return ws.list_pins(surface=arguments.get("surface"), search=arguments.get("search"))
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
                        else ("query" if arguments.get("surface") == "query" else "deepspace")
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

    if tool_name == "workspace_automations":
        import uuid as _uuid

        from app.automations.schemas import AutomationCreate
        from app.automations.services.drafter import draft_automation_with_optional_llm
        from app.automations.services.service import AutomationService

        op = str(arguments.get("operation") or "list").strip().lower()
        automation_svc = AutomationService(db, get_settings())

        if op == "list":
            automation_items = automation_svc.list_automations(auth=auth)
            return {"items": [item.serialize() for item in automation_items[:50]]}

        if op == "get":
            raw_id = str(arguments.get("automation_id") or "").strip()
            if not raw_id:
                raise ValueError("workspace_automations(get) requires automation_id.")
            return automation_svc.get_automation(
                auth=auth, automation_id=_uuid.UUID(raw_id)
            ).serialize()

        if op == "draft":
            text = str(
                arguments.get("natural_language") or arguments.get("target_prompt") or ""
            ).strip()
            if not text:
                raise ValueError("workspace_automations(draft) requires natural_language.")
            catalog_items: list[dict[str, Any]] = []
            account_items: list[dict[str, Any]] = []
            try:
                catalog_items = list(
                    automation_svc.composio.list_trigger_types(
                        tenant_id=auth.tenant_id, user_id=auth.user_id, limit=100
                    ).get("items")
                    or []
                )
            except Exception:  # noqa: BLE001 - draft still works without Composio
                catalog_items = []
            try:
                account_items = list(
                    automation_svc.composio.list_connected_accounts(
                        tenant_id=auth.tenant_id, user_id=auth.user_id, limit=100
                    ).get("items")
                    or []
                )
            except Exception:  # noqa: BLE001 - draft still works without Composio
                account_items = []
            return draft_automation_with_optional_llm(
                text,
                timezone=str(arguments.get("timezone") or "UTC"),
                trigger_catalog=catalog_items,
                connected_accounts=account_items,
                db=db,
                settings=get_settings(),
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
            )

        if op == "create":
            raw_target_conv = arguments.get("target_conversation_id")
            parsed_target_conv = (
                _uuid.UUID(str(raw_target_conv).strip()) if raw_target_conv else None
            )
            trigger_kind = str(arguments.get("trigger_kind") or "time").strip().lower()
            target_product = str(arguments.get("target_product") or "query").strip().lower()
            name = str(arguments.get("name") or "").strip()
            target_prompt = str(arguments.get("target_prompt") or "").strip()
            if not name or not target_prompt:
                raise ValueError("workspace_automations(create) requires name and target_prompt.")
            payload = AutomationCreate(
                name=name,
                description=arguments.get("description"),
                trigger_kind=trigger_kind,
                cadence=arguments.get("cadence"),
                interval_seconds=arguments.get("interval_seconds"),
                timezone=arguments.get("timezone") or "UTC",
                run_time=arguments.get("run_time"),
                weekday=arguments.get("weekday"),
                target_product=target_product,
                target_prompt=target_prompt,
                target_conversation_id=parsed_target_conv,
                trigger_slug=arguments.get("trigger_slug"),
                connected_account_id=arguments.get("connected_account_id"),
                event_filter=arguments.get("event_filter"),
                trigger_config=arguments.get("trigger_config"),
            )
            created = automation_svc.create_automation(auth=auth, payload=payload)
            serialized = created.serialize()
            if created.trigger_kind == "event":
                return {
                    **serialized,
                    "confirmation_required": True,
                    "confirmation_prompt": (
                        f"Draft event automation '{created.name}' was saved in "
                        "'pending_confirmation'. Confirm to enable this trigger?"
                    ),
                }
            return {**serialized, "confirmation_required": False}

        if op == "confirm":
            raw_id = str(arguments.get("automation_id") or "").strip()
            if not raw_id:
                raise ValueError("workspace_automations(confirm) requires automation_id.")
            if arguments.get("user_confirmed") is not True:
                raise ValueError(
                    "Confirming an external event trigger requires explicit user "
                    "confirmation (user_confirmed=true). Ask the user first."
                )
            confirmed = automation_svc.confirm_automation(
                auth=auth, automation_id=_uuid.UUID(raw_id)
            )
            return confirmed.serialize()

        if op in {"pause", "resume"}:
            raw_id = str(arguments.get("automation_id") or "").strip()
            if not raw_id:
                raise ValueError(f"workspace_automations({op}) requires automation_id.")
            automation_update = automation_svc.pause_resume_automation(
                auth=auth,
                automation_id=_uuid.UUID(raw_id),
                status="paused" if op == "pause" else "active",
            )
            return automation_update.serialize()

        if op == "delete":
            raw_id = str(arguments.get("automation_id") or "").strip()
            if not raw_id:
                raise ValueError("workspace_automations(delete) requires automation_id.")
            automation_svc.delete_automation(auth=auth, automation_id=_uuid.UUID(raw_id))
            return {"deleted": True, "automation_id": raw_id}

        if op == "runs":
            raw_id = str(arguments.get("automation_id") or "").strip()
            if not raw_id:
                raise ValueError("workspace_automations(runs) requires automation_id.")
            parsed_id = _uuid.UUID(raw_id)
            automation_svc.get_automation(auth=auth, automation_id=parsed_id)
            runs = automation_svc.list_runs(auth=auth, automation_id=parsed_id, limit=25)
            return {"items": [r.serialize() for r in runs]}

        raise ValueError(f"Unsupported workspace_automations operation: {op}")

    raise ValueError(f"Unknown workspace tool: {tool_name}")
