"""End-to-end FastAPI API, cross-tenant isolation, persona injection, and benchmark tests."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import AuthContext, get_auth_context
from app.deepspace.memory.service import MemoryService
from app.deepspace.models.memory.agent_memory import AgentMemory
from app.deepspace.models.memory.agent_memory_preferences import AgentMemoryPreferences
from app.deepspace.models.schedules.schedule import DeepSpaceSchedule
from app.infra.database.base import Base
from app.infra.database.session import get_db
from app.main import app
from app.notifications.models.user_notification import UserNotification
from app.storage.services.storage_quota import StorageQuotaService
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.services.service import (
    WorkspaceService,
    format_active_persona_instruction,
)

pytestmark = pytest.mark.unit_no_db


def _build_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_sqlite_pg_stubs(dbapi_conn, _conn_record):
        dbapi_conn.create_function("set_config", 3, lambda *_args: "")

    Base.metadata.create_all(
        bind=engine,
        tables=[
            WorkspaceTodo.__table__,
            WorkspacePersona.__table__,
            WorkspacePin.__table__,
            DeepSpaceSchedule.__table__,
            UserNotification.__table__,
            AgentMemory.__table__,
            AgentMemoryPreferences.__table__,
        ],
    )
    session_factory = sessionmaker(bind=engine)
    db = session_factory()

    current_auth = {
        "ctx": AuthContext(
            user_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            roles=frozenset({"member"}),
            token_id="e2e-token-1",
        )
    }

    def _override_db():
        try:
            yield db
        finally:
            pass

    def _override_auth():
        return current_auth["ctx"]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_auth_context] = _override_auth
    return TestClient(app), db, current_auth


def test_workspace_http_endpoints_end_to_end(monkeypatch):
    monkeypatch.setattr(StorageQuotaService, "ensure_capacity", lambda *a, **kw: None)
    monkeypatch.setattr(MemoryService, "_touch_lifecycle_source", lambda *a, **kw: None)
    client, db, current_auth = _build_client()
    try:
        # 1. Persistent Todos CRUD
        due_soon = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
        res = client.post(
            "/api/v1/workspace/todos",
            json={
                "title": "Ship AverQel Workspace",
                "priority": "urgent",
                "project": "Core",
                "due_at": due_soon,
            },
        )
        assert res.status_code == 201
        todo_id = res.json()["id"]

        listed = client.get("/api/v1/workspace/todos")
        assert listed.status_code == 200
        assert listed.json()["counts"]["pending"] == 1

        # Cross-user denial check
        original_auth = current_auth["ctx"]
        current_auth["ctx"] = AuthContext(
            user_id=uuid.uuid4(),
            tenant_id=original_auth.tenant_id,
            roles=frozenset({"member"}),
            token_id="e2e-token-2",
        )
        denied = client.patch(
            f"/api/v1/workspace/todos/{todo_id}",
            json={"status": "completed"},
        )
        assert denied.status_code == 404
        current_auth["ctx"] = original_auth

        # 2. Personas & Playbooks + Active Persona Prompt Injection
        p_res = client.post(
            "/api/v1/workspace/personas",
            json={
                "kind": "persona",
                "name": "Precision Engineer",
                "system_instructions": "Verify every invariant with tests.",
                "default_mode": "both",
                "is_active": False,
            },
        )
        assert p_res.status_code == 201
        persona_id = p_res.json()["id"]

        act = client.post(f"/api/v1/workspace/personas/{persona_id}/activate")
        assert act.status_code == 200
        assert act.json()["is_active"] is True

        ds_prompt = format_active_persona_instruction(
            db, original_auth.tenant_id, original_auth.user_id, mode="deepspace"
        )
        ae_prompt = format_active_persona_instruction(
            db, original_auth.tenant_id, original_auth.user_id, mode="aevora"
        )
        assert "Precision Engineer" in ds_prompt
        assert "Precision Engineer" in ae_prompt

        # 3. Pins
        pin_res = client.post(
            "/api/v1/workspace/pins",
            json={
                "source_surface": "deepspace",
                "title": "Latency Target",
                "excerpt": "Keep workspace endpoints under 50ms p95.",
            },
        )
        assert pin_res.status_code == 201
        pin_id = pin_res.json()["id"]

        # 4. Daily Briefing
        brief = client.get("/api/v1/workspace/briefing")
        assert brief.status_code == 200
        brief_json = brief.json()
        assert brief_json["stats"]["open_todos"] == 1
        assert brief_json["stats"]["due_today_todos"] == 1
        assert brief_json["stats"]["pinned_items"] == 1
        assert brief_json["active_persona"]["name"] == "Precision Engineer"

        summary = client.get("/api/v1/workspace/briefing/summary")
        assert summary.status_code == 200
        summary_json = summary.json()
        assert summary_json["stats"]["open_todos"] == 1
        assert summary_json["stats"]["pinned_items"] == 1
        assert "recent_emails" not in summary_json
        assert "upcoming_events" not in summary_json

        # 5. Inbox & Calendar + Email-to-Todo
        inbox_res = client.get("/api/v1/workspace/inbox")
        assert inbox_res.status_code == 200
        assert inbox_res.json()["connected"] is False

        cal_res = client.get("/api/v1/workspace/calendar")
        assert cal_res.status_code == 200
        assert cal_res.json()["connected"] is False

        e2t = client.post(
            "/api/v1/workspace/inbox/to-todo",
            json={
                "subject": "Reply to architecture review",
                "sender": "team@averqel.local",
                "priority": "high",
            },
        )
        assert e2t.status_code == 201
        assert e2t.json()["source"] == "mail"

        # 6. Memory Preferences & CRUD
        pref_res = client.put(
            "/api/v1/workspace/memory/preferences",
            json={"automatic_capture_enabled": False},
        )
        assert pref_res.status_code == 200
        assert pref_res.json()["automatic_capture_enabled"] is False

        mem_list = client.get("/api/v1/workspace/memory")
        assert mem_list.status_code == 200
        assert mem_list.json()["preferences"]["automatic_capture_enabled"] is False

        # Cleanup
        assert client.delete(f"/api/v1/workspace/pins/{pin_id}").status_code == 200
        assert client.delete(f"/api/v1/workspace/personas/{persona_id}").status_code == 200
        assert client.delete(f"/api/v1/workspace/todos/{todo_id}").status_code == 200
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_briefing_summary_does_not_call_live_mcp(monkeypatch):
    async def _fail_live_briefing(*_args, **_kwargs):
        raise AssertionError("briefing summary must not invoke live MCP enrichment")

    monkeypatch.setattr(
        "app.workspace.api.router.build_live_daily_briefing",
        _fail_live_briefing,
    )
    client, db, _current_auth = _build_client()
    try:
        response = client.get("/api/v1/workspace/briefing/summary")
        assert response.status_code == 200
        payload = response.json()
        assert "summary" in payload
        assert "stats" in payload
        assert "recent_emails" not in payload
        assert "upcoming_events" not in payload
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_workspace_end_to_end_benchmark():
    """Benchmark 100 todo writes, list queries, and 20 briefing aggregations."""
    from app.workspace.schemas import WorkspaceTodoCreate

    client, db, current_auth = _build_client()
    try:
        svc = WorkspaceService(db, current_auth["ctx"].tenant_id, current_auth["ctx"].user_id)

        t0 = time.perf_counter()
        for idx in range(100):
            svc.create_todo(WorkspaceTodoCreate(title=f"Benchmark Task {idx}", priority="medium"))
        create_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        listed = svc.list_todos(limit=100)
        assert len(listed["items"]) == 100
        list_ms = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        for _ in range(20):
            briefing = svc.build_daily_briefing()
            assert briefing["stats"]["open_todos"] == 100
        briefing_avg_ms = ((time.perf_counter() - t2) * 1000.0) / 20.0

        assert create_ms / 100.0 < 25.0
        assert list_ms < 50.0
        assert briefing_avg_ms < 25.0
    finally:
        app.dependency_overrides.clear()
        db.close()
