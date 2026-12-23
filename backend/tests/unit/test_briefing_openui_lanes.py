"""Unit tests for smart parallel Daily Briefing lane planning and namespace-safe merging."""

from __future__ import annotations

import pytest

from app.workspace.briefing_openui.lanes import (
    build_lane_messages,
    merge_lane_programs,
    namespace_lane_code,
    plan_briefing_lanes,
)

pytestmark = pytest.mark.unit_no_db


def test_plan_briefing_lanes_skips_missing_data_cleanly() -> None:
    snapshot = {
        "greeting": "Good morning",
        "summary": "Calm day",
        "stats": {
            "open_todos": 0,
            "overdue_todos": 0,
            "due_today_todos": 0,
            "unread_notifications": 0,
            "active_schedules": 0,
            "pinned_items": 0,
        },
        "recent_emails": [],
        "top_todos": [],
        "upcoming_events": [],
        "unread_notifications": [],
        "active_schedules": [],
        "recent_pins": [],
    }
    active, skipped = plan_briefing_lanes(snapshot)
    assert [lane.id for lane in active] == ["summary"]
    skipped_ids = {s["id"] for s in skipped}
    assert skipped_ids == {
        "inbox",
        "tasks",
        "calendar",
        "analytics",
        "alerts_schedules",
        "pins",
        "focus_plan",
        "automations_activity",
        "memory_context",
        "drafts_ready",
        "weather",
        "news",
        "discover",
    }


def test_plan_briefing_lanes_orders_by_urgency_and_signal() -> None:
    snapshot = {
        "greeting": "Good morning",
        "summary": "Busy day",
        "stats": {
            "open_todos": 3,
            "overdue_todos": 2,
            "due_today_todos": 1,
            "unread_notifications": 5,
            "active_schedules": 1,
            "pinned_items": 1,
        },
        "recent_emails": [{"id": "e1", "subject": "Hello", "from": "a@b.com"}],
        "top_todos": [{"id": "t1", "title": "Fix prod", "priority": "urgent"}],
        "upcoming_events": [{"id": "ev1", "summary": "Standup"}],
        "unread_notifications": [{"id": "n1", "title": "Alert"}],
        "active_schedules": [{"id": "s1", "name": "Daily"}],
        "recent_pins": [{"id": "p1", "title": "Note"}],
        "automations": [{"id": "a1", "name": "Auto", "status": "pending_confirmation"}],
        "memories": [{"id": "m1", "key": "focus", "value": "Ship v2"}],
        "drafts_ready": {"count": 2, "message_ids": ["m1", "m2"]},
        "weather": {"city": "Berlin, Germany", "temp_c": 12},
        "news": [{"title": "Headline", "url": "https://example.com"}],
        "discover": [{"title": "Story", "url": "https://example.com/2"}],
    }
    active, skipped = plan_briefing_lanes(snapshot)
    assert skipped == []
    # Summary is always pinned first; all 14 lanes active!
    ids = [lane.id for lane in active]
    assert len(ids) == 14
    assert ids[0] == "summary"
    assert ids.index("tasks") < ids.index("pins")
    assert "focus_plan" in ids
    assert "weather" in ids
    assert "news" in ids
    assert "discover" in ids
    assert "automations_activity" in ids
    assert "memory_context" in ids
    assert "drafts_ready" in ids


def test_namespace_lane_code_prevents_variable_collisions_and_preserves_strings() -> None:
    raw = """```openui
root = CardSection("Inbox", "2", [list1])
list1 = EmailListBlock([{"id": "1", "subject": "root = fake inside string"}])
```"""
    rewritten, root_var = namespace_lane_code(raw, "ln_em")
    assert root_var == "ln_em_root"
    assert "ln_em_root = CardSection(" in rewritten
    assert "[ln_em_list1]" in rewritten
    assert '"root = fake inside string"' in rewritten
    assert "```" not in rewritten


def test_namespace_lane_code_normalizes_card_section_children_and_excess_args() -> None:
    single = 'root = CardSection("Tasks", "1", todoList)\ntodoList = TodoListBlock([])'
    rewritten_single, _ = namespace_lane_code(single, "ln_td")
    assert 'ln_td_root = CardSection("Tasks", "1", [ln_td_todoList])' in rewritten_single

    excess = (
        'root = CardSection("Alerts", "2", notifList, schedList)\n'
        "notifList = NotificationListBlock([])\n"
        "schedList = ScheduleListBlock([])"
    )
    rewritten_excess, _ = namespace_lane_code(excess, "ln_al")
    assert (
        'ln_al_root = CardSection("Alerts", "2", [ln_al_notifList, ln_al_schedList])'
        in rewritten_excess
    )


def test_namespace_lane_code_strips_named_arg_labels_but_keeps_object_keys() -> None:
    raw = (
        'root = CardSection(title: "Tasks", badge: "1", children: '
        '[TodoListBlock(items: [{id: "t1", title: "Ship it"}]), '
        'ProgressListBlock(title: "Mix", items: [{label: "Med", value: 1}])])'
    )
    rewritten, root_var = namespace_lane_code(raw, "ln_td")
    assert root_var == "ln_td_root"
    assert (
        'CardSection("Tasks", "1", [TodoListBlock([{id: "t1", title: "Ship it"}]), ProgressListBlock("Mix", [{label: "Med", value: 1}])])'
        in rewritten
    )
    assert "items:" not in rewritten
    assert "children:" not in rewritten


def test_merge_lane_programs_creates_valid_root_and_footer_links() -> None:
    snapshot = {
        "greeting": "Hi",
        "summary": "Test",
        "stats": {
            "open_todos": 1,
            "overdue_todos": 0,
            "due_today_todos": 0,
            "unread_notifications": 1,
            "active_schedules": 0,
            "pinned_items": 0,
        },
        "recent_emails": [{"id": "e1", "subject": "S", "from": "a@b.com"}],
        "top_todos": [],
        "upcoming_events": [],
        "unread_notifications": [],
        "active_schedules": [],
        "recent_pins": [],
    }
    active, _ = plan_briefing_lanes(snapshot)
    outputs = {
        "summary": ('ln_sum_root = HeroBanner("Hi", "Test")', "ln_sum_root"),
        "inbox": ('ln_em_root = CardSection("Inbox", "", [])', "ln_em_root"),
    }
    merged = merge_lane_programs(active, outputs)
    assert merged.startswith("root = BriefingPage([ln_sum_root, ln_em_root, _bf_footer_links])")
    assert "ActionLinks" in merged


def test_build_lane_messages_scopes_prompt_to_lane_only() -> None:
    snapshot = {
        "greeting": "Hi",
        "summary": "Test",
        "stats": {
            "open_todos": 0,
            "overdue_todos": 0,
            "due_today_todos": 0,
            "unread_notifications": 0,
            "active_schedules": 0,
            "pinned_items": 0,
        },
        "recent_emails": [{"id": "e1", "subject": "Offer", "from": "hr@acme.com"}],
        "top_todos": [],
        "upcoming_events": [],
        "unread_notifications": [],
        "active_schedules": [],
        "recent_pins": [],
    }
    active, _ = plan_briefing_lanes(snapshot)
    inbox_lane = next(lane for lane in active if lane.id == "inbox")
    msgs = build_lane_messages(inbox_lane)
    assert "EmailListBlock" in msgs[0]["content"]
    assert "CalendarHeatmapBlock" not in msgs[0]["content"]
    assert "Offer" in msgs[1]["content"]


def test_extract_hd_thumbnail_decodes_brave_proxy_and_upgrades_bing() -> None:
    import base64

    from app.workspace.briefing_openui.enrichment import (
        _clean_source_domain,
        _extract_hd_thumbnail,
        _is_valid_http_url,
    )

    orig = "https://media.npr.org/include/images/facebook-default-wide-s1400-c85.jpg"
    b64 = base64.urlsafe_b64encode(orig.encode()).decode().rstrip("=")
    chunked_b64 = "/".join(b64[i : i + 16] for i in range(0, len(b64), 16))
    brave_proxy = f"https://imgs.search.brave.com/abc/rs:fit:200:200:1:0/g:ce/{chunked_b64}"
    assert _extract_hd_thumbnail(brave_proxy, "") == orig

    bing_thumb = "https://www.bing.com//th?id=ONUT.123&pid=News&w=234&h=132&c=14&rs=2&qlt=90"
    upgraded = _extract_hd_thumbnail(bing_thumb, "")
    assert "bing.com/th?" in upgraded
    assert "w=800" in upgraded
    assert "h=450" in upgraded

    assert _clean_source_domain("https://www.apnews.com/article/test") == "apnews.com"
    assert _is_valid_http_url("https://apnews.com/article/test") is True
    assert _is_valid_http_url("http:///go/v1/broken") is False
