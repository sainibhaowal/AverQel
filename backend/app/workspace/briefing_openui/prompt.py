"""Prompt builder for Daily Briefing OpenUI Lang generation."""

from __future__ import annotations

import json
from typing import Any

_DEFAULT_FALLBACK_RULES = """You generate a live OpenUI Lang program for AverQel's Daily Briefing page.
Output ONLY valid OpenUI Lang variable assignments starting with `root = BriefingPage([...])`.
Use only these components:
- BriefingPage(children)
- HeroBanner(greeting, summary, persona)
- KpiRow(items)
- KpiCard(label, value, tone, hint)
- SectionGrid(columns, children)
- CardSection(title, badge, children)
- CalloutBanner(tone, title, message)
- TabsPanel(tabs)
- TabItem(id, label, children)
- TodoListBlock(items)
- EmailListBlock(items)
- CalendarListBlock(items)
- NotificationListBlock(items)
- ScheduleListBlock(items)
- PinListBlock(items)
- BarChartBlock(title, labels, values, seriesLabel)
- PieChartBlock(title, labels, values)
- DataTableBlock(title, headers, rows)
- MarkdownNote(text)
- ActionLinks(links)
"""

_BRIEFING_AUTHORING_GUIDANCE = """
Authoring rules for AverQel Daily Briefing:
1. Output ONLY valid OpenUI Lang statements (no markdown fences, no commentary before or after).
2. Always start with `root = BriefingPage([...])`.
3. Use ONLY real data from the JSON briefing snapshot provided by the user. Never invent emails, tasks, events, counts, or names.
4. Compose the layout dynamically to fit today's actual data:
   - Lead with `HeroBanner` (using the real greeting/summary and optional active persona name).
   - If there are urgent/overdue tasks, unread alerts, or live emails, highlight what needs action first using `CalloutBanner`, `EmailListBlock`, or `TodoListBlock`.
   - Use `KpiRow` with concise `KpiCard` items for the live stats (`stats`).
   - Use `BarChartBlock`, `HorizontalBarChartBlock`, `LineChartBlock`, `AreaChartBlock`, `PieChartBlock`, `RadialChartBlock`, `RadarChartBlock`, `FunnelChartBlock`, `SegmentedBarBlock`, `SingleStackedBarBlock`, `ScatterChartBlock`, `HeatmapChartBlock`, `CalendarHeatmapBlock`, `MiniSparklineBlock`, or `ProgressListBlock` freely to turn today's real stats, inbox senders, notifications, and priorities into visually rich infographic views.
   - Use `TabsPanel`, `AccordionBlock`, `TagRowBlock`, `DataTableBlock`, and `SectionGrid(2, [...])` to keep the briefing executive, scannable, and interactive.
   - Include `CalendarListBlock`, `NotificationListBlock`, `ScheduleListBlock`, and `PinListBlock` only where helpful (or note clearly when empty).
   - End with concise `ActionLinks` linking to `/dashboard/todos`, `/dashboard/inbox`, `/dashboard/pins`, `/dashboard/notifications`, or `/dashboard/automations`.
5. Keep labels short, scannable, and executive-friendly.
6. Preserve exact ISO 8601 timestamps for `due_at` and `next_run_at`, and pass full real details (subjects, senders, snippets, pin excerpts) rather than sparse stubs.
""".strip()


def _clean_text(value: Any, limit: int) -> str:
    """Extract readable plain text from str/dict MCP payloads (avoids \"{'body': '...'}\")."""
    if isinstance(value, dict):
        value = value.get("body") or value.get("snippet") or value.get("text") or ""
    text = str(value or "").strip()
    if text.startswith("{'body':") or text.startswith('{"body":'):
        try:
            import ast

            parsed = ast.literal_eval(text)
            if isinstance(parsed, dict) and parsed.get("body"):
                text = str(parsed["body"]).strip()
        except Exception:  # noqa: BLE001 - fall back to raw string
            pass
    return text[:limit]


def compact_briefing_snapshot(briefing: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded, JSON-serializable briefing snapshot safe for LLM prompts."""
    return {
        "greeting": str(briefing.get("greeting") or "Good day"),
        "summary": str(briefing.get("summary") or ""),
        "active_persona": (
            {"name": briefing["active_persona"].get("name")}
            if isinstance(briefing.get("active_persona"), dict)
            and briefing["active_persona"].get("name")
            else None
        ),
        "stats": dict(briefing.get("stats") or {}),
        "connected_sources": list(briefing.get("connected_sources") or []),
        "top_todos": [
            {
                "id": str(t.get("id") or ""),
                "title": str(t.get("title") or "")[:180],
                "priority": str(t.get("priority") or "medium"),
                "status": str(t.get("status") or "pending"),
                "due_at": t.get("due_at"),
            }
            for t in (briefing.get("top_todos") or [])[:12]
        ],
        "unread_notifications": [
            {
                "id": str(n.get("id") or ""),
                "title": str(n.get("title") or "")[:160],
                "message": str(n.get("message") or "")[:240],
                "count": n.get("count", 1),
            }
            for n in (briefing.get("unread_notifications") or [])[:10]
        ],
        "active_schedules": [
            {
                "id": str(s.get("id") or ""),
                "name": str(s.get("name") or "")[:120],
                "next_run_at": s.get("next_run_at"),
            }
            for s in (briefing.get("active_schedules") or [])[:8]
        ],
        "recent_pins": [
            {
                "id": str(p.get("id") or ""),
                "title": str(p.get("title") or "")[:160],
                "excerpt": str(p.get("excerpt") or "")[:240],
            }
            for p in (briefing.get("recent_pins") or [])[:8]
        ],
        "recent_emails": [
            {
                "id": str(e.get("id") or ""),
                "subject": _clean_text(e.get("subject"), 180),
                "from": _clean_text(e.get("from"), 160),
                "snippet": _clean_text(e.get("snippet"), 260),
                "date": e.get("date"),
            }
            for e in (briefing.get("recent_emails") or [])[:12]
        ],
        "upcoming_events": [
            {
                "id": str(ev.get("id") or ""),
                "summary": str(ev.get("summary") or "")[:180],
                "start": ev.get("start"),
                "end": ev.get("end"),
            }
            for ev in (briefing.get("upcoming_events") or [])[:10]
        ],
    }


def build_briefing_openui_snapshot_program(snapshot: dict[str, Any]) -> str:
    """Build an immediate, valid OpenUI Lang program from a real briefing snapshot.

    Emitted before the LLM finishes thinking so /dashboard/briefing renders real
    OpenUI components instantaneously instead of showing an empty loading box.
    """
    stats = snapshot.get("stats") or {}
    persona_name = ""
    if isinstance(snapshot.get("active_persona"), dict):
        persona_name = str(snapshot["active_persona"].get("name") or "")

    def q(value: Any) -> str:
        return json.dumps(str(value or ""), ensure_ascii=False)

    def j(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines: list[str] = [
        "root = BriefingPage([hero, kpis, grid1, grid2, links])",
        (
            f"hero = HeroBanner({q(snapshot.get('greeting') or 'Good day')}, "
            f"{q(snapshot.get('summary') or 'Live workspace snapshot loaded.')}, "
            f"{q(persona_name)})"
            if persona_name
            else f"hero = HeroBanner({q(snapshot.get('greeting') or 'Good day')}, "
            f"{q(snapshot.get('summary') or 'Live workspace snapshot loaded.')})"
        ),
        "kpis = KpiRow([k1, k2, k3, k4, k5, k6])",
        f'k1 = KpiCard("Open Tasks", {int(stats.get("open_todos", 0) or 0)}, "teal")',
        f'k2 = KpiCard("Overdue", {int(stats.get("overdue_todos", 0) or 0)}, "danger")',
        f'k3 = KpiCard("Due 24h", {int(stats.get("due_today_todos", 0) or 0)}, "warning")',
        f'k4 = KpiCard("Unread Alerts", {int(stats.get("unread_notifications", 0) or 0)}, "success")',
        f'k5 = KpiCard("Schedules", {int(stats.get("active_schedules", 0) or 0)}, "neutral")',
        f'k6 = KpiCard("Pinned Items", {int(stats.get("pinned_items", 0) or 0)}, "neutral")',
        "grid1 = SectionGrid(2, [emailsCard, todosCard])",
        'emailsCard = CardSection("Live Inbox Highlights", "", [emailsList])',
        f"emailsList = EmailListBlock({j(snapshot.get('recent_emails') or [])})",
        'todosCard = CardSection("Priority & Upcoming Todos", "", [todosList])',
        f"todosList = TodoListBlock({j(snapshot.get('top_todos') or [])})",
        "grid2 = SectionGrid(2, [alertsCard, calendarCard])",
        'alertsCard = CardSection("Unread Notifications", "", [alertsList])',
        f"alertsList = NotificationListBlock({j(snapshot.get('unread_notifications') or [])})",
        'calendarCard = CardSection("Upcoming Calendar Events", "", [calendarList])',
        f"calendarList = CalendarListBlock({j(snapshot.get('upcoming_events') or [])})",
        (
            "links = ActionLinks(["
            '{"label": "Open Todos", "href": "/dashboard/todos"}, '
            '{"label": "Open Inbox", "href": "/dashboard/inbox"}, '
            '{"label": "All Pins", "href": "/dashboard/pins"}, '
            '{"label": "Notifications", "href": "/dashboard/notifications"}'
            "])"
        ),
    ]
    return "\n".join(lines)


def build_briefing_openui_messages(
    *,
    briefing: dict[str, Any],
    library_prompt: str | None = None,
) -> list[dict[str, str]]:
    """Build system + user messages for OpenUI Lang Daily Briefing streaming."""
    lib_section = (library_prompt or "").strip() or _DEFAULT_FALLBACK_RULES
    # Cap caller-supplied library prompt to keep prompt budget bounded.
    if len(lib_section) > 40_000:
        lib_section = lib_section[:40_000]

    system_prompt = f"{lib_section}\n\n{_BRIEFING_AUTHORING_GUIDANCE}"
    snapshot = compact_briefing_snapshot(briefing)
    user_prompt = (
        "Build today's live AverQel Daily Briefing UI using OpenUI Lang from this exact data:\n"
        f"{json.dumps(snapshot, ensure_ascii=False, indent=2)}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
