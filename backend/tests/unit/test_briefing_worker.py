"""Unit tests for the daily briefing Celery worker (triage, draft dedupe, timezone, paused skip)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.deepspace.models.schedules.schedule import DeepSpaceSchedule
from app.deepspace.workers.schedules import dispatch_briefing_schedules
from app.infra.database.base import Base
from app.notifications.models.user_notification import UserNotification
from app.workspace.models import WorkspacePersona, WorkspacePin, WorkspaceTodo
from app.workspace.services.service import compute_next_briefing_run_at

pytestmark = pytest.mark.unit_no_db


def _worker_session_factory():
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
    return sessionmaker(bind=engine)


def test_dispatch_briefing_schedules_runs_due_active_and_dedupes_drafts():
    session_factory = _worker_session_factory()
    db = session_factory()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    due_at = datetime.now(UTC) - timedelta(minutes=5)
    schedule = DeepSpaceSchedule(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=None,
        name="Daily Briefing",
        prompt="Run briefing.",
        kind="daily_briefing",
        interval_minutes=1440,
        status="active",
        next_run_at=due_at,
        metadata_json={"kind": "daily_briefing"},
    )
    db.add(schedule)
    db.commit()
    schedule_id = schedule.id
    db.close()

    created_drafts: list[dict[str, str]] = []
    proactive_alerts: list[dict[str, object]] = []

    async def fake_build_live_briefing(_db, _auth):
        return {
            "summary": "2 open tasks and 1 unread email.",
            "recent_emails": [{"id": "msg-1", "subject": "Budget review"}],
        }

    class FakeInboxService:
        def __init__(self, _db, _auth):
            pass

        async def list_inbox(self, limit: int = 10):
            return {
                "messages": [
                    {
                        "id": "msg-1",
                        "subject": "Budget review",
                        "snippet": "Please check Q1 numbers.",
                        "from": "alice@example.com",
                    },
                    {
                        "id": "msg-2",
                        "subject": "Launch sync",
                        "snippet": "Confirming tomorrow.",
                        "from": "bob@example.com",
                    },
                ]
            }

        async def create_draft(self, req):
            created_drafts.append({"to": req.to, "subject": req.subject})
            return {"ok": True}

    def fake_publish_alert(**kwargs):
        proactive_alerts.append(kwargs)

    with (
        patch(
            "app.deepspace.workers.schedules.get_session_factory",
            return_value=session_factory,
        ),
        patch(
            "app.deepspace.workers.schedules.build_live_daily_briefing",
            side_effect=fake_build_live_briefing,
        ),
        patch(
            "app.deepspace.workers.schedules.InboxCalendarService",
            FakeInboxService,
        ),
        patch(
            "app.automations.services.notifications.publish_proactive_alert",
            side_effect=fake_publish_alert,
        ),
    ):
        dispatched = dispatch_briefing_schedules()

    assert dispatched == 1
    assert len(created_drafts) == 2
    assert created_drafts[0]["subject"] == "Re: Budget review"
    assert created_drafts[1]["subject"] == "Re: Launch sync"
    assert len(proactive_alerts) == 1
    assert proactive_alerts[0]["event_type"] == "proactive_daily_briefing"

    verify_db = session_factory()
    refreshed = verify_db.get(DeepSpaceSchedule, schedule_id)
    assert refreshed is not None
    assert refreshed.last_run_at is not None
    next_run = refreshed.next_run_at
    if next_run.tzinfo is None:
        next_run = next_run.replace(tzinfo=UTC)
    assert next_run > datetime.now(UTC)
    assert set(refreshed.metadata_json.get("drafted_message_ids") or []) == {
        "msg-1",
        "msg-2",
    }

    notifs = verify_db.execute(select(UserNotification)).scalars().all()
    assert len(notifs) == 1
    assert notifs[0].event_domain == "briefing"
    assert "2 reply drafts prepared" in notifs[0].message

    # Force schedule due again and re-run with the exact same messages:
    # durable message_id dedupe must prevent duplicate drafts.
    refreshed.next_run_at = datetime.now(UTC) - timedelta(minutes=1)
    verify_db.commit()
    verify_db.close()

    with (
        patch(
            "app.deepspace.workers.schedules.get_session_factory",
            return_value=session_factory,
        ),
        patch(
            "app.deepspace.workers.schedules.build_live_daily_briefing",
            side_effect=fake_build_live_briefing,
        ),
        patch(
            "app.deepspace.workers.schedules.InboxCalendarService",
            FakeInboxService,
        ),
        patch(
            "app.automations.services.notifications.publish_proactive_alert",
            side_effect=fake_publish_alert,
        ),
    ):
        dispatched_again = dispatch_briefing_schedules()

    assert dispatched_again == 1
    assert len(created_drafts) == 2  # No duplicates created on repeat run.


def test_dispatch_briefing_schedules_skips_paused_schedule():
    session_factory = _worker_session_factory()
    db = session_factory()
    schedule = DeepSpaceSchedule(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        conversation_id=None,
        name="Paused Briefing",
        prompt="Run briefing.",
        kind="daily_briefing",
        interval_minutes=1440,
        status="paused",
        next_run_at=datetime.now(UTC) - timedelta(hours=2),
        metadata_json={"kind": "daily_briefing"},
    )
    db.add(schedule)
    db.commit()
    db.close()

    with (
        patch(
            "app.deepspace.workers.schedules.get_session_factory",
            return_value=session_factory,
        ),
        patch(
            "app.deepspace.workers.schedules.build_live_daily_briefing",
        ) as mock_briefing,
    ):
        dispatched = dispatch_briefing_schedules()

    assert dispatched == 0
    mock_briefing.assert_not_called()

    verify_db = session_factory()
    notifs = verify_db.execute(select(UserNotification)).scalars().all()
    assert notifs == []
    verify_db.close()


def test_compute_next_briefing_run_at_uses_local_morning_time():
    # 2026-01-15 06:00 UTC is 07:00 Europe/Berlin (CET = UTC+1) -> next 08:00 local is 07:00 UTC same day.
    now_before = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)
    nxt = compute_next_briefing_run_at(
        now_before,
        1440,
        {"timezone": "Europe/Berlin", "run_time": "08:00"},
    )
    assert nxt == datetime(2026, 1, 15, 7, 0, tzinfo=UTC)

    # 2026-01-15 07:30 UTC is 08:30 Europe/Berlin -> rolls to next day 08:00 local (07:00 UTC).
    now_after = datetime(2026, 1, 15, 7, 30, tzinfo=UTC)
    nxt_tomorrow = compute_next_briefing_run_at(
        now_after,
        1440,
        {"timezone": "Europe/Berlin", "run_time": "08:00"},
    )
    assert nxt_tomorrow == datetime(2026, 1, 16, 7, 0, tzinfo=UTC)

    # Without run_time, falls back to now + interval_minutes.
    fallback = compute_next_briefing_run_at(now_before, 120, {})
    assert fallback == now_before + timedelta(minutes=120)
