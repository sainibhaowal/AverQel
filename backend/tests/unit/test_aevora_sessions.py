from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.deepspace.models.chat.conversation import Conversation
from app.deepspace.models.chat.message import Message
from app.voice.services import aevora_sessions as aevora_sessions_module
from app.voice.services.aevora_sessions import AevoraSessionStore
from app.voice.services.aevora_workspace import AevoraWorkspaceService


class _FakeDb:
    """Minimal in-memory SQLAlchemy Session stand-in for unit_no_db tests."""

    def __init__(self) -> None:
        self.conversations: dict[uuid.UUID, Conversation] = {}
        self.messages: list[Message] = []

    def execute(self, *_args, **_kwargs):
        return None

    def add(self, obj: object) -> None:
        if isinstance(obj, Conversation):
            if obj.id is None:
                obj.id = uuid.uuid4()
            now = datetime.now(UTC)
            obj.created_at = obj.created_at or now
            obj.updated_at = obj.updated_at or now
            self.conversations[obj.id] = obj
        elif isinstance(obj, Message):
            if obj.id is None:
                obj.id = uuid.uuid4()
            obj.created_at = obj.created_at or datetime.now(UTC)
            self.messages.append(obj)

    def flush(self) -> None:
        return None

    def commit(self) -> None:
        return None

    def refresh(self, _obj: object) -> None:
        return None

    def delete(self, obj: object) -> None:
        if isinstance(obj, Conversation):
            self.conversations.pop(obj.id, None)
            self.messages = [m for m in self.messages if m.conversation_id != obj.id]
        elif isinstance(obj, Message):
            self.messages = [m for m in self.messages if m is not obj]

    @staticmethod
    def _extract_criteria(stmt) -> dict[str, object]:
        criteria: dict[str, object] = {}
        for criterion in getattr(stmt, "_where_criteria", ()):
            left = getattr(criterion, "left", None)
            right = getattr(criterion, "right", None)
            key = getattr(left, "key", None)
            val = getattr(right, "value", None)
            if key is not None:
                criteria[key] = val
        return criteria

    def scalar(self, stmt):
        items = list(self.scalars(stmt))
        return items[0] if items else None

    def scalars(self, stmt):
        entity = stmt.column_descriptions[0]["entity"]
        criteria = self._extract_criteria(stmt)
        if entity is Conversation:
            rows = list(self.conversations.values())
            if "id" in criteria:
                rows = [r for r in rows if r.id == criteria["id"]]
            if "tenant_id" in criteria:
                rows = [r for r in rows if r.tenant_id == criteria["tenant_id"]]
            if "user_id" in criteria:
                rows = [r for r in rows if r.user_id == criteria["user_id"]]
            if "kind" in criteria:
                rows = [r for r in rows if r.kind == criteria["kind"]]
            return rows
        if entity is Message:
            rows = list(self.messages)
            if "conversation_id" in criteria:
                rows = [r for r in rows if r.conversation_id == criteria["conversation_id"]]
            if "role" in criteria:
                rows = [r for r in rows if r.role == criteria["role"]]
            return rows
        return []


@pytest.mark.unit_no_db
def test_aevora_session_store_persists_conversations_messages_and_enforces_isolation(
    tmp_path: Path,
) -> None:
    db = _FakeDb()
    settings = SimpleNamespace(storage_local_root=str(tmp_path))
    tenant_id = uuid.uuid4()
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()

    store_a = AevoraSessionStore(db, settings, tenant_id=tenant_id, user_id=user_a)
    created = store_a.create_session(title="Voice Architecture", model="gemini-2.5-flash")

    assert created["session_id"] == created["conversation_id"]
    assert created["title"] == "Voice Architecture"

    updated = store_a.update_session(
        created["session_id"],
        pinned=True,
        messages=[
            {
                "id": "m1",
                "role": "user",
                "text": "Remember I use PostgreSQL",
                "ts": 1000,
            },
            {
                "id": "m2",
                "role": "assistant",
                "text": "Got it, PostgreSQL.",
                "ts": 2000,
                "metadata_json": {
                    "client_only_unrelated": "must not be persisted",
                },
            },
        ],
    )
    assert updated is not None
    assert updated["pinned"] is True
    assert len(updated["messages"]) == 2

    reloaded = store_a.list_sessions()
    assert len(reloaded) == 1
    assert reloaded[0]["session_id"] == created["session_id"]
    assert reloaded[0]["messages"][0]["text"] == "Remember I use PostgreSQL"
    assert "metadata_json" not in reloaded[0]["messages"][1]

    # Cross-user isolation
    store_b = AevoraSessionStore(db, settings, tenant_id=tenant_id, user_id=user_b)
    assert store_b.list_sessions() == []
    assert store_b.update_session(created["session_id"], title="Hijack") is None
    assert store_b.delete_session(created["session_id"]) is False
    assert store_a.delete_session(created["session_id"]) is True
    assert store_a.list_sessions() == []


@pytest.mark.unit_no_db
def test_aevora_session_store_imports_legacy_json_sessions_idempotently(
    tmp_path: Path,
) -> None:
    db = _FakeDb()
    settings = SimpleNamespace(storage_local_root=str(tmp_path))
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()

    ws = AevoraWorkspaceService(settings, tenant_id=tenant_id, user_id=user_id)
    legacy = ws.create_session(title="Legacy Session")
    ws.update_session(
        legacy["session_id"],
        messages=[{"id": "legacy-1", "role": "user", "text": "Saved before DB", "ts": 1234}],
    )

    store = AevoraSessionStore(db, settings, tenant_id=tenant_id, user_id=user_id)
    first = store.list_sessions()
    second = store.list_sessions()

    assert len(first) == 1
    assert len(second) == 1
    assert first[0]["session_id"] == legacy["session_id"]
    assert first[0]["messages"][0]["text"] == "Saved before DB"


@pytest.mark.asyncio
@pytest.mark.unit_no_db
async def test_aevora_voice_context_prompt_includes_session_history_and_memory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db = _FakeDb()
    settings = SimpleNamespace(storage_local_root=str(tmp_path))
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()

    class _FakeMemoryService:
        def __init__(self, _db, _settings) -> None:
            pass

        async def list_all_memories(self, **_kwargs):
            return [{"key": "preferred_db", "value": "PostgreSQL with pgvector"}]

    monkeypatch.setattr(aevora_sessions_module, "MemoryService", _FakeMemoryService)

    store = AevoraSessionStore(db, settings, tenant_id=tenant_id, user_id=user_id)
    session = store.create_session(title="DB Continuity")
    store.update_session(
        session["session_id"],
        messages=[{"id": "m1", "role": "user", "text": "Keep track of my tasks", "ts": 1000}],
    )

    context = await store.build_voice_context_prompt(session["session_id"])
    assert session["session_id"] in context
    assert "Keep track of my tasks" in context
    assert "preferred_db: PostgreSQL with pgvector" in context


@pytest.mark.unit_no_db
def test_aevora_session_and_workspace_route_payloads_match_frontend_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth.dependencies import AuthContext, get_auth_context
    from app.infra.database.session import get_db
    from app.voice.api import aevora as aevora_api
    from app.voice.api.aevora_sessions_routes import router as sessions_router
    from app.voice.api.aevora_workspace_routes import router as workspace_router

    db = _FakeDb()
    settings = SimpleNamespace(storage_local_root=str(tmp_path))
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    monkeypatch.setattr(aevora_api, "get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.voice.api.aevora_workspace_routes.get_settings",
        lambda: settings,
    )

    app = FastAPI()
    app.include_router(sessions_router, prefix="/api/v1/voice/aevora")
    app.include_router(workspace_router, prefix="/api/v1/voice/aevora")
    app.dependency_overrides[get_auth_context] = lambda: AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset({"admin"}),
        permissions=frozenset({"queries:run"}),
        token_id="test-token",
    )
    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(app)

    create_resp = client.post(
        "/api/v1/voice/aevora/sessions",
        json={
            "title": "Voice Test",
            "provider_id": str(uuid.uuid4()),
            "model": "gemini-4-live",
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    session_id = create_resp.json()["session_id"]

    patch_resp = client.patch(
        f"/api/v1/voice/aevora/sessions/{session_id}",
        json={
            "title": "Updated Voice Test",
            "pinned": True,
            "provider_id": str(uuid.uuid4()),
            "model": "sonic-preview",
            "messages": [
                {"id": "m1", "role": "user", "text": "hello", "ts": 1234},
                {
                    "id": "m2",
                    "role": "assistant",
                    "text": "Contact form",
                    "ts": 2345,
                },
            ],
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["pinned"] is True
    assert patch_resp.json()["model"] == "sonic-preview"
    listed_sessions = client.get("/api/v1/voice/aevora/sessions")
    assert listed_sessions.status_code == 200

    ws = AevoraWorkspaceService(settings, tenant_id=tenant_id, user_id=user_id)
    ws.save_file("notes.md", "alpha beta")

    edit_resp = client.post(
        "/api/v1/voice/aevora/files/edit",
        json={"path": "notes.md", "target_text": "beta", "replacement": "gamma"},
    )
    assert edit_resp.status_code == 200, edit_resp.text

    copy_resp = client.post(
        "/api/v1/voice/aevora/files/copy",
        json={"src": "notes.md", "dst": "notes-copy.md"},
    )
    assert copy_resp.status_code == 200, copy_resp.text

    rename_resp = client.post(
        "/api/v1/voice/aevora/files/rename",
        json={"src": "notes-copy.md", "dst": "notes-renamed.md"},
    )
    assert rename_resp.status_code == 200, rename_resp.text


@pytest.mark.unit_no_db
def test_provider_voice_options_does_not_409_under_concurrent_or_busy_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    import app.providers.api.router as providers_api
    from app.auth.dependencies import AuthContext
    from app.providers.services.adapters.voice_api_provider import VoiceApiProvider
    from app.providers.services.catalog.models_service import _MODEL_DISCOVERY_GATE

    providers_api._VOICE_OPTIONS_CACHE.clear()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    cartesia_id = uuid.uuid4()
    gemini_id = uuid.uuid4()

    class _FakeMgmt:
        def __init__(self, _db) -> None:
            pass

        def get_provider(self, *, tenant_id, provider_config_id, actor_user_id):
            if provider_config_id == cartesia_id:
                return SimpleNamespace(
                    id=cartesia_id,
                    provider_type="cartesia",
                    enabled=True,
                    api_base_url="https://api.cartesia.ai",
                    timeout_seconds=15,
                )
            return SimpleNamespace(
                id=gemini_id,
                provider_type="gemini_live",
                enabled=True,
                api_base_url="https://generativelanguage.googleapis.com",
                timeout_seconds=15,
            )

    class _FakeSecretSvc:
        def __init__(self, _db) -> None:
            pass

        def get_secret_value(self, **_kwargs):
            return "test-api-key"

    cartesia_calls = 0

    def _fake_personas(self, *, model=None):
        nonlocal cartesia_calls
        if self.provider_type == "cartesia":
            cartesia_calls += 1
            return [{"id": "v1", "label": "Cartesia Voice"}]
        return [{"id": "Aoede", "label": "Aoede"}]

    for _pm in (
        providers_api,
        providers_api.shared,
        providers_api.providers_and_assignments,
        providers_api.provider_actions_and_models,
        providers_api.oauth_secrets_and_catalog,
    ):
        if hasattr(_pm, "ProviderManagementService"):
            monkeypatch.setattr(_pm, "ProviderManagementService", _FakeMgmt)
    for _pm in (
        providers_api,
        providers_api.shared,
        providers_api.providers_and_assignments,
        providers_api.provider_actions_and_models,
        providers_api.oauth_secrets_and_catalog,
    ):
        if hasattr(_pm, "ProviderSecretService"):
            monkeypatch.setattr(_pm, "ProviderSecretService", _FakeSecretSvc)
    monkeypatch.setattr(VoiceApiProvider, "list_voice_personas", _fake_personas)

    auth = AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset(),
        permissions=frozenset({"providers:read"}),
        token_id="test-token",
    )

    assert _MODEL_DISCOVERY_GATE.acquire(blocking=False)
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f1 = pool.submit(
                providers_api.get_provider_voice_options,
                cartesia_id,
                "sonic-preview",
                tenant_id,
                auth,
                SimpleNamespace(),
            )
            f2 = pool.submit(
                providers_api.get_provider_voice_options,
                cartesia_id,
                "sonic-preview",
                tenant_id,
                auth,
                SimpleNamespace(),
            )
            f3 = pool.submit(
                providers_api.get_provider_voice_options,
                gemini_id,
                "gemini-4-live",
                tenant_id,
                auth,
                SimpleNamespace(),
            )
            r1, r2, r3 = f1.result(), f2.result(), f3.result()
    finally:
        _MODEL_DISCOVERY_GATE.release()

    assert r1.items[0].id == "v1"
    assert r2.items[0].id == "v1"
    assert r3.items[0].id == "Aoede"
    assert cartesia_calls == 1
