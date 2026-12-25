"""DB-free unit tests for automation cadence and event-filter logic."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.automations.services.service import (
    AutomationService,
    _get_path,
    _parse_owner_id,
)
from app.core.errors import ApiError


def _service() -> AutomationService:
    return AutomationService.__new__(AutomationService)


def test_compute_next_run_interval():
    svc = _service()
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=UTC)
    next_at = svc.compute_next_run(
        cadence="interval",
        interval_seconds=300,
        timezone_name="UTC",
        run_time=None,
        weekday=None,
        now=now,
    )
    assert next_at == datetime(2026, 12, 20, 10, 5, 0, tzinfo=UTC)


def test_compute_next_run_hourly():
    svc = _service()
    now = datetime(2026, 12, 20, 10, 15, 0, tzinfo=UTC)
    next_at = svc.compute_next_run(
        cadence="hourly",
        interval_seconds=None,
        timezone_name="UTC",
        run_time=None,
        weekday=None,
        now=now,
    )
    assert next_at == datetime(2026, 12, 20, 11, 0, 0, tzinfo=UTC)


def test_compute_next_run_daily():
    svc = _service()
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=UTC)
    next_at = svc.compute_next_run(
        cadence="daily",
        interval_seconds=None,
        timezone_name="UTC",
        run_time="09:00",
        weekday=None,
        now=now,
    )
    assert next_at == datetime(2026, 12, 21, 9, 0, 0, tzinfo=UTC)


def test_compute_next_run_weekly():
    svc = _service()
    # Sunday 2026-12-20, weekday=1 (Monday), next Monday at 09:00 (2 days ahead)
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=UTC)
    next_at = svc.compute_next_run(
        cadence="weekly",
        interval_seconds=None,
        timezone_name="UTC",
        run_time="09:00",
        weekday=1,
        now=now,
    )
    assert next_at == datetime(2026, 12, 22, 9, 0, 0, tzinfo=UTC)


def test_compute_next_run_invalid_timezone():
    svc = _service()
    with pytest.raises(ApiError):
        svc.compute_next_run(
            cadence="daily",
            interval_seconds=None,
            timezone_name="Not/AZone",
            run_time="09:00",
            weekday=None,
        )


def test_match_event_filter_all():
    svc = _service()
    payload = {"status": "completed", "user": {"id": "u1"}}
    assert (
        svc.match_event_filter(
            event_filter={
                "match": "all",
                "rules": [
                    {"field": "status", "operator": "equals", "value": "completed"},
                    {"field": "user.id", "operator": "equals", "value": "u1"},
                ],
            },
            payload=payload,
        )
        is True
    )


def test_match_event_filter_any_one_matches():
    svc = _service()
    payload = {"status": "failed"}
    assert (
        svc.match_event_filter(
            event_filter={
                "match": "any",
                "rules": [
                    {"field": "status", "operator": "equals", "value": "completed"},
                    {"field": "status", "operator": "equals", "value": "failed"},
                ],
            },
            payload=payload,
        )
        is True
    )


def test_match_event_filter_contains():
    svc = _service()
    payload = {"message": "hello world"}
    assert (
        svc.match_event_filter(
            event_filter={
                "match": "all",
                "rules": [{"field": "message", "operator": "contains", "value": "world"}],
            },
            payload=payload,
        )
        is True
    )


def test_match_event_filter_exists():
    svc = _service()
    payload = {"status": "completed"}
    assert (
        svc.match_event_filter(
            event_filter={
                "match": "all",
                "rules": [{"field": "status", "operator": "exists"}],
            },
            payload=payload,
        )
        is True
    )
    assert (
        svc.match_event_filter(
            event_filter={
                "match": "all",
                "rules": [{"field": "missing", "operator": "not_exists"}],
            },
            payload=payload,
        )
        is True
    )


def test_match_event_filter_no_rules_matches():
    svc = _service()
    assert svc.match_event_filter(event_filter={"match": "all", "rules": []}, payload={}) is True
    assert svc.match_event_filter(event_filter=None, payload={}) is True


def test_get_path():
    assert _get_path({"a": {"b": 1}}, "a.b") == 1
    assert _get_path({"a": {"b": 1}}, "a.c") is None
    assert _get_path({"a": 1}, "a.b") is None


def test_parse_owner_id():
    assert _parse_owner_id(
        "averqel:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    ) == (
        __import__("uuid").UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        __import__("uuid").UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
    )
    assert _parse_owner_id("averqel:not-a-uuid:not-a-uuid") is None
    assert _parse_owner_id("not-averqel:abc:def") is None
    assert _parse_owner_id("") is None


def test_verify_composio_signature_accepts_valid_and_rejects_tampered():
    import base64
    import hashlib
    import hmac
    import time

    from app.automations.services.service import verify_composio_signature

    secret = "whsec_unit-secret"
    webhook_id = "msg_1"
    timestamp = str(int(time.time()))
    raw = '{"id":"msg_1"}'
    expected = base64.b64encode(
        hmac.new(
            secret.encode(), f"{webhook_id}.{timestamp}.{raw}".encode(), hashlib.sha256
        ).digest()
    ).decode()
    assert verify_composio_signature(
        secret=secret,
        webhook_id=webhook_id,
        webhook_timestamp=timestamp,
        webhook_signature=f"v1,{expected}",
        raw_payload=raw,
    )
    assert not verify_composio_signature(
        secret=secret,
        webhook_id=webhook_id,
        webhook_timestamp=timestamp,
        webhook_signature=f"v1,{expected}",
        raw_payload='{"id":"msg_2"}',
    )
    assert not verify_composio_signature(
        secret=secret,
        webhook_id=webhook_id,
        webhook_timestamp=str(int(time.time()) - 10_000),
        webhook_signature=f"v1,{expected}",
        raw_payload=raw,
    )


def test_speech_text_for_webhook_completion_is_natural():
    from types import SimpleNamespace

    from app.automations.services.notifications import build_speech_text

    automation = SimpleNamespace(name="Slack reporter", target_product="query")
    run = SimpleNamespace(trigger_source="webhook")
    text = build_speech_text(automation=automation, run=run, status="completed")
    assert "Slack reporter" in text
    assert "finished successfully" in text
    assert "Query" in text

    failed = build_speech_text(automation=automation, run=run, status="failed")
    assert "ran into a problem" in failed


def test_execute_deepspace_shares_automation_run_request_id(monkeypatch):
    import uuid as uuid_module
    from types import SimpleNamespace

    from app.automations.workers import tasks as automation_tasks

    captured: dict = {}

    class _FakeTask:
        @staticmethod
        def delay(**kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(automation_tasks, "run_deepspace_task", _FakeTask)

    automation_id = uuid_module.uuid4()
    conversation_id = uuid_module.uuid4()
    automation = SimpleNamespace(id=automation_id, name="Research", target_prompt="Research X")
    auth = SimpleNamespace(tenant_id=uuid_module.uuid4(), user_id=uuid_module.uuid4())
    automation_tasks._execute_deepspace(
        session=None,
        settings=None,
        auth=auth,
        automation=automation,
        conversation_id=conversation_id,
        run_request_id=f"automation-{automation_id}-fixed",
    )
    assert captured["client_request_id"] == f"automation-{automation_id}-fixed"
    assert captured["conversation_id"] == str(conversation_id)
