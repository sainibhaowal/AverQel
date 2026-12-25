"""Unit tests for workspace connected MCP discovery and briefing aggregation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker

from app.deepspace.models.schedules.schedule import DeepSpaceSchedule
from app.infra.database.base import Base
from app.notifications.models.user_notification import UserNotification
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.services import connected_sources
from app.workspace.services.connected_sources import (
    CALENDAR_KEYWORDS,
    MAIL_KEYWORDS,
    connected_mail_calendar_names,
    list_connected_mcp_servers,
    server_matches_keywords,
)
from app.workspace.services.service import WorkspaceService

pytestmark = pytest.mark.unit_no_db


class _FakeResult:
    def __init__(self, rows: list[object]) -> None:
        self._rows = rows

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[object]:
        return self._rows


class _FakeSession:
    def __init__(self, rows: list[object] | None = None, *, error: Exception | None = None):
        self.rows = rows or []
        self.error = error
        self.statement = None

    def execute(self, statement):
        self.statement = statement
        if self.error is not None:
            raise self.error
        return _FakeResult(self.rows)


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


def test_build_daily_briefing_includes_schedules_and_connected_sources(monkeypatch) -> None:
    db = _briefing_session()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    other_tenant = uuid.uuid4()
    now = datetime.now(UTC)

    db.add_all(
        [
            DeepSpaceSchedule(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=uuid.uuid4(),
                name="Morning review",
                prompt="Summarize open work",
                interval_minutes=60,
                status="active",
                next_run_at=now + timedelta(hours=1),
            ),
            DeepSpaceSchedule(
                id=uuid.uuid4(),
                tenant_id=other_tenant,
                user_id=user_id,
                conversation_id=uuid.uuid4(),
                name="Other tenant schedule",
                prompt="Should not leak",
                interval_minutes=60,
                status="active",
                next_run_at=now + timedelta(hours=1),
            ),
            DeepSpaceSchedule(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=uuid.uuid4(),
                name="Paused schedule",
                prompt="Paused",
                interval_minutes=60,
                status="paused",
                next_run_at=now + timedelta(hours=1),
            ),
        ]
    )
    db.commit()

    calls: list[dict[str, uuid.UUID]] = []

    def _fake_sources(_db, *, tenant_id: uuid.UUID, user_id: uuid.UUID, limit: int = 20):
        calls.append({"tenant_id": tenant_id, "user_id": user_id, "limit": limit})
        return ["Gmail", "Google Calendar"]

    monkeypatch.setattr(
        "app.workspace.services.service.connected_mail_calendar_names",
        _fake_sources,
    )

    briefing = WorkspaceService(db, tenant_id, user_id).build_daily_briefing()

    assert [item["name"] for item in briefing["active_schedules"]] == ["Morning review"]
    assert briefing["connected_sources"] == ["Gmail", "Google Calendar"]
    assert briefing["stats"]["active_schedules"] == 1
    assert briefing["stats"]["unread_notifications"] == 0
    assert "Connected mail/calendar sources: Gmail, Google Calendar." in briefing["summary"]
    assert calls and calls[0]["tenant_id"] == tenant_id
    assert calls[0]["user_id"] == user_id


def test_list_connected_mcp_servers_applies_scope_status_policy_and_limit() -> None:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    server = SimpleNamespace(id=uuid.uuid4(), name="Gmail")
    db = _FakeSession([server])

    result = list_connected_mcp_servers(db, tenant_id=tenant_id, user_id=user_id, limit=7)

    assert result == [server]
    assert db.statement is not None
    sql = str(db.statement.compile(dialect=postgresql.dialect())).lower()
    assert "mcp_servers.tenant_id" in sql
    assert "mcp_servers.user_id" in sql
    assert "mcp_servers.enabled is true" in sql
    assert "mcp_servers.status in" in sql
    assert "left outer join mcp_connection_policies" in sql
    assert "mcp_connection_policies.id is null" in sql
    assert "mcp_connection_policies.default_enabled is true" in sql
    assert "limit" in sql


def test_list_connected_mcp_servers_degrades_safely() -> None:
    assert list_connected_mcp_servers(object(), tenant_id=uuid.uuid4(), user_id=uuid.uuid4()) == []
    failing = _FakeSession(error=RuntimeError("missing table"))
    assert list_connected_mcp_servers(failing, tenant_id=uuid.uuid4(), user_id=uuid.uuid4()) == []


def test_server_matches_keywords_checks_name_and_provider_slug() -> None:
    assert server_matches_keywords(
        SimpleNamespace(name="Work Mail", provider_slug="gmail"), MAIL_KEYWORDS
    )
    assert server_matches_keywords(
        SimpleNamespace(name="Agenda", provider_slug="google-calendar"), CALENDAR_KEYWORDS
    )
    assert not server_matches_keywords(
        SimpleNamespace(name="Notes", provider_slug="notion"), MAIL_KEYWORDS + CALENDAR_KEYWORDS
    )


def test_connected_mail_calendar_names_filters_and_deduplicates(monkeypatch) -> None:
    monkeypatch.setattr(
        connected_sources,
        "list_connected_mcp_servers",
        lambda *_args, **_kwargs: [
            SimpleNamespace(name="Gmail", provider_slug=None),
            SimpleNamespace(name="Gmail", provider_slug="gmail"),
            SimpleNamespace(name="Notion", provider_slug="notion"),
            SimpleNamespace(name="Google Calendar", provider_slug="gcal"),
            SimpleNamespace(name=" ", provider_slug="mail"),
        ],
    )

    assert connected_mail_calendar_names(
        _FakeSession(),
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    ) == ["Gmail", "Google Calendar"]
