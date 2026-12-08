"""Unit tests for AverQel Workspace productivity, DeepSpace/Aevora tool wiring, and tenant isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.deepspace.services.chat_service import DEEPSPACE_AGENT_POLICY, NATIVE_TOOL_REGISTRY
from app.platform.database.base import Base
from app.voice.services.aevora.constants import AEVORA_SYSTEM_IDENTITY
from app.voice.services.aevora_tools import gemini_tool_declarations, openai_tool_declarations
from app.workspace.agent_tools import WORKSPACE_TOOL_NAMES, execute_workspace_tool
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.schemas import (
    WorkspacePersonaCreate,
    WorkspacePinCreate,
    WorkspaceTodoCreate,
    WorkspaceTodoUpdate,
)
from app.workspace.services.workspace_service import WorkspaceService

pytestmark = pytest.mark.unit_no_db


def _make_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        bind=engine,
        tables=[
            WorkspaceTodo.__table__,
            WorkspacePersona.__table__,
            WorkspacePin.__table__,
        ],
    )
    session_factory = sessionmaker(bind=engine)
    return session_factory()


def test_workspace_todos_crud_and_tenant_isolation():
    db = _make_session()
    user_a = WorkspaceService(db, tenant_id="tenant-1", user_id="user-a")
    user_b = WorkspaceService(db, tenant_id="tenant-1", user_id="user-b")
    other_tenant = WorkspaceService(db, tenant_id="tenant-2", user_id="user-a")

    created = user_a.create_todo(
        WorkspaceTodoCreate(
            title="Finalize Q4 roadmap",
            priority="high",
            project="AverQel",
            due_at=datetime.now(UTC) + timedelta(hours=6),
        )
    )
    assert created["status"] == "pending"
    assert created["priority"] == "high"
    assert user_a.list_todos()["counts"]["pending"] == 1
    assert user_b.list_todos()["counts"]["total"] == 0
    assert other_tenant.list_todos()["counts"]["total"] == 0

    with pytest.raises(ApiError) as exc_info:
        user_b.update_todo(created["id"], WorkspaceTodoUpdate(status="completed"))
    assert exc_info.value.status_code == 404

    completed = user_a.update_todo(created["id"], WorkspaceTodoUpdate(status="completed"))
    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None

    deleted = user_a.delete_todo(created["id"])
    assert deleted["deleted"] is True


def test_workspace_personas_activation_and_pins():
    db = _make_session()
    svc = WorkspaceService(db, tenant_id="tenant-1", user_id="user-1")

    p1 = svc.create_persona(
        WorkspacePersonaCreate(
            kind="persona",
            name="Security Auditor",
            system_instructions="Check auth and tenant boundaries.",
            is_active=True,
        )
    )
    p2 = svc.create_persona(
        WorkspacePersonaCreate(
            kind="persona",
            name="Fast Coder",
            system_instructions="Ship minimal tested code.",
            is_active=False,
        )
    )
    assert svc.get_active_persona()["id"] == p1["id"]

    activated = svc.activate_persona(p2["id"])
    assert activated["is_active"] is True
    assert svc.get_active_persona()["id"] == p2["id"]

    pin = svc.create_pin(
        WorkspacePinCreate(
            source_surface="deepspace",
            title="Architecture Note",
            excerpt="Tenant scoping is enforced at every repository boundary.",
            tags=["architecture"],
        )
    )
    assert len(svc.list_pins(surface="deepspace")["items"]) == 1
    assert len(svc.list_pins(surface="query")["items"]) == 0
    assert svc.delete_pin(pin["id"])["deleted"] is True


def test_daily_briefing_aggregation():
    db = _make_session()
    svc = WorkspaceService(db, tenant_id="tenant-1", user_id="user-1")
    svc.create_todo(
        WorkspaceTodoCreate(
            title="Overdue task",
            priority="urgent",
            due_at=datetime.now(UTC) - timedelta(hours=3),
        )
    )
    svc.create_todo(
        WorkspaceTodoCreate(
            title="Due soon task",
            priority="medium",
            due_at=datetime.now(UTC) + timedelta(hours=4),
        )
    )
    briefing = svc.build_daily_briefing()
    assert briefing["stats"]["open_todos"] == 2
    assert briefing["stats"]["overdue_todos"] == 1
    assert briefing["stats"]["due_today_todos"] == 1


@pytest.mark.asyncio
async def test_deepspace_and_aevora_workspace_tools_and_prompts():
    for name in WORKSPACE_TOOL_NAMES:
        assert NATIVE_TOOL_REGISTRY.contains(name), f"Missing {name} in NATIVE_TOOL_REGISTRY"

    gemini_names = {item["name"] for item in gemini_tool_declarations()[0]["functionDeclarations"]}
    openai_names = {item["name"] for item in openai_tool_declarations()}
    for name in WORKSPACE_TOOL_NAMES:
        assert name in gemini_names
        assert name in openai_names

    assert "workspace_todos" in DEEPSPACE_AGENT_POLICY
    assert "workspace_briefing" in DEEPSPACE_AGENT_POLICY
    assert "workspace_memory" in DEEPSPACE_AGENT_POLICY
    assert "workspace_inbox_calendar" in DEEPSPACE_AGENT_POLICY
    assert "workspace_personas" in DEEPSPACE_AGENT_POLICY
    assert "workspace_pins" in DEEPSPACE_AGENT_POLICY
    assert "Hey Aevora" in DEEPSPACE_AGENT_POLICY

    assert "workspace_todos" in AEVORA_SYSTEM_IDENTITY
    assert "workspace_briefing" in AEVORA_SYSTEM_IDENTITY
    assert "Hey Aevora" in AEVORA_SYSTEM_IDENTITY

    db = _make_session()
    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        token_id="test-token",
    )
    created = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_todos",
        arguments={"operation": "create", "title": "Voice todo", "priority": "high"},
        source_surface="aevora",
    )
    assert created["source"] == "aevora"
    assert created["title"] == "Voice todo"

    briefing = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={},
        source_surface="deepspace",
    )
    assert briefing["stats"]["open_todos"] == 1
