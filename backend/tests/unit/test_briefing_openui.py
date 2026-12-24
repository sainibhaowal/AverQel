"""Unit tests for the dedicated multi-lane Daily Briefing OpenUI Lang service."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.workspace.briefing_openui.prompt import (
    build_briefing_openui_messages,
    compact_briefing_snapshot,
)
from app.workspace.briefing_openui.service import stream_briefing_openui_events

pytestmark = pytest.mark.unit_no_db


def _make_auth() -> SimpleNamespace:
    return SimpleNamespace(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        roles=["owner"],
        token_id="tok-1",
    )


def _sample_briefing() -> dict:
    return {
        "greeting": "Good morning",
        "summary": "2 open tasks and 1 unread notification.",
        "active_persona": {"name": "Executive Assistant"},
        "stats": {"open_todos": 2, "overdue_todos": 0, "unread_notifications": 1},
        "connected_sources": ["Gmail"],
        "top_todos": [
            {
                "id": "t1",
                "title": "Ship briefing",
                "priority": "high",
                "status": "pending",
                "due_at": None,
            },
        ],
        "unread_notifications": [
            {"id": "n1", "title": "Run complete", "message": "Done", "count": 2},
        ],
        "active_schedules": [],
        "recent_pins": [],
        "recent_emails": [
            {
                "id": "m1",
                "subject": "Q4 Update",
                "from": "boss@example.com",
                "snippet": "Please review",
            },
        ],
        "upcoming_events": [],
    }


def test_compact_briefing_snapshot_bounds_and_preserves_fields() -> None:
    briefing = _sample_briefing()
    briefing["top_todos"] = [
        {"id": f"t{i}", "title": "x" * 300, "priority": "medium", "status": "pending"}
        for i in range(20)
    ]
    snapshot = compact_briefing_snapshot(briefing)
    assert snapshot["greeting"] == "Good morning"
    assert snapshot["active_persona"] == {"name": "Executive Assistant"}
    assert len(snapshot["top_todos"]) == 12
    assert len(snapshot["top_todos"][0]["title"]) == 180


def test_compact_briefing_snapshot_cleans_dict_email_snippet() -> None:
    briefing = _sample_briefing()
    briefing["recent_emails"] = [
        {
            "id": "m1",
            "subject": "Job",
            "from": "a@b.com",
            "snippet": "{'body': 'Hello from Universal Music'}",
        },
        {"id": "m2", "subject": "News", "from": "c@d.com", "snippet": {"body": "Direct dict body"}},
    ]
    snapshot = compact_briefing_snapshot(briefing)
    assert snapshot["recent_emails"][0]["snippet"] == "Hello from Universal Music"
    assert snapshot["recent_emails"][1]["snippet"] == "Direct dict body"


def test_build_briefing_openui_messages_prefers_library_prompt() -> None:
    msgs = build_briefing_openui_messages(
        briefing=_sample_briefing(),
        library_prompt="CUSTOM_LIBRARY_SPEC_V1",
    )
    assert len(msgs) == 2
    assert "CUSTOM_LIBRARY_SPEC_V1" in msgs[0]["content"]
    parsed = json.loads(msgs[1]["content"].split("\n", 1)[1])
    assert parsed["stats"]["open_todos"] == 2


@pytest.mark.asyncio
async def test_stream_briefing_openui_no_provider_emits_meta_and_error() -> None:
    selection = SimpleNamespace(candidates=[])
    with (
        patch(
            "app.workspace.briefing_openui.service.build_live_daily_briefing",
            new=AsyncMock(return_value=_sample_briefing()),
        ),
        patch(
            "app.workspace.briefing_openui.service.enrich_briefing_snapshot",
            new=AsyncMock(side_effect=lambda *, snapshot, **_kw: snapshot),
        ),
        patch("app.workspace.briefing_openui.service.ProviderSelectionService") as mock_sel_cls,
    ):
        mock_sel_cls.return_value.resolve_chat.return_value = selection
        events = [
            e
            async for e in stream_briefing_openui_events(
                db=MagicMock(),
                auth=_make_auth(),  # type: ignore[arg-type]
                library_prompt="LIB",
            )
        ]

    joined = "".join(events)
    assert "event: meta" in joined
    assert "no_chat_provider" in joined


@pytest.mark.asyncio
async def test_stream_briefing_openui_runs_lanes_in_parallel_and_persists_to_db() -> None:
    candidate = SimpleNamespace(
        provider_type="nvidia-nim",
        model_name="nvidia/nemotron-3.5-super-vl-120b-a12b",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key="test-key",
        metadata={},
    )
    selection = SimpleNamespace(candidates=[candidate])

    async def fake_lane(*, lane, candidate, settings):  # noqa: ARG001
        return (
            lane.id,
            f'{lane.prefix}_root = CardSection("{lane.label}", "", [])',
            f"{lane.prefix}_root",
            "ready",
        )

    with (
        patch(
            "app.workspace.briefing_openui.service.build_live_daily_briefing",
            new=AsyncMock(return_value=_sample_briefing()),
        ),
        patch(
            "app.workspace.briefing_openui.service.enrich_briefing_snapshot",
            new=AsyncMock(side_effect=lambda *, snapshot, **_kw: snapshot),
        ),
        patch("app.workspace.briefing_openui.service.ProviderSelectionService") as mock_sel_cls,
        patch(
            "app.workspace.briefing_openui.service._generate_single_lane",
            side_effect=fake_lane,
        ) as mock_lane,
        patch(
            "app.workspace.briefing_openui.service.upsert_briefing_snapshot",
            return_value={"generated_at": "2026-12-22T20:00:00+00:00"},
        ) as mock_upsert,
    ):
        mock_sel_cls.return_value.resolve_chat.return_value = selection
        events = [
            e
            async for e in stream_briefing_openui_events(
                db=MagicMock(),
                auth=_make_auth(),  # type: ignore[arg-type]
                library_prompt="LIB",
            )
        ]

    # Sample briefing activates summary, focus_plan, inbox, tasks, analytics, alerts_schedules -> 6 active lanes
    assert mock_lane.call_count == 6
    mock_upsert.assert_called_once()
    joined = "".join(events)
    assert "event: meta" in joined
    assert "event: lane" in joined
    assert "event: done" in joined
    assert "2026-12-22T20:00:00+00:00" in joined
    assert '"status": "skipped"' in joined
