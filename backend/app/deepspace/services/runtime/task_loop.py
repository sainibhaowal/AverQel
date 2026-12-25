from __future__ import annotations

import html
import re
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.deepspace.models.chat.conversation import Conversation
from app.deepspace.models.library.workspace_file import DeepSpaceWorkspaceFile
from app.deepspace.models.library.workspace_folder import DeepSpaceWorkspaceFolder
from app.deepspace.models.runtime.agent_todo import AgentTodo
from app.deepspace.services.library.library_storage import (
    safe_archive_entries,
    safe_extraction_status,
)
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import StorageQuotaService, ensure_capacity_if_supported
from app.storage.services.storage_service import StorageService, StorageServiceError

TASK_STATUSES = {"pending", "in_progress", "completed", "blocked", "failed"}
MAX_TASKS = 40
MAX_TASK_TEXT = 1000
MAX_NOTE_LENGTH = 100_000
MAX_WORKSPACE_FILE_LENGTH = 100_000
_SAFE_WORKSPACE_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,254}$")


def _workspace_content_type(filename: str) -> str:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return {
        "md": "text/markdown",
        "mdx": "text/markdown",
        "json": "application/json",
        "csv": "text/csv",
        "yaml": "application/yaml",
        "yml": "application/yaml",
        "xml": "application/xml",
        "html": "text/html",
        "htm": "text/html",
        "css": "text/css",
        "sql": "text/sql",
        "py": "text/x-python",
        "js": "text/javascript",
        "mjs": "text/javascript",
        "ts": "text/javascript",
        "tsx": "text/javascript",
        "diff": "text/x-diff",
        "patch": "text/x-diff",
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xls": "application/vnd.ms-excel",
        "ods": "application/vnd.oasis.opendocument.spreadsheet",
        "svg": "image/svg+xml",
        "uml": "text/plain",
        "mermaid": "text/plain",
        "tex": "text/plain",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
        "gif": "image/gif",
        "mp4": "video/mp4",
        "webm": "video/webm",
        "mov": "video/quicktime",
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "ogg": "audio/ogg",
        "m4a": "audio/mp4",
        "zip": "application/zip",
    }.get(extension, "text/plain")


def _now() -> datetime:
    return datetime.now(UTC)


def _markdown_to_safe_html(markdown: str) -> str:
    """Convert the small safe Markdown subset used by the note tool to HTML."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    output: list[str] = []
    paragraph: list[str] = []
    in_list = False
    in_code = False
    code_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            output.append(f"<p>{'<br/>'.join(paragraph)}</p>")
            paragraph.clear()

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            output.append("</ul>")
            in_list = False

    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("```"):
            flush_paragraph()
            close_list()
            if in_code:
                output.append(f"<pre><code>{'<br/>'.join(code_lines)}</code></pre>")
                code_lines.clear()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(html.escape(raw_line))
            continue
        if not line:
            flush_paragraph()
            close_list()
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            output.append(f"<h{level}>{html.escape(heading.group(2))}</h{level}>")
            continue
        bullet = re.match(r"^(?:[-*]|\d+\.)\s+(.+)$", line)
        if bullet:
            flush_paragraph()
            if not in_list:
                output.append("<ul>")
                in_list = True
            output.append(f"<li>{html.escape(bullet.group(1))}</li>")
            continue
        close_list()
        paragraph.append(html.escape(line))
    if in_code:
        output.append(f"<pre><code>{'<br/>'.join(code_lines)}</code></pre>")
    flush_paragraph()
    close_list()
    return "\n".join(output)


class DeepSpaceTaskLoopStore:
    """Conversation-scoped, tenant-scoped state for DeepSpace task loops."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _assert_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> Conversation:
        conversation = self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.kind == "deepspace",
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ValueError("DeepSpace conversation not found.")
        return conversation

    @staticmethod
    def _thread_id(conversation_id: uuid.UUID) -> str:
        return str(conversation_id)

    def _tasks(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> list[AgentTodo]:
        stmt = (
            select(AgentTodo)
            .where(
                AgentTodo.tenant_id == str(tenant_id),
                AgentTodo.user_id == str(user_id),
                AgentTodo.thread_id == self._thread_id(conversation_id),
                AgentTodo.status != "deleted",
            )
            .order_by(AgentTodo.priority.asc(), AgentTodo.created_at.asc())
        )
        return list(self.db.execute(stmt).scalars().all())

    @staticmethod
    def _serialize(task: AgentTodo) -> dict[str, Any]:
        metadata = dict(task.metadata_json or {})
        return {
            "id": str(task.id),
            "content": task.content,
            "active_form": task.active_form,
            "status": task.status,
            "priority": int(task.priority or 0),
            "dependencies": list(metadata.get("dependencies") or []),
            "evidence": list(metadata.get("evidence") or []),
            "success_criteria": str(metadata.get("success_criteria") or ""),
            "verification": str(metadata.get("verification") or ""),
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        }

    @staticmethod
    def _validate_plan_shape(tasks: list[dict[str, Any]], *, existing_ids: set[str]) -> None:
        """Reject ambiguous multi-step plans before they enter the durable ledger.

        A single quick task remains compatible with older callers.  A plan of
        two or more tasks must be executable without guessing: stable task
        identifiers make dependencies reliable, while success and verification
        statements give completion evidence a concrete meaning.
        """

        if len(tasks) <= 1:
            return

        requested_ids: list[str] = []
        for index, raw in enumerate(tasks):
            task_id = str(raw.get("id") or "").strip()
            if not task_id:
                raise ValueError(
                    f"Task {index + 1} needs an id so dependencies and progress remain stable."
                )
            if not str(raw.get("success_criteria") or "").strip():
                raise ValueError(f"Task {task_id!r} needs success_criteria.")
            if not str(raw.get("verification") or "").strip():
                raise ValueError(f"Task {task_id!r} needs verification.")
            requested_ids.append(task_id)

        if len(set(requested_ids)) != len(requested_ids):
            raise ValueError("Every task id in a plan must be unique.")

        known_ids = set(requested_ids) | existing_ids
        dependencies_by_task: dict[str, list[str]] = {}
        for raw, task_id in zip(tasks, requested_ids, strict=True):
            dependencies = [
                str(item).strip()
                for item in (raw.get("dependencies") or raw.get("depends_on") or [])
                if str(item).strip()
            ]
            unknown = [dependency for dependency in dependencies if dependency not in known_ids]
            if unknown:
                raise ValueError(
                    f"Task {task_id!r} depends on unknown task ids: {', '.join(unknown[:5])}."
                )
            if task_id in dependencies:
                raise ValueError(f"Task {task_id!r} cannot depend on itself.")
            # Only dependencies inside this replacement plan participate in
            # cycle detection. Existing persisted tasks have already passed
            # their own validation and may be referenced without forming a
            # cycle in the newly submitted graph.
            dependencies_by_task[task_id] = [
                dependency for dependency in dependencies if dependency in requested_ids
            ]

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visited:
                return
            if task_id in visiting:
                raise ValueError("Task dependencies contain a cycle.")
            visiting.add(task_id)
            for dependency in dependencies_by_task.get(task_id, []):
                if dependency in dependencies_by_task:
                    visit(dependency)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in requested_ids:
            visit(task_id)

    def read_tasks(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> list[dict[str, Any]]:
        return [
            self._serialize(task)
            for task in self._tasks(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
        ]

    def replace_tasks(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        tasks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if len(tasks) > MAX_TASKS:
            raise ValueError(f"A DeepSpace plan may contain at most {MAX_TASKS} tasks.")
        existing = {
            str(task.id): task
            for task in self._tasks(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
        }
        self._validate_plan_shape(tasks, existing_ids=set(existing))
        # AgentTodo.id is a global primary key, while models commonly emit
        # short local ids such as "1" or "2". Always allocate UUIDs for new
        # rows and translate dependencies through the request-local ids so a
        # plan can never collide with another conversation's task ledger.
        requested_id_map: dict[str, str] = {}
        retained: set[str] = set()
        requested_ids: set[str] = set()
        result: list[dict[str, Any]] = []
        normalized_tasks: list[tuple[dict[str, Any], str]] = []
        for index, raw in enumerate(tasks):
            if not isinstance(raw, dict):
                raise ValueError(f"Task {index + 1} must be an object.")
            task_id = str(raw.get("id") or "")
            if task_id:
                task_id = task_id[:120]
                if task_id in requested_ids:
                    raise ValueError(f"Task id '{task_id}' is duplicated.")
                requested_ids.add(task_id)
                requested_id_map.setdefault(
                    task_id,
                    task_id if task_id in existing else str(uuid.uuid4()),
                )
            normalized_tasks.append((raw, task_id))

        current_storage_bytes = sum(
            StorageQuotaService.estimate_bytes(task.content, task.active_form)
            for task in existing.values()
        )
        planned_storage_bytes = sum(
            StorageQuotaService.estimate_bytes(
                str(raw.get("content") or "").strip()[:MAX_TASK_TEXT],
                str(
                    raw.get("active_form") or raw.get("activeForm") or raw.get("content") or ""
                ).strip()[:MAX_TASK_TEXT],
            )
            for raw, _requested_id in normalized_tasks
        )
        ensure_capacity_if_supported(
            self.db,
            tenant_id=tenant_id,
            user_id=user_id,
            additional_bytes=planned_storage_bytes,
            replacing_bytes=current_storage_bytes,
        )

        for index, (raw, requested_id) in enumerate(normalized_tasks):
            content = str(raw.get("content") or "").strip()[:MAX_TASK_TEXT]
            if not content:
                raise ValueError(f"Task {index + 1} is empty.")
            status = str(raw.get("status") or "pending")
            if status not in TASK_STATUSES:
                status = "pending"
            task_id = requested_id_map.get(requested_id, "") if requested_id else ""
            # Existing task ids are stable handles for updates. New tasks use
            # the request-local UUID allocated above, never a model id.
            existing_task_id = requested_id if requested_id in existing else task_id
            task = existing.get(existing_task_id)
            task_obj: Any = task
            # The model's array order is the user-visible execution order.
            # Do not let a guessed priority reverse a plan in storage or UI.
            priority = index + 1
            if task is None:
                task = AgentTodo(
                    id=task_id or str(uuid.uuid4()),
                    tenant_id=str(tenant_id),
                    user_id=str(user_id),
                    thread_id=self._thread_id(conversation_id),
                    content=content,
                    active_form=str(
                        raw.get("active_form") or raw.get("activeForm") or content
                    ).strip()[:MAX_TASK_TEXT],
                    status=status,
                    priority=priority,
                    metadata_json={},
                    automation_json={},
                )
                self.db.add(task)
                task_obj = task
            else:
                # SQLAlchemy's legacy Column annotations are narrower than the
                # instance values returned by the ORM.  Keep the runtime model
                # unchanged while typing this mutation boundary explicitly.
                task_obj.content = content
                task_obj.active_form = str(
                    raw.get("active_form") or raw.get("activeForm") or content
                ).strip()[:MAX_TASK_TEXT]
                task_obj.status = status
                task_obj.priority = priority
            if task is None:
                raise RuntimeError("Task row disappeared while updating the plan.")
            metadata: dict[str, Any] = dict(task_obj.metadata_json or {})
            dependencies = raw.get("dependencies") or raw.get("depends_on") or []
            metadata["dependencies"] = [
                requested_id_map.get(str(item), str(item))
                for item in dependencies
                if str(item).strip()
            ][:MAX_TASKS]
            if raw.get("success_criteria") is not None:
                metadata["success_criteria"] = str(raw.get("success_criteria") or "").strip()[
                    :MAX_TASK_TEXT
                ]
            if raw.get("verification") is not None:
                metadata["verification"] = str(raw.get("verification") or "").strip()[
                    :MAX_TASK_TEXT
                ]
            if isinstance(raw.get("evidence"), list):
                metadata["evidence"] = [str(item)[:1000] for item in raw["evidence"][:10]]
            task_obj.metadata_json = metadata
            retained.add(str(task_obj.id))
            result.append(self._serialize(task_obj))
        for task_id, task in existing.items():
            if task_id not in retained:
                cast(Any, task).status = "deleted"
        self.db.commit()
        return self.read_tasks(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )

    def mark_task(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        task_id: str,
        status: str,
        evidence: str | None = None,
    ) -> dict[str, Any]:
        if status not in TASK_STATUSES:
            raise ValueError("Invalid task status.")
        tasks = self._tasks(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        task = next((item for item in tasks if str(item.id) == task_id), None)
        if task is None:
            raise ValueError("Task not found in this DeepSpace conversation.")
        task_obj: Any = task
        if status in {"in_progress", "completed"}:
            task_map = {str(item.id): item for item in tasks}
            dependencies = list((task_obj.metadata_json or {}).get("dependencies") or [])
            incomplete = [
                dependency
                for dependency in dependencies
                if dependency not in task_map or task_map[dependency].status != "completed"
            ]
            if incomplete:
                raise ValueError(f"Task dependencies are incomplete: {', '.join(incomplete[:5])}")
        if status == "completed" and not (
            evidence or list((task_obj.metadata_json or {}).get("evidence") or [])
        ):
            raise ValueError("Completed tasks require evidence.")
        task_obj.status = status
        metadata: dict[str, Any] = dict(task_obj.metadata_json or {})
        if evidence and evidence.strip():
            evidence_items = list(metadata.get("evidence") or [])
            evidence_items.append(evidence.strip()[:1000])
            metadata["evidence"] = evidence_items[-10:]
        task_obj.metadata_json = metadata
        self.db.commit()
        return self._serialize(task_obj)

    def check_tasks(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> dict[str, Any]:
        tasks = self._tasks(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        task_map = {str(item.id): item for item in tasks}
        serialized = [self._serialize(item) for item in tasks]
        dependency_issues: list[dict[str, Any]] = []
        for item in serialized:
            unresolved = [
                dependency
                for dependency in item["dependencies"]
                if dependency not in task_map or task_map[dependency].status != "completed"
            ]
            if unresolved:
                dependency_issues.append({"task_id": item["id"], "dependencies": unresolved})
        completed = [item for item in serialized if item["status"] == "completed"]
        remaining = [item for item in serialized if item["status"] != "completed"]
        blocked = [item for item in serialized if item["status"] in {"blocked", "failed"}]
        return {
            "complete": bool(tasks) and len(completed) == len(tasks),
            "task_count": len(tasks),
            "completed_count": len(completed),
            "remaining_count": len(remaining),
            "blocked_count": len(blocked),
            "dependency_issues": dependency_issues,
            "tasks": serialized,
        }

    def read_note(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> dict[str, Any]:
        conversation = self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.kind == "deepspace",
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ValueError("DeepSpace conversation not found.")
        content = conversation.content_html or ""
        return {
            "conversation_id": str(conversation_id),
            "content_html": content,
            "length": len(content),
        }

    def write_note(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        markdown: str,
        mode: str = "replace",
    ) -> dict[str, Any]:
        if not isinstance(markdown, str) or not markdown.strip():
            raise ValueError("Markdown content is required.")
        if len(markdown) > MAX_NOTE_LENGTH:
            raise ValueError("Note content is too large.")
        conversation = self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.kind == "deepspace",
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ValueError("DeepSpace conversation not found.")
        rendered = _markdown_to_safe_html(markdown)
        if mode == "append" and conversation.content_html:
            rendered = f"{conversation.content_html}\n{rendered}"
        elif mode != "replace":
            raise ValueError("Note mode must be replace or append.")
        conversation.content_html = rendered[:MAX_NOTE_LENGTH]
        conversation.updated_at = _now()
        self.db.commit()
        return self.read_note(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)

    def write_workspace_file(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        filename: str,
        content: str,
        mode: str = "replace",
        parent_folder_id: str | None = None,
    ) -> dict[str, Any]:
        """Create or update a text file in the visible DeepSpace Library."""
        normalized_name = filename.strip()
        if not _SAFE_WORKSPACE_FILE_NAME.fullmatch(normalized_name) or normalized_name in {
            ".",
            "..",
        }:
            raise ValueError("Workspace file name is invalid.")
        if not isinstance(content, str) or len(content) > MAX_WORKSPACE_FILE_LENGTH:
            raise ValueError("Workspace file content is invalid or too large.")
        if mode not in {"replace", "append"}:
            raise ValueError("Workspace file mode must be replace or append.")
        conversation = self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.kind == "deepspace",
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ValueError("DeepSpace conversation not found.")
        parent_id = None
        if parent_folder_id:
            try:
                parent_id = uuid.UUID(parent_folder_id)
            except ValueError as exc:
                raise ValueError("Workspace parent_folder_id is invalid.") from exc
            self._owned_folder(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                folder_id=parent_id,
            )
        file = self.db.execute(
            select(DeepSpaceWorkspaceFile).where(
                DeepSpaceWorkspaceFile.tenant_id == tenant_id,
                DeepSpaceWorkspaceFile.user_id == user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                DeepSpaceWorkspaceFile.name == normalized_name,
                DeepSpaceWorkspaceFile.parent_folder_id == parent_id,
            )
        ).scalar_one_or_none()
        old_size = file.size_bytes if file is not None else 0
        next_content = (
            f"{file.content}\n{content}"
            if file is not None and mode == "append" and file.content
            else content
        )
        next_size = len(next_content.encode("utf-8"))
        try:
            StorageQuotaService(self.db).ensure_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=next_size,
                replacing_bytes=old_size,
            )
        except Exception:
            self.db.rollback()
            raise
        if file is None:
            file = DeepSpaceWorkspaceFile(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                parent_folder_id=parent_id,
                name=normalized_name,
                content_type=_workspace_content_type(normalized_name),
                content=next_content,
                source="agent",
                size_bytes=next_size,
            )
            self.db.add(file)
        else:
            file.content = next_content
            file.size_bytes = next_size
            file.source = "agent"
            file.updated_at = _now()
        StorageLifecycleService(self.db).touch_source(
            tenant_id=tenant_id,
            category="library",
            source_type="workspace_file",
            source_id=str(file.id),
            owner_user_id=user_id,
            dependency_group_id=str(conversation_id),
            activity_kind="agent_library_file_written",
        )
        self.db.commit()
        return {
            "id": str(file.id),
            "name": file.name,
            "content_type": file.content_type,
            "size_bytes": file.size_bytes,
            "source": file.source,
            "parent_folder_id": (str(file.parent_folder_id) if file.parent_folder_id else None),
        }

    def _owned_folder(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        folder_id: uuid.UUID,
    ) -> DeepSpaceWorkspaceFolder:
        folder = self.db.execute(
            select(DeepSpaceWorkspaceFolder).where(
                DeepSpaceWorkspaceFolder.id == folder_id,
                DeepSpaceWorkspaceFolder.tenant_id == tenant_id,
                DeepSpaceWorkspaceFolder.user_id == user_id,
                DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
            )
        ).scalar_one_or_none()
        if folder is None:
            raise ValueError("DeepSpace Library folder not found.")
        return folder

    def list_workspace_entries(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        parent_folder_id: str | None = None,
    ) -> dict[str, Any]:
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        parsed_parent = None
        if parent_folder_id:
            try:
                parsed_parent = uuid.UUID(parent_folder_id)
            except ValueError as exc:
                raise ValueError("Workspace parent_folder_id is invalid.") from exc
            self._owned_folder(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                folder_id=parsed_parent,
            )
        folders = (
            self.db.execute(
                select(DeepSpaceWorkspaceFolder)
                .where(
                    DeepSpaceWorkspaceFolder.tenant_id == tenant_id,
                    DeepSpaceWorkspaceFolder.user_id == user_id,
                    DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
                    DeepSpaceWorkspaceFolder.parent_folder_id == parsed_parent,
                )
                .order_by(DeepSpaceWorkspaceFolder.name.asc())
            )
            .scalars()
            .all()
        )
        files = (
            self.db.execute(
                select(DeepSpaceWorkspaceFile)
                .where(
                    DeepSpaceWorkspaceFile.tenant_id == tenant_id,
                    DeepSpaceWorkspaceFile.user_id == user_id,
                    DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                    DeepSpaceWorkspaceFile.parent_folder_id == parsed_parent,
                )
                .order_by(DeepSpaceWorkspaceFile.name.asc())
            )
            .scalars()
            .all()
        )
        return {
            "parent_folder_id": str(parsed_parent) if parsed_parent else None,
            "folders": [
                {
                    "id": str(item.id),
                    "name": item.name,
                    "parent_folder_id": (
                        str(item.parent_folder_id) if item.parent_folder_id else None
                    ),
                }
                for item in folders
            ],
            "files": [
                {
                    "id": str(item.id),
                    "name": item.name,
                    "content_type": item.content_type,
                    "size_bytes": item.size_bytes,
                    "parent_folder_id": (
                        str(item.parent_folder_id) if item.parent_folder_id else None
                    ),
                }
                for item in files
            ],
        }

    def create_workspace_folder(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        name: str,
        parent_folder_id: str | None = None,
    ) -> dict[str, Any]:
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        if not _SAFE_WORKSPACE_FILE_NAME.fullmatch(name.strip()):
            raise ValueError("Workspace folder name is invalid.")
        parent_id = None
        if parent_folder_id:
            parent_id = uuid.UUID(parent_folder_id)
            self._owned_folder(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                folder_id=parent_id,
            )
        folder = DeepSpaceWorkspaceFolder(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            parent_folder_id=parent_id,
            name=name.strip(),
        )
        self.db.add(folder)
        try:
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            raise ValueError("A Library folder with that name already exists here.") from exc
        return {
            "id": str(folder.id),
            "name": folder.name,
            "parent_folder_id": str(parent_id) if parent_id else None,
        }

    def read_workspace_file(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        file_id: str | None = None,
        filename: str | None = None,
    ) -> dict[str, Any]:
        """Read one authorized Library file by id or exact name."""
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        statement = select(DeepSpaceWorkspaceFile).where(
            DeepSpaceWorkspaceFile.tenant_id == tenant_id,
            DeepSpaceWorkspaceFile.user_id == user_id,
            DeepSpaceWorkspaceFile.conversation_id == conversation_id,
        )
        if file_id:
            try:
                statement = statement.where(DeepSpaceWorkspaceFile.id == uuid.UUID(file_id))
            except ValueError as exc:
                raise ValueError("Library file_id is invalid.") from exc
        elif filename:
            statement = statement.where(DeepSpaceWorkspaceFile.name == filename.strip())
        else:
            raise ValueError("Library read requires file_id or filename.")
        file = self.db.execute(statement).scalar_one_or_none()
        if file is None:
            raise ValueError("DeepSpace Library file not found.")
        return {
            "id": str(file.id),
            "name": file.name,
            "content_type": file.content_type,
            "content": (file.content if not file.is_binary else (file.extracted_text or "")),
            "size_bytes": file.size_bytes,
            "source": file.source,
            "parent_folder_id": (str(file.parent_folder_id) if file.parent_folder_id else None),
            "version": file.version,
            "is_binary": file.is_binary,
            "checksum_sha256": file.checksum_sha256,
            "updated_at": file.updated_at.isoformat() if file.updated_at else None,
            "extraction_status": (
                safe_extraction_status(file.metadata_json["extraction_status"])
                if isinstance(file.metadata_json, dict)
                and isinstance(file.metadata_json.get("extraction_status"), dict)
                else None
            ),
        }

    def read_workspace_file_for_sandbox(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        file_id: str,
        settings: Settings,
    ) -> dict[str, Any]:
        """Return an authorized, bounded Library payload for one sandbox run.

        The lookup is conversation/tenant scoped before object storage is read;
        callers cannot provide paths, URLs, or storage keys. Binary bytes are
        fetched only for files owned by the current user and are never written
        to a durable temporary location by this service.
        """
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        try:
            parsed_id = uuid.UUID(file_id)
        except ValueError as exc:
            raise ValueError("Library file_id is invalid.") from exc
        file = self.db.execute(
            select(DeepSpaceWorkspaceFile).where(
                DeepSpaceWorkspaceFile.id == parsed_id,
                DeepSpaceWorkspaceFile.tenant_id == tenant_id,
                DeepSpaceWorkspaceFile.user_id == user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
            )
        ).scalar_one_or_none()
        if file is None:
            raise ValueError("DeepSpace Library file not found.")
        payload: bytes
        if file.is_binary:
            if not file.storage_bucket or not file.storage_key:
                raise ValueError("Library binary payload is unavailable.")
            try:
                payload = StorageService(settings).get_bytes(
                    bucket=file.storage_bucket, object_key=file.storage_key
                )
            except StorageServiceError as exc:
                raise ValueError("Library binary payload is unavailable.") from exc
        else:
            payload = file.content.encode("utf-8")
        if file.content_type == "application/zip":
            # Validate archive structure before a user-provided Python script
            # receives it; the executor still has no network or host mounts.
            safe_archive_entries(payload)
        return {
            "id": str(file.id),
            "name": file.name,
            "content_type": file.content_type,
            "payload": payload,
            "extracted_text": file.extracted_text or file.content or "",
            "size_bytes": file.size_bytes,
            "checksum_sha256": file.checksum_sha256,
        }

    def find_workspace_files(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        query: str,
        limit: int = 10,
        parent_folder_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search authorized Library file names and text content."""
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        normalized_query = query.strip()
        if normalized_query in {"—", "–"}:
            normalized_query = ""
        parsed_parent = None
        if parent_folder_id:
            try:
                parsed_parent = uuid.UUID(parent_folder_id)
            except ValueError as exc:
                raise ValueError("Workspace parent_folder_id is invalid.") from exc
            self._owned_folder(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                folder_id=parsed_parent,
            )
        filters = [
            DeepSpaceWorkspaceFile.tenant_id == tenant_id,
            DeepSpaceWorkspaceFile.user_id == user_id,
            DeepSpaceWorkspaceFile.conversation_id == conversation_id,
            DeepSpaceWorkspaceFile.parent_folder_id == parsed_parent,
        ]
        # An omitted query is a safe list operation. Models frequently need
        # the Library inventory before choosing the exact file to read; this
        # must not become a user-visible tool error.
        if normalized_query:
            pattern = f"%{normalized_query[:200]}%"
            filters.append(
                (DeepSpaceWorkspaceFile.name.ilike(pattern))
                | (DeepSpaceWorkspaceFile.content.ilike(pattern))
            )
        files = (
            self.db.execute(
                select(DeepSpaceWorkspaceFile)
                .where(*filters)
                .order_by(DeepSpaceWorkspaceFile.updated_at.desc())
                .limit(max(1, min(limit, 50)))
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": str(file.id),
                "name": file.name,
                "content_type": file.content_type,
                "size_bytes": file.size_bytes,
                "source": file.source,
                "updated_at": file.updated_at.isoformat() if file.updated_at else None,
                "parent_folder_id": (str(file.parent_folder_id) if file.parent_folder_id else None),
            }
            for file in files
        ]

    def edit_workspace_file(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        file_id: str,
        name: str | None = None,
        content: str | None = None,
        mode: str = "replace",
        parent_folder_id: str | None = None,
    ) -> dict[str, Any]:
        """Update an authorized Library file without changing its ownership."""
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        try:
            parsed_id = uuid.UUID(file_id)
        except ValueError as exc:
            raise ValueError("Library file_id is invalid.") from exc
        file = self.db.execute(
            select(DeepSpaceWorkspaceFile).where(
                DeepSpaceWorkspaceFile.id == parsed_id,
                DeepSpaceWorkspaceFile.tenant_id == tenant_id,
                DeepSpaceWorkspaceFile.user_id == user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
            )
        ).scalar_one_or_none()
        if file is None:
            raise ValueError("DeepSpace Library file not found.")
        if file.is_binary and content is not None:
            raise ValueError("Binary Library files must be replaced through file upload.")
        if name is not None:
            normalized_name = name.strip()
            if not _SAFE_WORKSPACE_FILE_NAME.fullmatch(normalized_name):
                raise ValueError("Workspace file name is invalid.")
            file.name = normalized_name
            if not file.is_binary:
                file.content_type = _workspace_content_type(normalized_name)
        if parent_folder_id is not None:
            parent_id = uuid.UUID(parent_folder_id) if parent_folder_id else None
            if parent_id:
                self._owned_folder(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    folder_id=parent_id,
                )
            file.parent_folder_id = parent_id
        if content is not None:
            if len(content) > MAX_WORKSPACE_FILE_LENGTH:
                raise ValueError("Workspace file content is too large.")
            if mode == "append" and file.content:
                file.content = f"{file.content}\n{content}"
            elif mode in {"replace", "move"}:
                file.content = content
            elif mode != "move":
                raise ValueError("Library edit mode must be replace or append.")
            file.size_bytes = len(file.content.encode("utf-8"))
        file.source = "agent"
        file.updated_at = _now()
        self.db.commit()
        return self.read_workspace_file(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            file_id=str(file.id),
        )

    def delete_workspace_file(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        file_id: str,
    ) -> dict[str, Any]:
        """Delete one authorized Library file; recursive/path deletes are impossible."""
        self._assert_conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        try:
            parsed_id = uuid.UUID(file_id)
        except ValueError as exc:
            raise ValueError("Library file_id is invalid.") from exc
        file = self.db.execute(
            select(DeepSpaceWorkspaceFile).where(
                DeepSpaceWorkspaceFile.id == parsed_id,
                DeepSpaceWorkspaceFile.tenant_id == tenant_id,
                DeepSpaceWorkspaceFile.user_id == user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
            )
        ).scalar_one_or_none()
        if file is None:
            raise ValueError("DeepSpace Library file not found.")
        name = file.name
        self.db.execute(
            delete(DeepSpaceWorkspaceFile).where(DeepSpaceWorkspaceFile.id == parsed_id)
        )
        self.db.commit()
        return {"id": file_id, "name": name, "deleted": True}


def summarize_tasks(tasks: Iterable[dict[str, Any]]) -> str:
    items = list(tasks)
    if not items:
        return "No active task plan."
    complete = sum(item.get("status") == "completed" for item in items)
    return f"{complete}/{len(items)} tasks completed."
