"""Smart data-driven multi-lane planner and namespace-safe merger for Daily Briefing OpenUI Lang."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class BriefingLane:
    id: str
    label: str
    prefix: str
    score: int
    components: str
    data: dict[str, Any]
    guidance: str


_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=", re.MULTILINE)
_STRING_RE = re.compile(r'"(?:\\.|[^"\\])*"')


def _strip_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        nl = text.find("\n")
        if nl != -1:
            text = text[nl + 1 :]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


def _replace_outside_strings(text: str, mapping: dict[str, str]) -> str:
    """Replace whole-word variable identifiers outside double-quoted string literals."""
    if not mapping:
        return text
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + r")\b"
    )
    parts: list[str] = []
    pos = 0
    for match in _STRING_RE.finditer(text):
        segment = text[pos : match.start()]
        parts.append(pattern.sub(lambda m: mapping[m.group(1)], segment))
        parts.append(match.group(0))
        pos = match.end()
    parts.append(pattern.sub(lambda m: mapping[m.group(1)], text[pos:]))
    return "".join(parts)


def _split_top_level_args(args_str: str) -> list[str]:
    """Split comma-separated OpenUI Lang args respecting strings, [], {}, and ()."""
    args: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str = False
    esc = False
    for ch in args_str:
        if in_str:
            cur.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            cur.append(ch)
        elif ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        args.append("".join(cur).strip())
    return args


def _normalize_card_section_calls(code: str) -> str:
    """Ensure every CardSection call has exactly 3 args with children wrapped in [...]."""
    target = "CardSection("
    out: list[str] = []
    i = 0
    n = len(code)
    while i < n:
        idx = code.find(target, i)
        if idx == -1:
            out.append(code[i:])
            break
        out.append(code[i : idx + len(target)])
        start = idx + len(target)
        # Find matching closing parenthesis outside strings.
        depth = 1
        in_str = False
        esc = False
        j = start
        while j < n and depth > 0:
            ch = code[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
            j += 1
        if depth != 0:
            out.append(code[start:])
            break
        inner = code[start : j - 1]
        args = _split_top_level_args(inner)
        if len(args) >= 3:
            title_arg = args[0]
            badge_arg = args[1]
            rest = args[2:]
            if len(rest) == 1:
                child = rest[0].strip()
                children_expr = child if child.startswith("[") else f"[{child}]"
            else:
                flat = [
                    (
                        r.strip()[1:-1].strip()
                        if (r.strip().startswith("[") and r.strip().endswith("]"))
                        else r.strip()
                    )
                    for r in rest
                ]
                children_expr = f"[{', '.join(x for x in flat if x)}]"
            out.append(f"{title_arg}, {badge_arg}, {children_expr})")
        else:
            out.append(inner + ")")
        i = j
    return "".join(out)


_NAMED_ARG_PREFIX_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*[:=]\s*")


def _strip_named_args_in_calls(code: str) -> str:
    """Recursively strip JS/Python-style named arg labels (`items:`, `title=`) inside Component(...) calls.

    OpenUI Lang only accepts positional arguments; `{...}` object literal keys are preserved untouched.
    """
    out: list[str] = []
    i = 0
    n = len(code)
    in_str = False
    esc = False
    while i < n:
        ch = code[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        # Detect ComponentName(
        if ch == "(" and out:
            # Look back for a PascalCase component identifier.
            tail = "".join(out[-64:])
            m = re.search(r"([A-Z][A-Za-z0-9_]*)$", tail)
            if m:
                start = i + 1
                depth = 1
                s_in = False
                s_esc = False
                j = start
                while j < n and depth > 0:
                    c = code[j]
                    if s_in:
                        if s_esc:
                            s_esc = False
                        elif c == "\\":
                            s_esc = True
                        elif c == '"':
                            s_in = False
                    else:
                        if c == '"':
                            s_in = True
                        elif c == "(":
                            depth += 1
                        elif c == ")":
                            depth -= 1
                    j += 1
                if depth == 0:
                    inner = code[start : j - 1]
                    args = _split_top_level_args(inner)
                    cleaned_args: list[str] = []
                    for arg in args:
                        stripped = _NAMED_ARG_PREFIX_RE.sub("", arg.strip(), count=1)
                        cleaned_args.append(_strip_named_args_in_calls(stripped))
                    out.append("(" + ", ".join(cleaned_args) + ")")
                    i = j
                    continue
        out.append(ch)
        i += 1
    return "".join(out)


def namespace_lane_code(raw_code: str, prefix: str) -> tuple[str, str | None]:
    """Prefix all declared OpenUI Lang variables in a lane so merged lanes never collide."""
    cleaned = _normalize_card_section_calls(_strip_named_args_in_calls(_strip_fences(raw_code)))
    if not cleaned:
        return "", None

    declared: list[str] = []
    for match in _ASSIGN_RE.finditer(cleaned):
        name = match.group(1)
        if name not in declared:
            declared.append(name)

    if not declared:
        return "", None

    # Prefer explicit `root` or `lane`; otherwise use the first assigned variable.
    root_name = "root" if "root" in declared else "lane" if "lane" in declared else declared[0]
    mapping = {name: f"{prefix}_{name}" for name in declared}
    rewritten = _replace_outside_strings(cleaned, mapping)
    return rewritten, mapping[root_name]


def plan_briefing_lanes(
    snapshot: dict[str, Any],
) -> tuple[list[BriefingLane], list[dict[str, str]]]:
    """Plan active parallel lanes from real briefing data and skip empty lanes automatically."""
    stats = dict(snapshot.get("stats") or {})
    emails = list(snapshot.get("recent_emails") or [])
    todos = list(snapshot.get("top_todos") or [])
    events = list(snapshot.get("upcoming_events") or [])
    notifications = list(snapshot.get("unread_notifications") or [])
    schedules = list(snapshot.get("active_schedules") or [])
    pins = list(snapshot.get("recent_pins") or [])

    open_todos = int(stats.get("open_todos", 0) or 0)
    overdue_todos = int(stats.get("overdue_todos", 0) or 0)
    due_today = int(stats.get("due_today_todos", 0) or 0)
    unread_count = int(stats.get("unread_notifications", 0) or 0)
    sched_count = int(stats.get("active_schedules", 0) or 0)
    pin_count = int(stats.get("pinned_items", 0) or 0)

    # Summary lane is always pinned first at the top.
    summary_lane = BriefingLane(
        id="summary",
        label="Summary & KPIs",
        prefix="ln_sum",
        score=1000,
        components=(
            "BriefingPage(children)\n"
            "HeroBanner(greeting, summary, persona?)\n"
            "KpiRow(items)\n"
            'KpiCard(label, value, tone?: "neutral"|"teal"|"success"|"warning"|"danger", hint?)\n'
            'CalloutBanner(tone?: "info"|"warning"|"success"|"danger", title, message)\n'
            "TagRowBlock(tags: [{label, tone?}])"
        ),
        data={
            "greeting": snapshot.get("greeting"),
            "summary": snapshot.get("summary"),
            "active_persona": snapshot.get("active_persona"),
            "connected_sources": snapshot.get("connected_sources") or [],
            "stats": {
                "open_todos": open_todos,
                "overdue_todos": overdue_todos,
                "due_today_todos": due_today,
                "unread_notifications": unread_count,
                "active_schedules": sched_count,
                "pinned_items": pin_count,
                "recent_emails": len(emails),
                "upcoming_events": len(events),
            },
        },
        guidance=(
            "Output ONLY OpenUI Lang starting with `root = BriefingPage([hero, kpis, ...])`. "
            "Include HeroBanner, KpiRow with compact KpiCard items for the real stats, and an optional "
            "CalloutBanner + TagRowBlock only if something genuinely needs attention (e.g. overdue tasks or unread alerts)."
        ),
    )

    dynamic_lanes: list[BriefingLane] = []
    skipped: list[dict[str, str]] = []

    if emails:
        sender_counts: dict[str, int] = {}
        for em in emails:
            sender = str(em.get("from") or "Unknown").split("<")[0].strip() or "Unknown"
            sender_counts[sender] = sender_counts.get(sender, 0) + 1
        dynamic_lanes.append(
            BriefingLane(
                id="inbox",
                label="Inbox Highlights",
                prefix="ln_em",
                score=60 + min(len(emails) * 4, 40),
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "SectionGrid(columns, [children...])\n"
                    "EmailListBlock(items: [{id, subject, from?, snippet?}])\n"
                    "HorizontalBarChartBlock(title?, labels, values, seriesLabel?)\n"
                    "MarkdownNote(text)"
                ),
                data={"recent_emails": emails, "sender_counts": sender_counts},
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "You are rendering on a WIDE desktop canvas: if there are 2+ distinct senders, place "
                    "EmailListBlock and HorizontalBarChartBlock SIDE BY SIDE inside `SectionGrid(2, [...])` "
                    "instead of stacking them vertically. Preserve exact id, subject, from, and clean snippet."
                ),
            )
        )
    else:
        skipped.append({"id": "inbox", "label": "Inbox Highlights", "reason": "no_emails"})

    if todos:
        urgency_boost = overdue_todos * 25 + due_today * 15
        dynamic_lanes.append(
            BriefingLane(
                id="tasks",
                label="Tasks & Priorities",
                prefix="ln_td",
                score=55 + urgency_boost + min(len(todos) * 3, 25),
                components=(
                    "CardSection(title, badge?, children)\n"
                    "TodoListBlock(items: [{id, title, priority?, status?, due_at?}])\n"
                    "ProgressListBlock(title?, items: [{label, value, max?, note?}])\n"
                    "SingleStackedBarBlock(title?, labels, values)"
                ),
                data={
                    "top_todos": todos,
                    "open_todos": open_todos,
                    "overdue_todos": overdue_todos,
                    "due_today_todos": due_today,
                },
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "Show the real tasks in TodoListBlock (preserve exact ISO due_at). "
                    "If helpful, add a compact SingleStackedBarBlock or ProgressListBlock for priority/deadline mix."
                ),
            )
        )
    else:
        skipped.append({"id": "tasks", "label": "Tasks & Priorities", "reason": "no_todos"})

    if events:
        dynamic_lanes.append(
            BriefingLane(
                id="calendar",
                label="Calendar & Agenda",
                prefix="ln_cal",
                score=50 + min(len(events) * 6, 35),
                components=(
                    "CardSection(title, badge?, children)\n"
                    "CalendarListBlock(items: [{id, summary, start?, end?}])\n"
                    "CalendarHeatmapBlock(title?, entries: [{date, value}])\n"
                    "MarkdownNote(text)"
                ),
                data={"upcoming_events": events},
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "Show the real upcoming events in CalendarListBlock preserving exact start/end strings."
                ),
            )
        )
    else:
        skipped.append({"id": "calendar", "label": "Calendar & Agenda", "reason": "no_events"})

    nonzero_metrics = [
        (label, val)
        for label, val in [
            ("Open Tasks", open_todos),
            ("Overdue", overdue_todos),
            ("Due 24h", due_today),
            ("Unread Alerts", unread_count),
            ("Schedules", sched_count),
            ("Pins", pin_count),
            ("Recent Emails", len(emails)),
            ("Upcoming Events", len(events)),
        ]
        if val > 0
    ]
    if len(nonzero_metrics) >= 2:
        dynamic_lanes.append(
            BriefingLane(
                id="analytics",
                label="Visual Analytics",
                prefix="ln_an",
                score=45 + len(nonzero_metrics) * 3,
                components=(
                    "CardSection(title, badge?, children)\n"
                    "SectionGrid(columns, children)\n"
                    "PieChartBlock(title?, labels, values)\n"
                    "BarChartBlock(title?, labels, values, seriesLabel?)\n"
                    "HorizontalBarChartBlock(title?, labels, values, seriesLabel?)\n"
                    "LineChartBlock(title?, labels, values, seriesLabel?)\n"
                    "AreaChartBlock(title?, labels, values, seriesLabel?)\n"
                    "RadialChartBlock(title?, labels, values)\n"
                    "RadarChartBlock(title?, labels, values, seriesLabel?)\n"
                    "FunnelChartBlock(title?, labels, values)\n"
                    "SegmentedBarBlock(title?, labels, values)\n"
                    "SingleStackedBarBlock(title?, labels, values)\n"
                    "ScatterChartBlock(title?, seriesName?, points: [{x, y}], xLabel?, yLabel?)\n"
                    "HeatmapChartBlock(title?, columns, rows: [{label, values}])\n"
                    "MiniSparklineBlock(label, value?, kind?: 'bar'|'line'|'area', values)\n"
                    "DataTableBlock(title?, headers, rows)"
                ),
                data={
                    "metrics": [{"label": lbl, "value": val} for lbl, val in nonzero_metrics],
                    "recent_email_count": len(emails),
                    "upcoming_event_count": len(events),
                },
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "You are rendering on a WIDE desktop canvas: put the 2 best DIFFERENT chart/infographic components "
                    "SIDE BY SIDE inside `SectionGrid(2, [chart1, chart2])` so they fill width cleanly "
                    "(e.g., PieChartBlock, RadialChartBlock, BarChartBlock, SegmentedBarBlock, RadarChartBlock, FunnelChartBlock, DataTableBlock). "
                    "Use ONLY the real numbers provided — never invent data points."
                ),
            )
        )
    else:
        skipped.append(
            {"id": "analytics", "label": "Visual Analytics", "reason": "insufficient_metrics"}
        )

    if notifications or schedules:
        dynamic_lanes.append(
            BriefingLane(
                id="alerts_schedules",
                label="Alerts & Schedules",
                prefix="ln_al",
                score=40 + min(unread_count * 2, 20),
                components=(
                    "CardSection(title, badge?, children)\n"
                    "NotificationListBlock(items: [{id, title, message?, count?}])\n"
                    "ScheduleListBlock(items: [{id, name, next_run_at?}])\n"
                    "AccordionBlock(items: [{title, body, badge?}])"
                ),
                data={
                    "unread_notifications": notifications,
                    "active_schedules": schedules,
                },
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "Use NotificationListBlock and/or ScheduleListBlock (only for non-empty lists) "
                    "preserving exact ISO `next_run_at` values."
                ),
            )
        )
    else:
        skipped.append(
            {
                "id": "alerts_schedules",
                "label": "Alerts & Schedules",
                "reason": "no_alerts_or_schedules",
            }
        )

    if pins:
        dynamic_lanes.append(
            BriefingLane(
                id="pins",
                label="Pinned Findings",
                prefix="ln_pn",
                score=30 + min(len(pins) * 3, 15),
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "PinListBlock(items: [{id, title, excerpt?}])\n"
                    "AccordionBlock(items: [{title, body, badge?}])\n"
                    "MarkdownNote(text)"
                ),
                data={"recent_pins": pins},
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "Show the real pinned findings in PinListBlock or AccordionBlock."
                ),
            )
        )
    else:
        skipped.append({"id": "pins", "label": "Pinned Findings", "reason": "no_pins"})

    # --- 7 Extended Smart Lanes ---
    automations = list(snapshot.get("automations") or [])
    memories = list(snapshot.get("memories") or [])
    drafts = dict(snapshot.get("drafts_ready") or {})
    draft_count = int(drafts.get("count") or 0)
    weather = snapshot.get("weather")
    news = list(snapshot.get("news") or [])
    discover = list(snapshot.get("discover") or [])
    discover_topic = str(snapshot.get("discover_topic") or "Topics")

    if emails or todos or notifications:
        dynamic_lanes.append(
            BriefingLane(
                id="focus_plan",
                label="Today's Focus Plan",
                prefix="ln_fp",
                score=88 + overdue_todos * 10,
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "AccordionBlock(items: [{title, body, badge?}])\n"
                    "TagRowBlock(tags: [{label, tone?}])"
                ),
                data={
                    "overdue_todos": overdue_todos,
                    "due_today_todos": due_today,
                    "top_todos": todos[:5],
                    "recent_emails": [
                        {"subject": e.get("subject"), "from": e.get("from")} for e in emails[:5]
                    ],
                    "unread_notifications": notifications[:4],
                },
                guidance=(
                    'Output ONLY OpenUI Lang starting with `root = CardSection("Today\'s Focus Plan", "Top 3", [...])`. '
                    "Synthesize the TOP 3 concrete, specific actions the user should do first today from the real emails, todos, and alerts. "
                    "Use AccordionBlock with crisp title, short actionable body, and short badge (e.g. 'Urgent', 'Quick Win', 'Follow Up')."
                ),
            )
        )
    else:
        skipped.append({"id": "focus_plan", "label": "Today's Focus Plan", "reason": "no_items"})

    if automations:
        pending_conf = sum(1 for a in automations if a.get("status") == "pending_confirmation")
        dynamic_lanes.append(
            BriefingLane(
                id="automations_activity",
                label="Automations",
                prefix="ln_au",
                score=42 + pending_conf * 20,
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "DataTableBlock(title?, headers, rows)\n"
                    "CalloutBanner(tone?, title, message)"
                ),
                data={"automations": automations, "pending_confirmation": pending_conf},
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = CardSection(...)`. "
                    "If pending_confirmation > 0, include a warning CalloutBanner. "
                    "Render the real automations in DataTableBlock with columns ['Name', 'Status', 'Trigger']."
                ),
            )
        )
    else:
        skipped.append(
            {"id": "automations_activity", "label": "Automations", "reason": "no_automations"}
        )

    if memories:
        dynamic_lanes.append(
            BriefingLane(
                id="memory_context",
                label="Memory Context",
                prefix="ln_mem",
                score=34 + len(memories),
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "AccordionBlock(items: [{title, body, badge?}])\n"
                    "TagRowBlock(tags: [{label, tone?}])"
                ),
                data={"memories": memories},
                guidance=(
                    'Output ONLY OpenUI Lang starting with `root = CardSection("Memory Context", "Active", [...])`. '
                    "Render the user's real active memories in AccordionBlock (title=key, body=value)."
                ),
            )
        )
    else:
        skipped.append({"id": "memory_context", "label": "Memory Context", "reason": "no_memories"})

    if draft_count > 0:
        dynamic_lanes.append(
            BriefingLane(
                id="drafts_ready",
                label="Drafts Ready",
                prefix="ln_dr",
                score=52 + min(draft_count * 4, 20),
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "CalloutBanner(tone?, title, message)\n"
                    "ActionLinks(links: [{label, href}])"
                ),
                data=drafts,
                guidance=(
                    'Output ONLY OpenUI Lang starting with `root = CardSection("Drafts Ready", ..., [...])`. '
                    "Summarize how many morning reply drafts are waiting for review (always clarify: drafts only, never sent) "
                    "and include ActionLinks to `/dashboard/inbox`."
                ),
            )
        )
    else:
        skipped.append({"id": "drafts_ready", "label": "Drafts Ready", "reason": "no_drafts"})

    if isinstance(weather, dict) and weather.get("city"):
        dynamic_lanes.append(
            BriefingLane(
                id="weather",
                label="Live Weather",
                prefix="ln_wx",
                score=72,
                components=(
                    "WeatherWidgetBlock(city, condition, temp_c, feels_like_c, humidity, wind_kmh, uv_max, hourly, daily, weather_code?, is_day?)"
                ),
                data=weather,
                guidance=(
                    "Output ONLY OpenUI Lang starting with `root = WeatherWidgetBlock(...)` passing the EXACT positional values: "
                    "(city, condition, temp_c, feels_like_c, humidity, wind_kmh, uv_max, hourly, daily, weather_code, is_day). "
                    "Keep every number and object field exact from the data (including daily weather_code and rain_pct)."
                ),
            )
        )
    else:
        skipped.append({"id": "weather", "label": "Live Weather", "reason": "unavailable"})

    if news:
        dynamic_lanes.append(
            BriefingLane(
                id="news",
                label="Live Headlines",
                prefix="ln_nw",
                score=58,
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "NewsFeedBlock(items: [{title, url, source?, source_domain?, favicon?, thumbnail?, snippet?}])"
                ),
                data={"headlines": news},
                guidance=(
                    'Output ONLY OpenUI Lang starting with `root = CardSection("Live Headlines", "News", [...])`. '
                    "Pass all real headlines cleanly into NewsFeedBlock preserving exact url, title, source, source_domain, favicon, thumbnail, and snippet verbatim — never truncate or drop thumbnail/favicon URLs."
                ),
            )
        )
    else:
        skipped.append({"id": "news", "label": "Live Headlines", "reason": "no_headlines"})

    if discover:
        dynamic_lanes.append(
            BriefingLane(
                id="discover",
                label="Discover",
                prefix="ln_ds",
                score=44,
                components=(
                    "CardSection(title, badge?, [children...])\n"
                    "DiscoverCardsBlock(topic?, items: [{title, url, source?, source_domain?, favicon?, thumbnail?, snippet?}])"
                ),
                data={"topic": discover_topic, "items": discover},
                guidance=(
                    'Output ONLY OpenUI Lang starting with `root = CardSection("Discover", "For You", [...])`. '
                    "Pass the topic and all real items cleanly into DiscoverCardsBlock preserving exact url, title, source, source_domain, favicon, thumbnail, and snippet verbatim — never truncate or drop thumbnail/favicon URLs."
                ),
            )
        )
    else:
        skipped.append({"id": "discover", "label": "Discover", "reason": "no_stories"})

    # Keep summary pinned at top; dynamically order the remaining lanes by live signal score.
    dynamic_lanes.sort(key=lambda lane: lane.score, reverse=True)
    return [summary_lane, *dynamic_lanes], skipped


def build_lane_messages(lane: BriefingLane) -> list[dict[str, str]]:
    """Build focused, compact LLM messages for a single briefing lane."""
    system_prompt = (
        "You generate a single OpenUI Lang component block for AverQel's Daily Briefing.\n"
        "Output ONLY valid OpenUI Lang assignments (no markdown fences, no commentary).\n"
        "STRICT SYNTAX: Use POSITIONAL arguments ONLY — NEVER write named arguments like `items:`, `title:`, `greeting=`, or `children=`.\n"
        'Example: `root = CardSection("Title", "Badge", [TodoListBlock([...])])`\n'
        "IMPORTANT: `CardSection(title, badge, [child1, child2])` takes EXACTLY 3 arguments "
        "and the 3rd argument MUST ALWAYS be an array `[...]` even for a single child.\n"
        "Use ONLY these allowed components for this lane:\n"
        f"{lane.components}\n\n"
        f"Rules: {lane.guidance} Never fabricate data."
    )
    user_prompt = (
        f"Lane: {lane.label}\n"
        f"Real live data:\n{json.dumps(lane.data, ensure_ascii=False, indent=2)}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def merge_lane_programs(
    lane_order: list[BriefingLane],
    lane_outputs: dict[str, tuple[str, str]],
) -> str:
    """Merge completed namespaced lane programs into a wide-screen responsive Bento BriefingPage."""
    top_vars: list[str] = []
    wide_body_vars: list[str] = []
    compact_body_vars: list[str] = []
    blocks: list[str] = []

    # Wide lanes span full width; compact lanes auto-pair cleanly in balanced 2/3-column Bento rows.
    wide_lane_ids = {"weather", "inbox", "analytics", "news", "discover"}

    for lane in lane_order:
        entry = lane_outputs.get(lane.id)
        if not entry:
            continue
        code, root_var = entry
        if not (code and root_var):
            continue
        blocks.append(code)
        if lane.id == "summary":
            top_vars.append(root_var)
        elif lane.id in wide_lane_ids:
            wide_body_vars.append(root_var)
        else:
            compact_body_vars.append(root_var)

    if not top_vars and not wide_body_vars and not compact_body_vars:
        return ""

    page_children: list[str] = [*top_vars]
    # Place up to 2 highest-priority wide lanes first (e.g. Weather / Inbox).
    for v in wide_body_vars[:2]:
        page_children.append(v)

    # Chunk compact lanes into balanced 2- or 3-column Bento rows.
    idx = 0
    row_idx = 0
    while idx < len(compact_body_vars):
        remaining = len(compact_body_vars) - idx
        if remaining >= 3 and remaining != 4:
            chunk = compact_body_vars[idx : idx + 3]
            cols = 3
            idx += 3
        elif remaining >= 2:
            chunk = compact_body_vars[idx : idx + 2]
            cols = 2
            idx += 2
        else:
            page_children.append(compact_body_vars[idx])
            idx += 1
            continue
        grid_var = f"_bf_compact_grid_{row_idx}"
        row_idx += 1
        blocks.append(f"{grid_var} = SectionGrid({cols}, [{', '.join(chunk)}])")
        page_children.append(grid_var)

    # Append remaining wide lanes (Analytics, News, Discover).
    for v in wide_body_vars[2:]:
        page_children.append(v)

    blocks.append(
        "_bf_footer_links = ActionLinks(["
        '{"label": "Todos", "href": "/dashboard/todos"}, '
        '{"label": "Inbox", "href": "/dashboard/inbox"}, '
        '{"label": "Pins", "href": "/dashboard/pins"}, '
        '{"label": "Notifications", "href": "/dashboard/notifications"}, '
        '{"label": "Automations", "href": "/dashboard/automations"}'
        "])"
    )
    page_children.append("_bf_footer_links")
    root_line = f"root = BriefingPage([{', '.join(page_children)}])"
    return "\n\n".join([root_line, *blocks])
