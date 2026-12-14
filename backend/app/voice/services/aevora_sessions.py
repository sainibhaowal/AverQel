"""PostgreSQL-backed session, message, and memory persistence for Aevora."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.deepspace.memory.service import MemoryService
from app.deepspace.models.conversation import Conversation
from app.deepspace.models.message import Message
from app.platform.database.session import set_db_tenant_context
from app.voice.services.aevora_workspace import AevoraWorkspaceService

AEVORA_CONVERSATION_KIND = "aevora"
_AEVORA_META_FLAG = "_aevora_meta"
_MAX_SESSIONS = 100
_MAX_MESSAGES_PER_SESSION = 200


def _parse_uuid(value: str | uuid.UUID | None) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if not value:
        return None
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, TypeError):
        return None


def _iso(dt: datetime | None) -> str:
    if dt is None:
        return datetime.now(UTC).isoformat()
    return dt.isoformat() if dt.tzinfo else dt.replace(tzinfo=UTC).isoformat()


class AevoraSessionStore:
    """Stores Aevora sessions in `conversations` (`kind='aevora'`) and `messages`."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        self.db = db
        self.settings = settings
        self.tenant_id = tenant_id
        self.user_id = user_id
        set_db_tenant_context(self.db, self.tenant_id)

    def _get_conversation(self, session_id: str | uuid.UUID) -> Conversation | None:
        parsed_id = _parse_uuid(session_id)
        if parsed_id is None:
            return None
        return self.db.scalar(
            select(Conversation).where(
                Conversation.id == parsed_id,
                Conversation.tenant_id == self.tenant_id,
                Conversation.user_id == self.user_id,
                Conversation.kind == AEVORA_CONVERSATION_KIND,
            )
        )

    def _load_messages_for(
        self, conversation_id: uuid.UUID
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        rows = list(
            self.db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc(), Message.id.asc())
            )
        )
        meta: dict[str, Any] = {"pinned": False, "provider_id": None, "model": None}
        messages: list[dict[str, Any]] = []
        for row in rows:
            raw_meta = dict(row.metadata_json or {})
            if raw_meta.get(_AEVORA_META_FLAG):
                meta = {
                    "pinned": bool(raw_meta.get("pinned", False)),
                    "provider_id": raw_meta.get("provider_id"),
                    "model": raw_meta.get("model"),
                }
                continue
            messages.append(
                {
                    "id": str(raw_meta.get("client_id") or row.id),
                    "role": row.role,
                    "text": row.content,
                    "ts": int(
                        raw_meta.get("ts") or (row.created_at.timestamp() * 1000)
                    ),
                    "toolEvents": raw_meta.get("toolEvents") or [],
                }
            )
        return meta, messages

    def _serialize(self, conv: Conversation) -> dict[str, Any]:
        meta, messages = self._load_messages_for(conv.id)
        return {
            "session_id": str(conv.id),
            "conversation_id": str(conv.id),
            "title": conv.title,
            "pinned": bool(meta.get("pinned", False)),
            "provider_id": meta.get("provider_id"),
            "model": meta.get("model"),
            "created_at": _iso(conv.created_at),
            "updated_at": _iso(conv.updated_at),
            "messages": messages,
        }

    def _upsert_meta(
        self,
        conversation_id: uuid.UUID,
        *,
        pinned: bool | None = None,
        provider_id: str | None = None,
        model: str | None = None,
    ) -> None:
        rows = list(
            self.db.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.role == "system",
                )
                .order_by(Message.created_at.asc(), Message.id.asc())
            )
        )
        meta_row = next(
            (
                r
                for r in rows
                if isinstance(r.metadata_json, dict)
                and r.metadata_json.get(_AEVORA_META_FLAG)
            ),
            None,
        )
        existing = dict(meta_row.metadata_json or {}) if meta_row is not None else {}
        next_meta = {
            _AEVORA_META_FLAG: True,
            "pinned": (
                bool(existing.get("pinned", False)) if pinned is None else bool(pinned)
            ),
            "provider_id": (
                existing.get("provider_id") if provider_id is None else provider_id
            ),
            "model": existing.get("model") if model is None else model,
        }
        if meta_row is not None:
            meta_row.metadata_json = next_meta
        else:
            self.db.add(
                Message(
                    conversation_id=conversation_id,
                    role="system",
                    content="",
                    metadata_json=next_meta,
                )
            )

    def _import_legacy_file_sessions(self) -> None:
        ws = AevoraWorkspaceService(
            self.settings, tenant_id=self.tenant_id, user_id=self.user_id
        )
        legacy = ws.list_sessions()
        if not legacy:
            return
        imported_any = False
        for item in legacy[:_MAX_SESSIONS]:
            sid = _parse_uuid(item.get("session_id"))
            if sid is None or self._get_conversation(sid) is not None:
                continue
            conv = Conversation(
                id=sid,
                tenant_id=self.tenant_id,
                user_id=self.user_id,
                title=str(item.get("title") or "Aevora Voice Session")[:120],
                kind=AEVORA_CONVERSATION_KIND,
            )
            self.db.add(conv)
            self.db.flush()
            self._upsert_meta(
                conv.id,
                pinned=bool(item.get("pinned", False)),
                provider_id=item.get("provider_id"),
                model=item.get("model"),
            )
            for msg in (item.get("messages") or [])[-_MAX_MESSAGES_PER_SESSION:]:
                if not isinstance(msg, dict):
                    continue
                self.db.add(
                    Message(
                        conversation_id=conv.id,
                        role=str(msg.get("role") or "user")[:32],
                        content=str(msg.get("text") or ""),
                        metadata_json={
                            "client_id": msg.get("id"),
                            "ts": msg.get("ts"),
                            "toolEvents": msg.get("toolEvents") or [],
                        },
                    )
                )
            imported_any = True
        if imported_any:
            self.db.commit()

    def list_sessions(self) -> list[dict[str, Any]]:
        self._import_legacy_file_sessions()
        convs = list(
            self.db.scalars(
                select(Conversation)
                .where(
                    Conversation.tenant_id == self.tenant_id,
                    Conversation.user_id == self.user_id,
                    Conversation.kind == AEVORA_CONVERSATION_KIND,
                )
                .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
                .limit(_MAX_SESSIONS)
            )
        )
        serialized = [self._serialize(conv) for conv in convs]
        serialized.sort(
            key=lambda s: (bool(s.get("pinned")), str(s.get("updated_at") or "")),
            reverse=True,
        )
        return serialized

    def create_session(
        self,
        *,
        title: str = "New Aevora Session",
        provider_id: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        conv = Conversation(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            title=title.strip()[:120] or "New Aevora Session",
            kind=AEVORA_CONVERSATION_KIND,
        )
        self.db.add(conv)
        self.db.flush()
        self._upsert_meta(conv.id, pinned=False, provider_id=provider_id, model=model)
        self.db.commit()
        self.db.refresh(conv)
        return self._serialize(conv)

    def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
        provider_id: str | None = None,
        model: str | None = None,
        messages: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        conv = self._get_conversation(session_id)
        if conv is None:
            return None
        if title is not None and title.strip():
            conv.title = title.strip()[:120]
        if pinned is not None or provider_id is not None or model is not None:
            self._upsert_meta(
                conv.id, pinned=pinned, provider_id=provider_id, model=model
            )
        if messages is not None:
            existing_rows = list(
                self.db.scalars(
                    select(Message).where(Message.conversation_id == conv.id)
                )
            )
            for row in existing_rows:
                raw_meta = dict(row.metadata_json or {})
                if not raw_meta.get(_AEVORA_META_FLAG):
                    self.db.delete(row)
            self.db.flush()
            for msg in messages[-_MAX_MESSAGES_PER_SESSION:]:
                self.db.add(
                    Message(
                        conversation_id=conv.id,
                        role=str(msg.get("role") or "user")[:32],
                        content=str(msg.get("text") or ""),
                        metadata_json={
                            "client_id": msg.get("id"),
                            "ts": msg.get("ts"),
                            "toolEvents": msg.get("toolEvents") or [],
                        },
                    )
                )
        conv.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(conv)
        return self._serialize(conv)

    def delete_session(self, session_id: str) -> bool:
        conv = self._get_conversation(session_id)
        if conv is None:
            return False
        self.db.delete(conv)
        self.db.commit()
        return True

    async def build_voice_context_prompt(
        self, session_id: str | uuid.UUID | None
    ) -> str:
        """Load recent session transcript + persistent user/session memory for live voice."""
        sections: list[str] = []
        conv = self._get_conversation(session_id) if session_id is not None else None
        if conv is not None:
            _, messages = self._load_messages_for(conv.id)
            recent = [m for m in messages if str(m.get("text") or "").strip()][-16:]
            if recent:
                lines = [
                    f"- {m.get('role', 'user')}: {str(m.get('text') or '').strip()[:300]}"
                    for m in recent
                ]
                sections.append(
                    f"Active session ({conv.id}, title: {conv.title}):\n"
                    + "\n".join(lines)
                )

        try:
            mem_svc = MemoryService(self.db, self.settings)
            memories = (
                await mem_svc.list_all_memories(
                    tenant_id=str(self.tenant_id),
                    user_id=str(self.user_id),
                )
            )[:12]
            if memories:
                mem_lines = [
                    f"- {m['key']}: {m['value']}"
                    for m in memories
                    if isinstance(m, dict) and m.get("key") and m.get("value")
                ]
                if mem_lines:
                    sections.append("Remembered user facts:\n" + "\n".join(mem_lines))
        except (
            Exception
        ):  # noqa: BLE001 - never block live voice if memory lookup fails
            pass

        if not sections:
            return ""
        return (
            "\n\nSession continuity & memory (use this to stay on track across turns and reloads):\n"
            + "\n\n".join(sections)
        )
