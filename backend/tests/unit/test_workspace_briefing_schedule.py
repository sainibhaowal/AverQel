"""Unit tests for the proactive daily briefing schedule (auto-create, pause/resume, tenant isolation)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.dependencies import AuthContext
from app.deepspace.models.schedules.schedule import DeepSpaceSchedule
from app.infra.database.base import Base
from app.notifications.models.user_notification import UserNotification
from app.workspace.agent_tools import execute_workspace_tool
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.schemas import (
    BriefingScheduleCreate,
    BriefingScheduleUpdate,
)
from app.workspace.services.service import WorkspaceService, _briefing_schedule_to_dict

pytestmark = pytest.mark.unit_no_db


def _briefing_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        bind=engine,
        tables=[
            WorkspaceTodo.__table__,
            WorkspacePersona.__table__,
            WorkspacePin.__table__,
            DeepSpaceSchedule.__table__,
            UserNotification.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _make_auth(tenant_id: uuid.UUID, user_id: uuid.UUID) -> AuthContext:
    return AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset({"member"}),
        token_id="test-token",
    )


def test_get_briefing_schedule_returns_none_when_missing():
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    svc = WorkspaceService(db, tenant_id, user_id)
    assert svc.get_briefing_schedule() is None


def test_ensure_briefing_schedule_creates_and_is_idempotent():
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    svc = WorkspaceService(db, tenant_id, user_id)

    first = svc.ensure_briefing_schedule()
    assert first is not None
    assert first["kind"] == "daily_briefing"
    assert first["status"] == "active"
    assert first["interval_minutes"] == 1440
    assert first["next_run_at"] is not None

    # Second call returns the same schedule (idempotent).
    second = svc.ensure_briefing_schedule()
    assert second is not None
    assert second["id"] == first["id"]


def test_ensure_briefing_schedule_tenant_isolation():
    db = _briefing_session()
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()
    user_id = uuid.uuid4()

    svc_a = WorkspaceService(db, tenant_a, user_id)
    svc_b = WorkspaceService(db, tenant_b, user_id)

    sched_a = svc_a.ensure_briefing_schedule()
    assert sched_a is not None

    # Tenant B should not see tenant A's schedule.
    assert svc_b.get_briefing_schedule() is None
    sched_b = svc_b.ensure_briefing_schedule()
    assert sched_b is not None
    assert sched_b["id"] != sched_a["id"]


def test_briefing_schedule_to_dict_shape():
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)
    schedule = DeepSpaceSchedule(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=None,
        name="Daily Briefing",
        prompt="Run the daily workspace briefing.",
        kind="daily_briefing",
        interval_minutes=1440,
        status="active",
        next_run_at=now,
    )
    db.add(schedule)
    db.commit()

    d = _briefing_schedule_to_dict(schedule)
    assert d["id"] == str(schedule.id)
    assert d["name"] == "Daily Briefing"
    assert d["kind"] == "daily_briefing"
    assert d["interval_minutes"] == 1440
    assert d["status"] == "active"
    # next_run_at is stored as ISO string; compare up to microseconds (SQLite
    # drops the tz suffix on round-trip for naive storage).
    assert d["next_run_at"] is not None
    assert d["next_run_at"].startswith(now.strftime("%Y-%m-%dT%H:%M:%S."))


def test_update_briefing_schedule_pause_and_resume():
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    svc = WorkspaceService(db, tenant_id, user_id)

    svc.ensure_briefing_schedule()

    paused = svc.update_briefing_schedule(status="paused")
    assert paused is not None
    assert paused["status"] == "paused"

    resumed = svc.update_briefing_schedule(status="active")
    assert resumed is not None
    assert resumed["status"] == "active"

    retimed = svc.update_briefing_schedule(interval_minutes=60)
    assert retimed is not None
    assert retimed["interval_minutes"] == 60


def test_delete_briefing_schedule():
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    svc = WorkspaceService(db, tenant_id, user_id)

    svc.ensure_briefing_schedule()
    assert svc.get_briefing_schedule() is not None

    assert svc.delete_briefing_schedule() is True
    assert svc.get_briefing_schedule() is None
    assert svc.delete_briefing_schedule() is False


def test_briefing_schedule_create_schema_defaults():
    payload = BriefingScheduleCreate()
    assert payload.name == "Daily Briefing"
    assert payload.interval_minutes == 1440
    assert payload.enabled is True

    custom = BriefingScheduleCreate(name="My Briefing", interval_minutes=120, enabled=False)
    assert custom.name == "My Briefing"
    assert custom.interval_minutes == 120
    assert custom.enabled is False


def test_briefing_schedule_update_schema():
    payload = BriefingScheduleUpdate(status="paused")
    assert payload.status == "paused"
    assert payload.interval_minutes is None
    assert payload.name is None

    payload2 = BriefingScheduleUpdate(status="active", interval_minutes=240)
    assert payload2.status == "active"
    assert payload2.interval_minutes == 240


def test_build_daily_briefing_includes_active_briefing_schedule():
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    # Create an active daily_briefing schedule directly.
    schedule = DeepSpaceSchedule(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=None,
        name="Daily Briefing",
        prompt="Run the daily workspace briefing.",
        kind="daily_briefing",
        interval_minutes=1440,
        status="active",
        next_run_at=now + timedelta(hours=8),
    )
    db.add(schedule)
    db.commit()

    svc = WorkspaceService(db, tenant_id, user_id)
    briefing = svc.build_daily_briefing()

    assert any(
        s["id"] == str(schedule.id) and s["name"] == "Daily Briefing"
        for s in briefing["active_schedules"]
    )
    assert briefing["stats"]["active_schedules"] >= 1


# ----------------------------------------------------------------------
# DeepSpace / Aevora native agent tool execution tests
# ----------------------------------------------------------------------


def _make_auth(tenant_id: uuid.UUID, user_id: uuid.UUID) -> AuthContext:
    return AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset({"member"}),
        token_id="test-token",
    )


@pytest.mark.asyncio
async def test_agent_tool_create_briefing_schedule():
    """DeepSpace/Aevora can create a daily briefing schedule via native tool."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    result = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={
            "operation": "create_schedule",
            "name": "My Morning Briefing",
            "interval_minutes": 120,
        },
        source_surface="deepspace",
    )
    assert result is not None
    assert result["name"] == "My Morning Briefing"
    assert result["kind"] == "daily_briefing"
    assert result["status"] == "active"
    assert result["interval_minutes"] == 120


@pytest.mark.asyncio
async def test_agent_tool_get_briefing_schedule_returns_none_when_missing():
    """get_schedule returns None when no schedule exists."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    result = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "get_schedule"},
        source_surface="deepspace",
    )
    assert result is None


@pytest.mark.asyncio
async def test_agent_tool_pause_and_resume_briefing_schedule():
    """pause_schedule sets status to paused; resume_schedule sets it back to active."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    # Create first
    await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "create_schedule"},
        source_surface="deepspace",
    )

    paused = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "pause_schedule"},
        source_surface="deepspace",
    )
    assert paused is not None
    assert paused["status"] == "paused"

    resumed = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "resume_schedule"},
        source_surface="deepspace",
    )
    assert resumed is not None
    assert resumed["status"] == "active"


@pytest.mark.asyncio
async def test_agent_tool_delete_briefing_schedule():
    """delete_schedule removes the schedule; get_schedule returns None after."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "create_schedule"},
        source_surface="deepspace",
    )

    deleted = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "delete_schedule"},
        source_surface="deepspace",
    )
    assert deleted["deleted"] is True

    result = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "get_schedule"},
        source_surface="deepspace",
    )
    assert result is None


@pytest.mark.asyncio
async def test_agent_tool_update_interval_briefing_schedule():
    """update_interval changes the repeat interval."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "create_schedule"},
        source_surface="deepspace",
    )

    updated = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={"operation": "update_interval", "interval_minutes": 240},
        source_surface="deepspace",
    )
    assert updated is not None
    assert updated["interval_minutes"] == 240


@pytest.mark.asyncio
async def test_agent_tool_briefing_schedule_tenant_isolation():
    """Tenant A cannot see or modify Tenant B's briefing schedule."""
    db = _briefing_session()
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()
    user_id = uuid.uuid4()
    auth_a = _make_auth(tenant_a, user_id)
    auth_b = _make_auth(tenant_b, user_id)

    # Tenant A creates a schedule
    result_a = await execute_workspace_tool(
        db=db,
        auth=auth_a,
        tool_name="workspace_briefing",
        arguments={
            "operation": "create_schedule",
            "name": "Tenant A Briefing",
        },
        source_surface="deepspace",
    )
    assert result_a is not None
    assert result_a["name"] == "Tenant A Briefing"

    # Tenant B gets None (no schedule)
    result_b = await execute_workspace_tool(
        db=db,
        auth=auth_b,
        tool_name="workspace_briefing",
        arguments={"operation": "get_schedule"},
        source_surface="deepspace",
    )
    assert result_b is None

    # Tenant B creates their own
    result_b2 = await execute_workspace_tool(
        db=db,
        auth=auth_b,
        tool_name="workspace_briefing",
        arguments={
            "operation": "create_schedule",
            "name": "Tenant B Briefing",
        },
        source_surface="deepspace",
    )
    assert result_b2 is not None
    assert result_b2["name"] == "Tenant B Briefing"
    assert result_b2["id"] != result_a["id"]


@pytest.mark.asyncio
async def test_agent_tool_briefing_schedule_aevora_surface():
    """Aevora surface (source_surface='aevora') works identically."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    result = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={
            "operation": "create_schedule",
            "name": "Aevora Morning Briefing",
        },
        source_surface="aevora",
    )
    assert result is not None
    assert result["name"] == "Aevora Morning Briefing"
    assert result["status"] == "active"


@pytest.mark.asyncio
async def test_agent_tool_briefing_get_briefing_default():
    """Without operation, workspace_briefing returns the live briefing (backward compatible)."""
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = _make_auth(tenant_id, user_id)

    result = await execute_workspace_tool(
        db=db,
        auth=auth,
        tool_name="workspace_briefing",
        arguments={},
        source_surface="deepspace",
    )
    assert result is not None
    assert "greeting" in result
    assert "summary" in result
    assert "stats" in result


def test_native_tool_registry_contains_briefing_schedule():
    """The DeepSpace native tool registry includes workspace_briefing (unified)."""
    from app.deepspace.services.chat.chat_service import NATIVE_TOOL_REGISTRY

    assert NATIVE_TOOL_REGISTRY.contains("workspace_briefing")
    assert not NATIVE_TOOL_REGISTRY.contains("workspace_briefing_schedule")
    spec = NATIVE_TOOL_REGISTRY.spec("workspace_briefing")
    assert spec.mode == "write"
    assert spec.concurrency == "write_serial"
    emitted = NATIVE_TOOL_REGISTRY.emit("workspace_briefing")
    assert emitted["function"]["name"] == "workspace_briefing"
    props = emitted["function"]["parameters"]["properties"]
    assert "operation" in props
    assert "name" in props
    assert "interval_minutes" in props
