"""Tenant- and user-scoped services for AverQel workspace features."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.deepspace.models.schedules.schedule import DeepSpaceSchedule
from app.notifications.models.user_notification import UserNotification
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.schemas import (
    WorkspacePersonaCreate,
    WorkspacePersonaUpdate,
    WorkspacePinCreate,
    WorkspaceTodoCreate,
    WorkspaceTodoUpdate,
)
from app.workspace.services.connected_sources import connected_mail_calendar_names

logger = logging.getLogger(__name__)

BUILTIN_PERSONA_PRESETS: list[dict[str, Any]] = [
    {
        "id": "preset-executive-assistant",
        "kind": "persona",
        "name": "Executive Assistant",
        "description": "Concise, action-oriented partner for daily triage, scheduling, and follow-ups.",
        "system_instructions": (
            "Respond concisely with clear priorities, owners, deadlines, and next actions. "
            "Surface overdue tasks and scheduling conflicts proactively."
        ),
        "steps": [],
        "default_mode": "both",
        "is_builtin": True,
    },
    {
        "id": "preset-deep-researcher",
        "kind": "persona",
        "name": "Deep Researcher",
        "description": "Thorough, citation-first analyst for technical papers, benchmarks, and synthesis.",
        "system_instructions": (
            "Provide structured, evidence-backed analysis with clear assumptions, comparisons, "
            "and verifiable citations. Highlight gaps and counterarguments."
        ),
        "steps": [],
        "default_mode": "deepspace",
        "is_builtin": True,
    },
    {
        "id": "preset-code-reviewer",
        "kind": "persona",
        "name": "Senior Code Reviewer",
        "description": "Critical engineering reviewer focused on correctness, security, and maintainability.",
        "system_instructions": (
            "Review code and architecture critically: check edge cases, auth/tenant boundaries, "
            "performance, and test coverage before suggesting clean, minimal fixes."
        ),
        "steps": [],
        "default_mode": "deepspace",
        "is_builtin": True,
    },
    {
        "id": "preset-morning-triage",
        "kind": "playbook",
        "name": "Morning Triage Playbook",
        "description": "Review daily briefing, prioritize top 3 tasks, and draft urgent replies.",
        "system_instructions": (
            "Run the Morning Triage sequence: summarize overdue and due-today tasks, highlight "
            "unread notifications or emails, and propose a focused top-3 action plan."
        ),
        "steps": [
            "Fetch daily briefing and pending high-priority todos",
            "Check connected inbox & calendar for urgent items today",
            "Produce a prioritized top-3 plan with ```todo checklist",
        ],
        "default_mode": "both",
        "is_builtin": True,
    },
]


def _parse_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _todo_to_dict(todo: WorkspaceTodo) -> dict[str, Any]:
    return {
        "id": str(todo.id),
        "title": todo.title,
        "description": todo.description,
        "status": todo.status,
        "priority": todo.priority,
        "due_at": todo.due_at.isoformat() if todo.due_at else None,
        "project": todo.project,
        "tags": list(todo.tags_json or []),
        "subtasks": list(todo.subtasks_json or []),
        "source": todo.source,
        "source_ref": todo.source_ref,
        "completed_at": todo.completed_at.isoformat() if todo.completed_at else None,
        "created_at": todo.created_at.isoformat() if todo.created_at else None,
        "updated_at": todo.updated_at.isoformat() if todo.updated_at else None,
    }


def _persona_to_dict(persona: WorkspacePersona) -> dict[str, Any]:
    return {
        "id": str(persona.id),
        "kind": persona.kind,
        "name": persona.name,
        "description": persona.description,
        "system_instructions": persona.system_instructions,
        "steps": list(persona.steps_json or []),
        "default_mode": persona.default_mode,
        "is_active": bool(persona.is_active),
        "is_builtin": False,
        "created_at": persona.created_at.isoformat() if persona.created_at else None,
        "updated_at": persona.updated_at.isoformat() if persona.updated_at else None,
    }


def _pin_to_dict(pin: WorkspacePin) -> dict[str, Any]:
    return {
        "id": str(pin.id),
        "source_surface": pin.source_surface,
        "conversation_id": pin.conversation_id,
        "message_id": pin.message_id,
        "title": pin.title,
        "excerpt": pin.excerpt,
        "tags": list(pin.tags_json or []),
        "metadata": dict(pin.metadata_json or {}),
        "created_at": pin.created_at.isoformat() if pin.created_at else None,
    }


class WorkspaceService:
    """Service layer for persistent todos, briefing, personas/playbooks, pins, and inbox/calendar."""

    def __init__(self, db: Session, tenant_id: Any, user_id: Any):
        self.db = db
        self.tenant_id = str(tenant_id)
        self.user_id = str(user_id)

    # ------------------------------------------------------------------
    # Persistent Todos
    # ------------------------------------------------------------------
    def list_todos(
        self,
        *,
        status: str | None = None,
        priority: str | None = None,
        project: str | None = None,
        search: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        stmt = select(WorkspaceTodo).where(
            WorkspaceTodo.tenant_id == self.tenant_id,
            WorkspaceTodo.user_id == self.user_id,
        )
        if status and status != "all":
            stmt = stmt.where(WorkspaceTodo.status == status)
        if priority and priority != "all":
            stmt = stmt.where(WorkspaceTodo.priority == priority)
        if project:
            stmt = stmt.where(WorkspaceTodo.project == project)
        rows = list(
            self.db.execute(
                stmt.order_by(WorkspaceTodo.created_at.desc()).limit(max(1, min(limit, 250)))
            ).scalars()
        )
        if search:
            needle = search.strip().lower()
            rows = [
                row
                for row in rows
                if needle in (row.title or "").lower()
                or needle in (row.description or "").lower()
                or needle in (row.project or "").lower()
            ]
        items = [_todo_to_dict(row) for row in rows]
        counts = {
            "total": len(items),
            "pending": sum(1 for r in items if r["status"] == "pending"),
            "in_progress": sum(1 for r in items if r["status"] == "in_progress"),
            "completed": sum(1 for r in items if r["status"] == "completed"),
        }
        return {"items": items, "counts": counts}

    def create_todo(self, payload: WorkspaceTodoCreate) -> dict[str, Any]:
        completed_at = datetime.now(UTC) if payload.status == "completed" else None
        todo = WorkspaceTodo(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            title=payload.title.strip(),
            description=payload.description.strip() if payload.description else None,
            status=payload.status,
            priority=payload.priority,
            due_at=payload.due_at,
            project=payload.project.strip() if payload.project else None,
            tags_json=[t.strip() for t in payload.tags if t.strip()],
            subtasks_json=[s.model_dump() for s in payload.subtasks],
            source=payload.source,
            source_ref=payload.source_ref,
            completed_at=completed_at,
        )
        self.db.add(todo)
        self.db.commit()
        self.db.refresh(todo)
        return _todo_to_dict(todo)

    def _get_owned_todo(self, todo_id: str) -> WorkspaceTodo:
        todo = self.db.execute(
            select(WorkspaceTodo).where(
                WorkspaceTodo.id == str(todo_id),
                WorkspaceTodo.tenant_id == self.tenant_id,
                WorkspaceTodo.user_id == self.user_id,
            )
        ).scalar_one_or_none()
        if todo is None:
            raise ApiError(code="NOT_FOUND", message="Workspace todo not found", status_code=404)
        return todo

    def update_todo(self, todo_id: str, payload: WorkspaceTodoUpdate) -> dict[str, Any]:
        todo = self._get_owned_todo(todo_id)
        data = payload.model_dump(exclude_unset=True)
        if "title" in data and data["title"] is not None:
            todo.title = data["title"].strip()
        if "description" in data:
            todo.description = data["description"].strip() if data["description"] else None
        if "priority" in data and data["priority"] is not None:
            todo.priority = data["priority"]
        if "due_at" in data:
            todo.due_at = data["due_at"]
        if "project" in data:
            todo.project = data["project"].strip() if data["project"] else None
        if "tags" in data and data["tags"] is not None:
            todo.tags_json = [t.strip() for t in data["tags"] if t.strip()]
        if "subtasks" in data and data["subtasks"] is not None:
            todo.subtasks_json = [
                s.model_dump() if hasattr(s, "model_dump") else dict(s) for s in data["subtasks"]
            ]
        if "status" in data and data["status"] is not None:
            todo.status = data["status"]
            todo.completed_at = datetime.now(UTC) if data["status"] == "completed" else None
        todo.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(todo)
        return _todo_to_dict(todo)

    def delete_todo(self, todo_id: str) -> dict[str, Any]:
        todo = self._get_owned_todo(todo_id)
        self.db.delete(todo)
        self.db.commit()
        return {"deleted": True, "id": str(todo_id)}

    # ------------------------------------------------------------------
    # Personas & Playbooks
    # ------------------------------------------------------------------
    def list_personas(
        self, *, kind: str | None = None, include_builtin: bool = True
    ) -> dict[str, Any]:
        stmt = select(WorkspacePersona).where(
            WorkspacePersona.tenant_id == self.tenant_id,
            WorkspacePersona.user_id == self.user_id,
        )
        if kind in {"persona", "playbook"}:
            stmt = stmt.where(WorkspacePersona.kind == kind)
        rows = list(self.db.execute(stmt.order_by(WorkspacePersona.created_at.desc())).scalars())
        items = [_persona_to_dict(row) for row in rows]
        if include_builtin:
            builtins = [
                preset
                for preset in BUILTIN_PERSONA_PRESETS
                if kind not in {"persona", "playbook"} or preset["kind"] == kind
            ]
            items.extend(builtins)
        active = next((item for item in items if item.get("is_active")), None)
        return {"items": items, "active_persona": active}

    def get_active_persona(self) -> dict[str, Any] | None:
        row = self.db.execute(
            select(WorkspacePersona).where(
                WorkspacePersona.tenant_id == self.tenant_id,
                WorkspacePersona.user_id == self.user_id,
                WorkspacePersona.kind == "persona",
                WorkspacePersona.is_active.is_(True),
            )
        ).scalar_one_or_none()
        return _persona_to_dict(row) if row is not None else None

    def create_persona(self, payload: WorkspacePersonaCreate) -> dict[str, Any]:
        if payload.is_active and payload.kind == "persona":
            self._deactivate_all_personas()
        row = WorkspacePersona(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            kind=payload.kind,
            name=payload.name.strip(),
            description=payload.description.strip() if payload.description else None,
            system_instructions=payload.system_instructions.strip(),
            steps_json=[s.strip() for s in payload.steps if s.strip()],
            default_mode=payload.default_mode,
            is_active=bool(payload.is_active),
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return _persona_to_dict(row)

    def _deactivate_all_personas(self) -> None:
        existing = list(
            self.db.execute(
                select(WorkspacePersona).where(
                    WorkspacePersona.tenant_id == self.tenant_id,
                    WorkspacePersona.user_id == self.user_id,
                    WorkspacePersona.kind == "persona",
                    WorkspacePersona.is_active.is_(True),
                )
            ).scalars()
        )
        for item in existing:
            item.is_active = False

    def _get_owned_persona(self, persona_id: str) -> WorkspacePersona:
        row = self.db.execute(
            select(WorkspacePersona).where(
                WorkspacePersona.id == str(persona_id),
                WorkspacePersona.tenant_id == self.tenant_id,
                WorkspacePersona.user_id == self.user_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ApiError(
                code="NOT_FOUND", message="Persona or playbook not found", status_code=404
            )
        return row

    def update_persona(self, persona_id: str, payload: WorkspacePersonaUpdate) -> dict[str, Any]:
        row = self._get_owned_persona(persona_id)
        data = payload.model_dump(exclude_unset=True)
        if "name" in data and data["name"] is not None:
            row.name = data["name"].strip()
        if "description" in data:
            row.description = data["description"].strip() if data["description"] else None
        if "system_instructions" in data and data["system_instructions"] is not None:
            row.system_instructions = data["system_instructions"].strip()
        if "steps" in data and data["steps"] is not None:
            row.steps_json = [s.strip() for s in data["steps"] if s.strip()]
        if "default_mode" in data and data["default_mode"] is not None:
            row.default_mode = data["default_mode"]
        if "is_active" in data and data["is_active"] is not None:
            if data["is_active"] and row.kind == "persona":
                self._deactivate_all_personas()
            row.is_active = bool(data["is_active"])
        row.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(row)
        return _persona_to_dict(row)

    def activate_persona(self, persona_id: str) -> dict[str, Any]:
        preset = next((p for p in BUILTIN_PERSONA_PRESETS if p["id"] == persona_id), None)
        if preset is not None:
            # Materialize builtin preset into a user-owned persona/playbook and activate it
            return self.create_persona(
                WorkspacePersonaCreate(
                    kind=preset["kind"],
                    name=preset["name"],
                    description=preset["description"],
                    system_instructions=preset["system_instructions"],
                    steps=list(preset.get("steps") or []),
                    default_mode=preset["default_mode"],
                    is_active=True,
                )
            )
        row = self._get_owned_persona(persona_id)
        if row.kind == "persona":
            self._deactivate_all_personas()
        row.is_active = True
        row.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(row)
        return _persona_to_dict(row)

    def delete_persona(self, persona_id: str) -> dict[str, Any]:
        row = self._get_owned_persona(persona_id)
        self.db.delete(row)
        self.db.commit()
        return {"deleted": True, "id": str(persona_id)}

    # ------------------------------------------------------------------
    # Pinned Messages & Bookmarks
    # ------------------------------------------------------------------
    def list_pins(
        self, *, surface: str | None = None, search: str | None = None, limit: int = 100
    ) -> dict[str, Any]:
        stmt = select(WorkspacePin).where(
            WorkspacePin.tenant_id == self.tenant_id,
            WorkspacePin.user_id == self.user_id,
        )
        if surface and surface != "all":
            stmt = stmt.where(WorkspacePin.source_surface == surface)
        rows = list(
            self.db.execute(
                stmt.order_by(desc(WorkspacePin.created_at)).limit(max(1, min(limit, 250)))
            ).scalars()
        )
        if search:
            needle = search.strip().lower()
            rows = [
                r
                for r in rows
                if needle in (r.title or "").lower() or needle in (r.excerpt or "").lower()
            ]
        return {"items": [_pin_to_dict(r) for r in rows]}

    def create_pin(self, payload: WorkspacePinCreate) -> dict[str, Any]:
        pin = WorkspacePin(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            source_surface=payload.source_surface,
            conversation_id=payload.conversation_id,
            message_id=payload.message_id,
            title=payload.title.strip(),
            excerpt=payload.excerpt.strip(),
            tags_json=[t.strip() for t in payload.tags if t.strip()],
            metadata_json=dict(payload.metadata or {}),
        )
        self.db.add(pin)
        self.db.commit()
        self.db.refresh(pin)
        return _pin_to_dict(pin)

    def delete_pin(self, pin_id: str) -> dict[str, Any]:
        pin = self.db.execute(
            select(WorkspacePin).where(
                WorkspacePin.id == str(pin_id),
                WorkspacePin.tenant_id == self.tenant_id,
                WorkspacePin.user_id == self.user_id,
            )
        ).scalar_one_or_none()
        if pin is None:
            raise ApiError(code="NOT_FOUND", message="Pinned item not found", status_code=404)
        self.db.delete(pin)
        self.db.commit()
        return {"deleted": True, "id": str(pin_id)}

    # ------------------------------------------------------------------
    # Proactive Daily Briefing
    # ------------------------------------------------------------------
    def build_daily_briefing(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        end_of_today = now + timedelta(hours=24)

        todos = self.list_todos(status="all", limit=100)["items"]
        open_todos = [t for t in todos if t["status"] in {"pending", "in_progress"}]
        overdue_todos: list[dict[str, Any]] = []
        due_today_todos: list[dict[str, Any]] = []
        for item in open_todos:
            due_raw = item.get("due_at")
            if not due_raw:
                continue
            try:
                due_dt = datetime.fromisoformat(due_raw.replace("Z", "+00:00"))
                if due_dt.tzinfo is None:
                    due_dt = due_dt.replace(tzinfo=UTC)
                if due_dt < now:
                    overdue_todos.append(item)
                elif due_dt <= end_of_today:
                    due_today_todos.append(item)
            except ValueError:
                continue

        unread_notifications: list[dict[str, Any]] = []
        active_schedules: list[dict[str, Any]] = []
        connected_mail_calendar: list[str] = []
        raw_unread_count = 0

        t_uuid = _parse_uuid(self.tenant_id)
        u_uuid = _parse_uuid(self.user_id)
        if t_uuid is not None and u_uuid is not None:
            try:
                notif_rows = list(
                    self.db.execute(
                        select(UserNotification)
                        .where(
                            UserNotification.tenant_id == t_uuid,
                            UserNotification.recipient_user_id == u_uuid,
                            UserNotification.read_at.is_(None),
                            UserNotification.dismissed_at.is_(None),
                        )
                        .order_by(UserNotification.created_at.desc())
                        .limit(10)
                    ).scalars()
                )
                raw_unread_count = len(notif_rows)
                grouped_notifs: dict[tuple[str, str], dict[str, Any]] = {}
                for n in notif_rows:
                    key = (n.title, n.message)
                    if key not in grouped_notifs:
                        grouped_notifs[key] = {
                            "id": str(n.id),
                            "title": n.title,
                            "message": n.message,
                            "event_domain": n.event_domain,
                            "count": 1,
                            "created_at": n.created_at.isoformat() if n.created_at else None,
                        }
                    else:
                        grouped_notifs[key]["count"] += 1
                unread_notifications = list(grouped_notifs.values())
            except Exception:  # noqa: BLE001
                raw_unread_count = 0
                logger.debug("Briefing notification lookup skipped", exc_info=True)

            try:
                sched_rows = list(
                    self.db.execute(
                        select(DeepSpaceSchedule)
                        .where(
                            DeepSpaceSchedule.tenant_id == t_uuid,
                            DeepSpaceSchedule.user_id == u_uuid,
                            DeepSpaceSchedule.status == "active",
                        )
                        .order_by(DeepSpaceSchedule.next_run_at.asc())
                        .limit(10)
                    ).scalars()
                )
                active_schedules = [
                    {
                        "id": str(s.id),
                        "name": s.name,
                        "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
                    }
                    for s in sched_rows
                ]
            except Exception:  # noqa: BLE001
                logger.debug("Briefing schedule lookup skipped", exc_info=True)

            try:
                connected_mail_calendar = connected_mail_calendar_names(
                    self.db,
                    tenant_id=t_uuid,
                    user_id=u_uuid,
                )
            except Exception:  # noqa: BLE001
                logger.debug("Briefing MCP connection lookup skipped", exc_info=True)

        pins = self.list_pins(limit=5)["items"]
        active_persona = self.get_active_persona()

        unread_count = raw_unread_count
        summary_lines = [
            f"You have {len(open_todos)} open tasks ({len(overdue_todos)} overdue, {len(due_today_todos)} due in 24h).",
            f"{unread_count} unread notifications and {len(active_schedules)} active scheduled automations.",
        ]
        if connected_mail_calendar:
            summary_lines.append(
                f"Connected mail/calendar sources: {', '.join(connected_mail_calendar)}."
            )
        else:
            summary_lines.append(
                "No mail or calendar MCP server connected yet — connect Gmail, Outlook, or Google Calendar in MCP Servers for live inbox & agenda triage."
            )

        return {
            "generated_at": now.isoformat(),
            "greeting": "Daily Workspace Briefing",
            "summary": " ".join(summary_lines),
            "stats": {
                "open_todos": len(open_todos),
                "overdue_todos": len(overdue_todos),
                "due_today_todos": len(due_today_todos),
                "unread_notifications": unread_count,
                "active_schedules": len(active_schedules),
                "pinned_items": len(pins),
            },
            "overdue_todos": overdue_todos[:10],
            "due_today_todos": due_today_todos[:10],
            "top_todos": open_todos[:8],
            "unread_notifications": unread_notifications,
            "active_schedules": active_schedules,
            "recent_pins": pins,
            "connected_sources": connected_mail_calendar,
            "active_persona": active_persona,
        }

    # ------------------------------------------------------------------
    # Daily briefing schedule (proactive morning triage + drafts)
    # ------------------------------------------------------------------

    def get_briefing_schedule(self) -> dict[str, Any] | None:
        """Return the user's daily_briefing schedule, if one exists."""
        try:
            t_uuid = _parse_uuid(self.tenant_id)
            u_uuid = _parse_uuid(self.user_id)
            if t_uuid is None or u_uuid is None:
                return None
            row = (
                self.db.execute(
                    select(DeepSpaceSchedule).where(
                        DeepSpaceSchedule.tenant_id == t_uuid,
                        DeepSpaceSchedule.user_id == u_uuid,
                        DeepSpaceSchedule.kind == "daily_briefing",
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return _briefing_schedule_to_dict(row)
        except Exception:  # noqa: BLE001
            logger.debug("Briefing schedule lookup skipped", exc_info=True)
            return None

    def ensure_briefing_schedule(
        self,
        name: str | None = None,
        interval_minutes: int | None = None,
        timezone: str | None = None,
        run_time: str | None = None,
    ) -> dict[str, Any] | None:
        """Create a daily_briefing schedule if none exists, then return it.

        Used when a mail/calendar MCP server connects so the proactive
        daily briefing schedule is auto-created (pausable by the user).
        Accepts optional name, interval_minutes, timezone (IANA), and
        run_time (``HH:MM`` local morning hour).
        """
        existing = self.get_briefing_schedule()
        if existing is not None:
            # Re-enable / retime / rename the existing schedule.
            return self.update_briefing_schedule(
                status="active",
                interval_minutes=interval_minutes or existing["interval_minutes"],
                name=name or existing["name"],
                timezone=timezone,
                run_time=run_time,
            )
        try:
            t_uuid = _parse_uuid(self.tenant_id)
            u_uuid = _parse_uuid(self.user_id)
            if t_uuid is None or u_uuid is None:
                return None
            from datetime import UTC, datetime

            now = datetime.now(UTC)
            effective_interval = interval_minutes or 1440
            metadata: dict[str, Any] = {
                "kind": "daily_briefing",
                "auto_created": True,
            }
            if timezone:
                metadata["timezone"] = _validate_tz_name(timezone)
            if run_time:
                metadata["run_time"] = run_time.strip()
            next_run_at = (
                compute_next_briefing_run_at(now, effective_interval, metadata)
                if metadata.get("run_time")
                else now
            )
            schedule = DeepSpaceSchedule(
                tenant_id=t_uuid,
                user_id=u_uuid,
                conversation_id=None,
                name=(name or "Daily Briefing").strip(),
                prompt="Run the daily workspace briefing: overdue/due-today todos, unread "
                "notifications, connected mail/calendar highlights, and active schedules.",
                kind="daily_briefing",
                interval_minutes=effective_interval,
                status="active",
                next_run_at=next_run_at,
                metadata_json=metadata,
            )
            self.db.add(schedule)
            self.db.commit()
            self.db.refresh(schedule)
            return _briefing_schedule_to_dict(schedule)
        except Exception:  # noqa: BLE001
            self.db.rollback()
            logger.debug("Briefing schedule auto-create skipped", exc_info=True)
            return None

    def update_briefing_schedule(
        self,
        status: str | None = None,
        interval_minutes: int | None = None,
        name: str | None = None,
        timezone: str | None = None,
        run_time: str | None = None,
    ) -> dict[str, Any] | None:
        """Pause/resume, retime, or rename the daily_briefing schedule."""
        schedule_row = self._get_briefing_schedule_row()
        if schedule_row is None:
            return None
        try:
            from datetime import UTC, datetime

            from sqlalchemy.orm.attributes import flag_modified

            metadata = dict(schedule_row.metadata_json or {})
            schedule_time_changed = False
            if status is not None:
                schedule_row.status = status
            if timezone is not None:
                metadata["timezone"] = _validate_tz_name(timezone)
                schedule_time_changed = True
            if run_time is not None:
                metadata["run_time"] = run_time.strip()
                schedule_time_changed = True
            if schedule_time_changed:
                schedule_row.metadata_json = metadata
                flag_modified(schedule_row, "metadata_json")
            if interval_minutes is not None:
                schedule_row.interval_minutes = interval_minutes
                schedule_time_changed = True
            if schedule_time_changed:
                schedule_row.next_run_at = compute_next_briefing_run_at(
                    datetime.now(UTC), schedule_row.interval_minutes, metadata
                )
            if name is not None:
                schedule_row.name = name.strip()
            self.db.commit()
            self.db.refresh(schedule_row)
            return _briefing_schedule_to_dict(schedule_row)
        except Exception:  # noqa: BLE001
            self.db.rollback()
            logger.debug("Briefing schedule update skipped", exc_info=True)
            return None

    def delete_briefing_schedule(self) -> bool:
        """Delete the daily_briefing schedule."""
        schedule_row = self._get_briefing_schedule_row()
        if schedule_row is None:
            return False
        try:
            self.db.delete(schedule_row)
            self.db.commit()
            return True
        except Exception:  # noqa: BLE001
            self.db.rollback()
            logger.debug("Briefing schedule delete skipped", exc_info=True)
            return False

    def _get_briefing_schedule_row(self) -> DeepSpaceSchedule | None:
        try:
            t_uuid = _parse_uuid(self.tenant_id)
            u_uuid = _parse_uuid(self.user_id)
            if t_uuid is None or u_uuid is None:
                return None
            return (
                self.db.execute(
                    select(DeepSpaceSchedule).where(
                        DeepSpaceSchedule.tenant_id == t_uuid,
                        DeepSpaceSchedule.user_id == u_uuid,
                        DeepSpaceSchedule.kind == "daily_briefing",
                    )
                )
            ).scalar_one_or_none()
        except Exception:  # noqa: BLE001
            logger.debug("Briefing schedule row lookup skipped", exc_info=True)
            return None


def _validate_tz_name(raw: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    name = str(raw or "").strip() or "UTC"
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown timezone: {name}") from exc
    return name


def compute_next_briefing_run_at(
    now: datetime,
    interval_minutes: int,
    metadata_json: dict[str, Any] | None = None,
) -> datetime:
    """Return the next UTC run time for a daily_briefing schedule.

    When ``metadata_json`` specifies ``run_time`` (``HH:MM``) and optional IANA
    ``timezone`` (defaults to ``UTC``), schedules at the next occurrence of that
    local wall-clock time. Otherwise falls back to ``now + interval_minutes``.
    """
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    meta = metadata_json if isinstance(metadata_json, dict) else {}
    run_time = str(meta.get("run_time") or "").strip()
    tz_name = str(meta.get("timezone") or "UTC").strip() or "UTC"
    if run_time and len(run_time) == 5 and run_time[2] == ":":
        try:
            hour_s, minute_s = run_time.split(":", 1)
            hour, minute = int(hour_s), int(minute_s)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                try:
                    tz = ZoneInfo(tz_name)
                except ZoneInfoNotFoundError:
                    tz = ZoneInfo("UTC")
                local_now = now.astimezone(tz)
                candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if candidate <= local_now:
                    candidate = candidate + timedelta(days=1)
                return candidate.astimezone(UTC)
        except ValueError:
            pass
    return now + timedelta(minutes=interval_minutes)


def _briefing_schedule_to_dict(row: DeepSpaceSchedule) -> dict[str, Any]:
    meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    return {
        "id": str(row.id),
        "name": row.name,
        "kind": row.kind,
        "interval_minutes": row.interval_minutes,
        "status": row.status,
        "timezone": meta.get("timezone"),
        "run_time": meta.get("run_time"),
        "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None,
        "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def format_active_persona_instruction(
    db: Session, tenant_id: Any, user_id: Any, *, mode: str = "deepspace"
) -> str:
    """Return formatted system instructions for the user's active persona, if any."""
    if not callable(getattr(db, "execute", None)):
        return ""
    try:
        active = WorkspaceService(db, tenant_id, user_id).get_active_persona()
        if not active:
            return ""
        default_mode = str(active.get("default_mode") or "both")
        if default_mode not in {"both", mode}:
            return ""
        instructions = str(active.get("system_instructions") or "").strip()
        if not instructions:
            return ""
        return f"\n\nActive Workspace Persona ({active['name']}):\n{instructions}"
    except Exception:  # noqa: BLE001
        return ""
