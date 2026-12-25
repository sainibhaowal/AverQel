"""Unit tests for auto-created DeepSpace sessions and proactive Aevora alerts."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from app.auth.dependencies import AuthContext
from app.automations.schemas import AutomationCreate
from app.automations.services.notifications import (
    generate_proactive_speech,
    publish_proactive_alert,
)
from app.automations.services.service import AutomationService
from app.core.errors import ApiError

pytestmark = pytest.mark.unit_no_db


def _make_auth() -> AuthContext:
    return AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset({"user"}),
        permissions=frozenset({"user"}),
        token_id="test",
    )


def test_validate_target_conversation_allows_missing_deepspace_id() -> None:
    svc = AutomationService(MagicMock(), MagicMock())
    payload = AutomationCreate(
        name="Inbox Summary",
        trigger_kind="event",
        target_product="deepspace",
        target_prompt="Summarize incoming emails",
        trigger_slug="GMAIL_NEW_GMAIL_MESSAGE",
        connected_account_id="acct-1",
    )
    svc._validate_target_conversation(_make_auth(), payload)


def test_validate_target_conversation_still_requires_aevora_session() -> None:
    svc = AutomationService(MagicMock(), MagicMock())
    payload = AutomationCreate(
        name="Voice Alert",
        trigger_kind="time",
        cadence="daily",
        run_time="09:00",
        target_product="aevora",
        target_prompt="Read my agenda",
    )
    with pytest.raises(ApiError, match="Aevora session"):
        svc._validate_target_conversation(_make_auth(), payload)


def test_create_deepspace_automation_auto_creates_linked_conversation() -> None:
    auth = _make_auth()
    db = MagicMock()
    svc = AutomationService(db, MagicMock())
    fake_conv = MagicMock()
    fake_conv.id = uuid.uuid4()

    payload = AutomationCreate(
        name="Email Summaries",
        trigger_kind="event",
        target_product="deepspace",
        target_prompt="Summarize this email",
        trigger_slug="GMAIL_NEW_GMAIL_MESSAGE",
        connected_account_id="acct-gmail",
    )

    with (
        patch.object(svc, "_set_owner_context"),
        patch.object(svc, "_validate_automation_fields"),
        patch.object(svc, "ensure_deepspace_conversation", return_value=fake_conv) as mock_ensure,
    ):
        automation = svc.create_automation(auth=auth, payload=payload)

    mock_ensure.assert_called_once_with(auth=auth, automation_name="Email Summaries")
    assert automation.target_conversation_id == fake_conv.id
    assert automation.status == "pending_confirmation"
    assert automation.confirmation_state == "pending_confirmation"


def test_generate_proactive_speech_prefers_dynamic_llm_output() -> None:
    with patch(
        "app.automations.services.notifications._generate_speech_with_llm",
        return_value="Your boss just emailed and I put a quick summary inside DeepSpace for you.",
    ) as mock_llm:
        text = generate_proactive_speech(
            db=MagicMock(),
            settings=MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            event_kind="automation_completed",
            title="Boss Emails",
            context_details="Triggered by Gmail webhook",
            destination="DeepSpace",
        )
    mock_llm.assert_called_once()
    assert text == "Your boss just emailed and I put a quick summary inside DeepSpace for you."


def test_generate_proactive_speech_falls_back_gracefully_on_llm_error() -> None:
    with patch(
        "app.automations.services.notifications._generate_speech_with_llm",
        side_effect=RuntimeError("no voice provider"),
    ):
        text = generate_proactive_speech(
            db=MagicMock(),
            settings=MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            event_kind="proactive_todo_due",
            title="Ship Q4 deck",
            context_details="This urgent-priority task is due within the next 2 hours",
            destination="Todos",
        )
    assert "Ship Q4 deck" in text
    assert "Todos" in text


def test_publish_proactive_alert_emits_speech_href_and_conversation_id() -> None:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    with (
        patch(
            "app.automations.services.notifications.generate_proactive_speech",
            return_value="Your daily briefing is ready to check.",
        ),
        patch("app.automations.services.notifications.get_redis_client", return_value=MagicMock()),
        patch("app.automations.services.notifications.publish_event_sync") as mock_publish,
    ):
        publish_proactive_alert(
            tenant_id=tenant_id,
            user_id=user_id,
            event_type="proactive_daily_briefing",
            title="Daily Briefing",
            context_details="2 urgent tasks due today",
            destination="Daily Briefing",
            href="/dashboard/briefing",
            conversation_id=conv_id,
        )
    mock_publish.assert_called_once()
    kwargs = mock_publish.call_args.kwargs
    assert kwargs["tenant_id"] == tenant_id
    assert kwargs["user_id"] == user_id
    assert kwargs["event_type"] == "proactive_daily_briefing"
    assert kwargs["resource"] == "automations"
    assert kwargs["data"]["speech_text"] == "Your daily briefing is ready to check."
    assert kwargs["data"]["href"] == "/dashboard/briefing"
    assert kwargs["data"]["conversation_id"] == str(conv_id)


def test_draft_with_optional_llm_refines_and_falls_back() -> None:
    from app.automations.services.drafter import draft_automation_with_optional_llm

    with patch(
        "app.automations.services.drafter._try_refine_draft_with_llm",
        return_value={
            "draft": {"name": "Finance Invoices", "trigger_kind": "event"},
            "source": "llm",
            "needs_confirmation": True,
            "explanation": "Refined by LLM",
            "warnings": [],
            "matched_trigger": None,
            "matched_account": None,
        },
    ):
        refined = draft_automation_with_optional_llm(
            "watch for invoices from finance",
            db=MagicMock(),
            settings=MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
        )
    assert refined["source"] == "llm"
    assert refined["draft"]["name"] == "Finance Invoices"

    with patch(
        "app.automations.services.drafter._try_refine_draft_with_llm",
        side_effect=RuntimeError("llm unavailable"),
    ):
        fallback = draft_automation_with_optional_llm(
            "Every day at 9:00 am, review open todos",
            db=MagicMock(),
            settings=MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
        )
    assert fallback["source"] == "deterministic"
    assert fallback["draft"]["cadence"] == "daily"


def test_parse_event_start_and_meeting_beat_schedule() -> None:
    from app.automations.workers.tasks import _parse_event_start
    from app.infra.worker.celery_app import celery_app

    assert _parse_event_start({"start": {"dateTime": "2026-12-20T17:30:00Z"}}) is not None
    assert _parse_event_start({"start_time": "2026-12-20T17:30:00+01:00"}) is not None
    assert _parse_event_start({"start": "not-a-date"}) is None
    assert "automations-check-proactive-meetings" in celery_app.conf.beat_schedule
    assert celery_app.conf.task_routes["automations.check_proactive_meetings"] == {
        "queue": "deepspace"
    }
