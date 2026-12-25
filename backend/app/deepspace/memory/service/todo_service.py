"""TodoService extracted from service.py."""

from __future__ import annotations

from app.deepspace.memory.service.constants import (
    UTC,
    AgentTodo,
    Any,
    Session,
    StorageLifecycleService,
    StorageQuotaService,
    datetime,
    generate_uuid7_with_fallback,
    select,
)
from app.deepspace.memory.service.service import MemoryService


class TodoService:
    def __init__(self, db: Session, settings: Any | None = None):
        self.db = db
        self.settings = settings

    @staticmethod
    def _parse_datetime(value: Any) -> datetime | None:
        if value is None or isinstance(value, datetime):
            return value
        if isinstance(value, str) and value.strip():
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed
        return None

    @staticmethod
    def _normalize_owner_id(value: Any) -> str:
        return str(value)

    def _touch_lifecycle_source(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
        activity_kind: str,
        dependency_group_id: str | None = None,
    ) -> None:
        """Record a task mutation as queue/task lifecycle activity only."""
        tenant_uuid = MemoryService._uuid_or_none(tenant_id)
        if tenant_uuid is None:
            return
        StorageLifecycleService(self.db).touch_source(
            tenant_id=tenant_uuid,
            category="queues",
            source_type="agent_todo",
            source_id=source_id,
            owner_user_id=MemoryService._uuid_or_none(user_id),
            dependency_group_id=dependency_group_id,
            activity_kind=activity_kind,
        )

    def _ensure_storage_capacity(
        self,
        *,
        tenant_id: str,
        user_id: str,
        additional_bytes: int,
        replacing_bytes: int = 0,
    ) -> None:
        tenant_uuid = MemoryService._uuid_or_none(tenant_id)
        if tenant_uuid is None:
            return
        StorageQuotaService(self.db).ensure_capacity(
            tenant_id=tenant_uuid,
            user_id=MemoryService._uuid_or_none(user_id),
            additional_bytes=additional_bytes,
            replacing_bytes=replacing_bytes,
        )

    def upsert_task(
        self,
        *,
        tenant_id: str,
        user_id: str,
        content: str,
        active_form: str | None = None,
        status: str = "pending",
        priority: int = 0,
        thread_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        automation_json: dict[str, Any] | None = None,
        is_recurring: bool = False,
        enabled: bool = True,
        next_run_at: datetime | None = None,
        last_run_at: datetime | None = None,
    ) -> str:
        content = content.strip()
        if not content:
            raise ValueError("content is required")

        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        normalized_status = (
            status if status in {"pending", "in_progress", "completed"} else "pending"
        )
        normalized_active_form = (active_form or content).strip() or content
        normalized_priority = int(priority or 0)
        payload = dict(metadata_json) if isinstance(metadata_json, dict) else None
        automation_payload = dict(automation_json) if isinstance(automation_json, dict) else {}

        stmt = select(AgentTodo).where(
            AgentTodo.tenant_id == tenant_id,
            AgentTodo.user_id == user_id,
            AgentTodo.content == content,
        )
        if thread_id:
            stmt = stmt.where(AgentTodo.thread_id == thread_id)

        existing = self.db.execute(stmt).scalars().first()

        if existing:
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=StorageQuotaService.estimate_bytes(
                    content, normalized_active_form, payload, automation_payload
                ),
                replacing_bytes=StorageQuotaService.estimate_bytes(
                    existing.content,
                    existing.active_form,
                    existing.metadata_json,
                    existing.automation_json,
                ),
            )
            existing.active_form = normalized_active_form
            existing.status = normalized_status
            existing.priority = normalized_priority
            existing.thread_id = thread_id or existing.thread_id
            existing.metadata_json = (
                payload if payload is not None else dict(existing.metadata_json or {})
            )
            existing.automation_json = (
                automation_payload if automation_payload else dict(existing.automation_json or {})
            )
            existing.is_recurring = 1 if is_recurring else int(existing.is_recurring or 0)
            existing.enabled = 1 if enabled else 0
            existing.next_run_at = next_run_at or existing.next_run_at
            existing.last_run_at = last_run_at or existing.last_run_at
            todo_id = str(existing.id)
        else:
            todo_id = str(generate_uuid7_with_fallback())
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=StorageQuotaService.estimate_bytes(
                    content, normalized_active_form, payload, automation_payload
                ),
            )
            todo = AgentTodo(
                id=todo_id,
                tenant_id=tenant_id,
                user_id=user_id,
                thread_id=thread_id,
                content=content,
                active_form=normalized_active_form,
                status=normalized_status,
                priority=normalized_priority,
                metadata_json=payload or {},
                automation_json=automation_payload,
                is_recurring=1 if is_recurring else 0,
                enabled=1 if enabled else 0,
                next_run_at=next_run_at,
                last_run_at=last_run_at,
            )
            self.db.add(todo)

        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_id=todo_id,
            dependency_group_id=thread_id,
            activity_kind="task_upserted",
        )
        self.db.commit()
        return todo_id

    def create_task(
        self,
        *,
        tenant_id: str,
        user_id: str,
        content: str,
        active_form: str,
        status: str = "pending",
        priority: int = 0,
        thread_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        automation_json: dict[str, Any] | None = None,
        is_recurring: bool = False,
        enabled: bool = True,
        next_run_at: datetime | None = None,
        last_run_at: datetime | None = None,
    ) -> dict[str, Any]:
        content = content.strip()
        active_form = active_form.strip()
        if not content:
            raise ValueError("content is required")
        if not active_form:
            active_form = content

        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        self._ensure_storage_capacity(
            tenant_id=tenant_id,
            user_id=user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(
                content, active_form, metadata_json, automation_json
            ),
        )
        todo = AgentTodo(
            id=str(generate_uuid7_with_fallback()),
            tenant_id=tenant_id,
            user_id=user_id,
            thread_id=thread_id,
            content=content,
            active_form=active_form,
            status=(status if status in {"pending", "in_progress", "completed"} else "pending"),
            priority=int(priority or 0),
            metadata_json=dict(metadata_json or {}),
            automation_json=dict(automation_json or {}),
            is_recurring=1 if is_recurring else 0,
            enabled=1 if enabled else 0,
            next_run_at=next_run_at,
            last_run_at=last_run_at,
        )
        self.db.add(todo)
        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_id=str(todo.id),
            dependency_group_id=thread_id,
            activity_kind="task_created",
        )
        self.db.commit()
        self.db.refresh(todo)
        return self._task_to_dict(todo)

    def _task_to_dict(self, task: AgentTodo) -> dict[str, Any]:
        return {
            "id": str(task.id),
            "content": task.content,
            "status": task.status,
            "activeForm": task.active_form,
            "priority": task.priority or 0,
            "thread_id": task.thread_id,
            "metadata_json": dict(task.metadata_json or {}),
            "automation_json": dict(task.automation_json or {}),
            "is_recurring": bool(task.is_recurring),
            "enabled": bool(task.enabled),
            "next_run_at": task.next_run_at.isoformat() if task.next_run_at else None,
            "last_run_at": task.last_run_at.isoformat() if task.last_run_at else None,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        }

    async def update_todos(
        self, *, tenant_id: str, user_id: str, todos: list[dict[str, Any]]
    ) -> list[str]:
        results = []
        for todo_data in todos:
            todo_id = self.upsert_task(
                tenant_id=tenant_id,
                user_id=user_id,
                content=str(todo_data.get("content") or ""),
                active_form=str(
                    todo_data.get("activeForm")
                    or todo_data.get("active_form")
                    or todo_data.get("content")
                    or ""
                ),
                status=str(todo_data.get("status") or "pending"),
                priority=int(todo_data.get("priority") or 0),
                thread_id=(
                    str(todo_data.get("thread_id") or todo_data.get("threadId") or "") or None
                ),
                metadata_json=todo_data.get("metadata_json") or todo_data.get("metadata") or {},
                automation_json=todo_data.get("automation_json") or todo_data.get("automation"),
                is_recurring=bool(todo_data.get("is_recurring") or todo_data.get("recurring")),
                enabled=bool(todo_data.get("enabled", True)),
                next_run_at=self._parse_datetime(todo_data.get("next_run_at")),
                last_run_at=self._parse_datetime(todo_data.get("last_run_at")),
            )
            results.append(todo_id)
        return results

    async def list_todos(self, *, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        stmt = (
            select(AgentTodo)
            .where(
                AgentTodo.tenant_id == tenant_id,
                AgentTodo.user_id == user_id,
                AgentTodo.status != "deleted",
            )
            .order_by(AgentTodo.priority.desc(), AgentTodo.created_at.asc())
        )
        todos = self.db.execute(stmt).scalars().all()
        return [self._task_to_dict(t) for t in todos]

    def get_task(self, *, tenant_id: str, user_id: str, task_id: str) -> AgentTodo | None:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        stmt = select(AgentTodo).where(
            AgentTodo.id == task_id,
            AgentTodo.tenant_id == tenant_id,
            AgentTodo.user_id == user_id,
            AgentTodo.status != "deleted",
        )
        return self.db.execute(stmt).scalars().first()

    def update_task(
        self,
        *,
        tenant_id: str,
        user_id: str,
        task_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        task = self.get_task(tenant_id=tenant_id, user_id=user_id, task_id=task_id)
        if task is None:
            raise ValueError("task not found")

        if "content" in updates and updates["content"] is not None:
            content = str(updates["content"]).strip()
            if content:
                task.content = content
        active_form_value = updates.get("activeForm")
        if active_form_value is None:
            active_form_value = updates.get("active_form")
        if active_form_value is not None:
            active_form = str(active_form_value).strip()
            if active_form:
                task.active_form = active_form
        if "status" in updates and updates["status"] is not None:
            status = str(updates["status"])
            task.status = (
                status if status in {"pending", "in_progress", "completed"} else task.status
            )
        if "priority" in updates and updates["priority"] is not None:
            task.priority = int(updates["priority"])
        if "thread_id" in updates:
            thread_id = updates["thread_id"]
            task.thread_id = str(thread_id) if thread_id else None
        if "metadata_json" in updates and updates["metadata_json"] is not None:
            metadata_json = updates["metadata_json"]
            task.metadata_json = dict(metadata_json) if isinstance(metadata_json, dict) else {}
        if "automation_json" in updates and updates["automation_json"] is not None:
            automation_json = updates["automation_json"]
            task.automation_json = (
                dict(automation_json) if isinstance(automation_json, dict) else {}
            )
        if "is_recurring" in updates and updates["is_recurring"] is not None:
            task.is_recurring = 1 if bool(updates["is_recurring"]) else 0
        if "enabled" in updates and updates["enabled"] is not None:
            task.enabled = 1 if bool(updates["enabled"]) else 0
        if "next_run_at" in updates:
            task.next_run_at = self._parse_datetime(updates["next_run_at"])
        if "last_run_at" in updates:
            task.last_run_at = self._parse_datetime(updates["last_run_at"])

        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_id=str(task.id),
            dependency_group_id=task.thread_id,
            activity_kind="task_updated",
        )
        self.db.commit()
        self.db.refresh(task)
        return self._task_to_dict(task)

    def delete_task(
        self,
        *,
        tenant_id: str,
        user_id: str,
        task_id: str,
    ) -> None:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        task = (
            self.db.execute(
                select(AgentTodo).where(
                    AgentTodo.id == task_id,
                    AgentTodo.tenant_id == tenant_id,
                    AgentTodo.user_id == user_id,
                )
            )
            .scalars()
            .first()
        )
        if task is None:
            raise ValueError("task not found")
        task.status = "deleted"
        self.db.commit()

    def list_due_recurring_tasks(self, *, tenant_id: str, user_id: str) -> list[AgentTodo]:
        now = datetime.now(UTC)
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        stmt = (
            select(AgentTodo)
            .where(
                AgentTodo.tenant_id == tenant_id,
                AgentTodo.user_id == user_id,
                AgentTodo.enabled == 1,
                AgentTodo.is_recurring == 1,
                AgentTodo.next_run_at.is_not(None),
                AgentTodo.next_run_at <= now,
            )
            .order_by(AgentTodo.next_run_at.asc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def mark_task_run(
        self,
        *,
        task: AgentTodo,
        next_run_at: datetime | None,
        last_run_at: datetime | None = None,
        status: str | None = None,
    ) -> None:
        task.last_run_at = last_run_at or datetime.now(UTC)
        task.next_run_at = next_run_at
        if status is not None:
            task.status = status
        self._touch_lifecycle_source(
            tenant_id=str(task.tenant_id),
            user_id=str(task.user_id),
            source_id=str(task.id),
            dependency_group_id=str(task.thread_id) if task.thread_id else None,
            activity_kind="task_run_recorded",
        )
        self.db.commit()
