"""Unit tests for AverQel Workspace productivity, DeepSpace/Aevora tool wiring, and tenant isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.deepspace.services.chat.chat_service import (
    DEEPSPACE_AGENT_POLICY,
    NATIVE_TOOL_REGISTRY,
)
from app.infra.database.base import Base
from app.voice.services.aevora.core.constants import AEVORA_SYSTEM_IDENTITY
from app.voice.services.aevora_tools import (
    gemini_tool_declarations,
    openai_tool_declarations,
)
from app.workspace.agent_tools import WORKSPACE_TOOL_NAMES, execute_workspace_tool
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.schemas import (
    WorkspacePersonaCreate,
    WorkspacePinCreate,
    WorkspaceTodoCreate,
    WorkspaceTodoUpdate,
)
from app.workspace.services.inbox_calendar_service import (
    _build_limit_args,
    _extract_record_list,
    _normalize_calendar_record,
    _normalize_email_record,
)
from app.workspace.services.service import WorkspaceService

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
async def test_deepspace_and_aevora_workspace_tools_and_prompts(monkeypatch):
    for name in WORKSPACE_TOOL_NAMES:
        assert NATIVE_TOOL_REGISTRY.contains(name), f"Missing {name} in NATIVE_TOOL_REGISTRY"

    gemini_declarations = gemini_tool_declarations()[0]["functionDeclarations"]
    gemini_names = {item["name"] for item in gemini_declarations}
    openai_names = {item["name"] for item in openai_tool_declarations()}
    for name in WORKSPACE_TOOL_NAMES:
        assert name in gemini_names
        assert name in openai_names

    def _assert_no_forbidden_gemini_keys(node):
        if isinstance(node, dict):
            for forbidden in (
                "additionalProperties",
                "minLength",
                "minimum",
                "maximum",
            ):
                assert forbidden not in node, f"Unexpected {forbidden} in Gemini schema: {node}"
            for val in node.values():
                _assert_no_forbidden_gemini_keys(val)
        elif isinstance(node, list):
            for val in node:
                _assert_no_forbidden_gemini_keys(val)

    for decl in gemini_declarations:
        _assert_no_forbidden_gemini_keys(decl["parameters"])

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

    playbook = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_personas",
        arguments={
            "operation": "create",
            "kind": "playbook",
            "name": "Morning Triage",
            "system_instructions": "Be concise and prioritized.",
            "steps": ["Check inbox", "List overdue todos"],
        },
        source_surface="deepspace",
    )
    ran_playbook = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_personas",
        arguments={"operation": "run_playbook", "persona_id": playbook["id"]},
        source_surface="deepspace",
    )
    assert ran_playbook["is_active"] is True
    assert ran_playbook["playbook_execution"]["status"] == "ready_to_execute"
    assert ran_playbook["playbook_execution"]["steps"] == [
        "Check inbox",
        "List overdue todos",
    ]
    assert "execution_directive" in ran_playbook["playbook_execution"]

    from app.core.config import Settings
    from app.voice.services import aevora_tools

    class _SessionCtx:
        def __enter__(self):
            return db

        def __exit__(self, *_args):
            return False

    orig_session_local = aevora_tools.SessionLocal
    # This unit test uses SQLite, which has no PostgreSQL set_config function.
    # PostgreSQL integration tests exercise the real tenant/user RLS context.
    monkeypatch.setattr(aevora_tools, "set_db_tenant_context", lambda *_args: None)
    monkeypatch.setattr(aevora_tools, "set_db_user_context", lambda *_args: None)
    aevora_tools.SessionLocal = lambda: _SessionCtx()  # type: ignore[assignment]
    try:
        pins_result = await aevora_tools.execute_aevora_tool(
            "workspace_pins",
            {"operation": "list"},
            auth=auth,
            settings=Settings(),
            session_id=uuid.uuid4(),
        )
        assert pins_result == {"items": []}
    finally:
        aevora_tools.SessionLocal = orig_session_local


def test_inbox_calendar_mcp_record_normalization():
    gmail_payload = {
        "data": {
            "messages": [
                {
                    "id": "msg-42",
                    "payload": {
                        "headers": [
                            {"name": "Subject", "value": "Q4 Launch Review"},
                            {"name": "From", "value": "alex@averqel.com"},
                        ]
                    },
                    "snippet": "Please review the latest metrics.",
                }
            ]
        }
    }
    emails = _extract_record_list(gmail_payload, preferred_keys=("messages", "emails", "data"))
    assert len(emails) == 1
    norm_email = _normalize_email_record(emails[0], 0)
    assert norm_email["id"] == "msg-42"
    assert norm_email["subject"] == "Q4 Launch Review"
    assert norm_email["from"] == "alex@averqel.com"

    cal_payload = {
        "text": '[{"id":"ev-1","summary":"Design Sync","start":{"dateTime":"2026-12-08T10:00:00Z"},"end":{"dateTime":"2026-12-08T10:30:00Z"}}]'
    }
    events = _extract_record_list(cal_payload, preferred_keys=("events", "items"))
    assert len(events) == 1
    norm_ev = _normalize_calendar_record(events[0], 0)
    assert norm_ev["summary"] == "Design Sync"
    assert norm_ev["start"] == "2026-12-08T10:00:00Z"

    assert _build_limit_args({"inputSchema": {"properties": {"maxResults": {}}}}, 10) == {
        "maxResults": 10
    }


def test_voice_options_fallback_prevents_503(monkeypatch):
    from app.providers.api.router import _load_cached_voice_options
    from app.providers.services.adapters.voice_api_provider import VoiceApiProvider
    from app.providers.services.core.base import ProviderRequestError

    gemini_voices = VoiceApiProvider(provider_type="gemini", api_key="k").list_voice_personas(
        model="gemini-4-live"
    )
    assert len(gemini_voices) > 0

    def _boom(*_args, **_kwargs):
        raise ProviderRequestError(provider_name="cartesia", status_code=503, message="timeout")

    monkeypatch.setattr(VoiceApiProvider, "list_voice_personas", _boom)
    fallback = _load_cached_voice_options(
        provider_id=uuid.uuid4(),
        provider_type="cartesia",
        base_url=None,
        api_key="test-key",
        timeout_seconds=5,
        model_name="sonic-preview",
    )
    assert len(fallback) >= 1
    assert fallback[0]["id"]


def test_mcp_broker_synonym_search_and_inline_schema():
    from dataclasses import dataclass

    from app.deepspace.services.tools.mcp_tool_broker import MCPToolBroker

    @dataclass
    class _FakeBinding:
        exposed_name: str
        server_name: str
        raw_name: str
        catalog: dict

    bindings = {
        "mcp_cal_create": _FakeBinding(
            exposed_name="mcp_cal_create",
            server_name="Google Calendar",
            raw_name="GOOGLECALENDAR_CREATE_EVENT",
            catalog={
                "description": "Schedule a calendar event",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string"},
                        "start": {"type": "string"},
                    },
                    "required": ["summary", "start"],
                },
            },
        ),
        "mcp_gh_list": _FakeBinding(
            exposed_name="mcp_gh_list",
            server_name="GitHub",
            raw_name="GITHUB_LIST_REPOS",
            catalog={
                "description": "List repositories",
                "inputSchema": {
                    "type": "object",
                    "properties": {"org": {"type": "string"}},
                },
            },
        ),
    }
    broker = MCPToolBroker()
    result = broker.search(bindings, "book a meeting")
    assert result["status"] == "ok"
    assert result["matches"][0]["tool"] == "GOOGLECALENDAR_CREATE_EVENT"
    assert "input_schema" in result["matches"][0]
    assert "summary" in result["matches"][0]["input_schema"]["properties"]
