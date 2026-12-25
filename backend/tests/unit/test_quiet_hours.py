"""Unit tests for user-local quiet hours evaluation and proactive gating."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from app.automations.services.notifications import publish_proactive_alert, publish_run_event
from app.notifications.schemas.notifications import NotificationPreferenceUpdate
from app.notifications.services.quiet_hours import (
    DEFAULT_QUIET_HOURS,
    QuietHoursConfig,
    build_quiet_hours_status,
    config_from_preference,
    is_in_quiet_hours,
    next_quiet_hours_start,
    quiet_hours_end_after,
    should_suppress_for_quiet_hours,
)

pytestmark = pytest.mark.unit_no_db


def test_default_quiet_hours_spans_22_to_08_across_midnight() -> None:
    cfg = DEFAULT_QUIET_HOURS
    assert cfg.enabled is True
    assert cfg.start_hour == 22
    assert cfg.end_hour == 8
    assert cfg.urgent_breakthrough is True

    assert is_in_quiet_hours(cfg, datetime(2026, 6, 1, 21, 59, tzinfo=UTC)) is False
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 1, 22, 0, tzinfo=UTC)) is True
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 2, 3, 30, tzinfo=UTC)) is True
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 2, 7, 59, tzinfo=UTC)) is True
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 2, 8, 0, tzinfo=UTC)) is False


def test_daytime_quiet_hours_window() -> None:
    cfg = QuietHoursConfig(enabled=True, start_hour=9, end_hour=17, timezone="UTC")
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 1, 8, 59, tzinfo=UTC)) is False
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 1, 9, 0, tzinfo=UTC)) is True
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 1, 16, 59, tzinfo=UTC)) is True
    assert is_in_quiet_hours(cfg, datetime(2026, 6, 1, 17, 0, tzinfo=UTC)) is False


def test_quiet_hours_respects_user_timezone() -> None:
    # 21:30 UTC in Europe/Berlin (CEST, UTC+2) is 23:30 local -> inside 22..08.
    cfg = QuietHoursConfig(enabled=True, start_hour=22, end_hour=8, timezone="Europe/Berlin")
    moment = datetime(2026, 6, 1, 21, 30, tzinfo=UTC)
    assert is_in_quiet_hours(cfg, moment) is True
    ends = quiet_hours_end_after(cfg, moment)
    # 08:00 CEST on 2026-06-02 is 06:00 UTC.
    assert ends == datetime(2026, 6, 2, 6, 0, tzinfo=UTC)


def test_next_quiet_hours_start_and_status_snapshot() -> None:
    cfg = QuietHoursConfig(enabled=True, start_hour=22, end_hour=8, timezone="UTC")
    daytime = datetime(2026, 6, 1, 14, 15, tzinfo=UTC)
    status = build_quiet_hours_status(cfg, daytime)
    assert status.active is False
    assert status.local_time == "14:15"
    assert status.ends_at is None
    assert status.next_change_at == datetime(2026, 6, 1, 22, 0, tzinfo=UTC)
    assert status.duration_hours == 10
    assert next_quiet_hours_start(cfg, daytime) == datetime(2026, 6, 1, 22, 0, tzinfo=UTC)


def test_disabled_quiet_hours_never_suppresses() -> None:
    cfg = QuietHoursConfig(enabled=False, start_hour=22, end_hour=8, timezone="UTC")
    assert (
        should_suppress_for_quiet_hours(
            cfg, urgency="routine", now=datetime(2026, 6, 1, 23, 0, tzinfo=UTC)
        )
        is False
    )


def test_urgent_breakthrough_controls_suppression() -> None:
    night = datetime(2026, 6, 1, 23, 30, tzinfo=UTC)
    allow_urgent = QuietHoursConfig(
        enabled=True, start_hour=22, end_hour=8, urgent_breakthrough=True, timezone="UTC"
    )
    block_urgent = QuietHoursConfig(
        enabled=True, start_hour=22, end_hour=8, urgent_breakthrough=False, timezone="UTC"
    )

    assert should_suppress_for_quiet_hours(allow_urgent, urgency="routine", now=night) is True
    assert should_suppress_for_quiet_hours(allow_urgent, urgency="urgent", now=night) is False
    assert should_suppress_for_quiet_hours(block_urgent, urgency="urgent", now=night) is True


def test_invalid_timezone_falls_back_to_utc() -> None:
    cfg = QuietHoursConfig(enabled=True, start_hour=22, end_hour=8, timezone="Invalid/Zone")
    status = build_quiet_hours_status(cfg, datetime(2026, 6, 1, 23, 0, tzinfo=UTC))
    assert status.timezone == "UTC"
    assert status.active is True


def test_schema_rejects_out_of_range_or_equal_quiet_hours() -> None:
    with pytest.raises(ValidationError):
        NotificationPreferenceUpdate(quiet_hours_start=24)
    with pytest.raises(ValidationError):
        NotificationPreferenceUpdate(quiet_hours_end=-1)
    with pytest.raises(ValidationError):
        NotificationPreferenceUpdate(quiet_hours_start=22, quiet_hours_end=22)


def test_config_from_preference_recovers_from_invalid_row_span() -> None:
    row = SimpleNamespace(
        quiet_hours_enabled=True,
        quiet_hours_start=10,
        quiet_hours_end=10,
        quiet_hours_urgent_breakthrough=False,
        timezone="UTC",
    )
    cfg = config_from_preference(row)  # type: ignore[arg-type]
    assert cfg.start_hour == 22
    assert cfg.end_hour == 8
    assert cfg.urgent_breakthrough is False


def test_publish_proactive_alert_suppressed_for_routine_in_quiet_hours() -> None:
    with (
        patch(
            "app.automations.services.notifications.get_user_quiet_hours",
            return_value=DEFAULT_QUIET_HOURS,
        ),
        patch(
            "app.automations.services.notifications.should_suppress_for_quiet_hours",
            return_value=True,
        ),
        patch("app.automations.services.notifications.publish_event_sync") as mock_pub,
    ):
        sent = publish_proactive_alert(
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            event_type="proactive_todo_due",
            title="Review notes",
            context_details="Due soon",
            db=MagicMock(),
            settings=MagicMock(),
            urgency="routine",
        )
    assert sent is False
    mock_pub.assert_not_called()


def test_publish_run_event_marks_failures_as_urgent() -> None:
    automation = SimpleNamespace(
        id=uuid.uuid4(),
        name="Nightly Report",
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        target_product="deepspace",
        target_conversation_id=None,
    )
    run = SimpleNamespace(id=uuid.uuid4(), trigger_source="beat", error="timeout")

    with (
        patch(
            "app.automations.services.notifications.get_user_quiet_hours",
            return_value=DEFAULT_QUIET_HOURS,
        ),
        patch(
            "app.automations.services.notifications.should_suppress_for_quiet_hours",
            return_value=False,
        ) as mock_suppress,
        patch(
            "app.automations.services.notifications.build_speech_text",
            return_value="Nightly Report failed.",
        ),
        patch("app.automations.services.notifications.get_redis_client"),
        patch("app.automations.services.notifications.publish_event_sync") as mock_pub,
    ):
        sent = publish_run_event(
            settings=MagicMock(),
            automation=automation,  # type: ignore[arg-type]
            run=run,  # type: ignore[arg-type]
            status="failed",
            db=MagicMock(),
        )
    assert sent is True
    mock_suppress.assert_called_once_with(DEFAULT_QUIET_HOURS, urgency="urgent")
    assert mock_pub.call_args.kwargs["data"]["urgency"] == "urgent"
