"""Dedicated OpenUI Lang streaming & Postgres persistence service for AverQel Daily Briefing."""

from app.workspace.briefing_openui.lanes import (
    BriefingLane,
    build_lane_messages,
    merge_lane_programs,
    namespace_lane_code,
    plan_briefing_lanes,
)
from app.workspace.briefing_openui.prompt import (
    build_briefing_openui_messages,
    compact_briefing_snapshot,
)
from app.workspace.briefing_openui.service import (
    generate_and_persist_briefing_openui,
    stream_briefing_openui_events,
)
from app.workspace.briefing_openui.storage import (
    get_latest_briefing_snapshot,
    upsert_briefing_snapshot,
)

__all__ = [
    "BriefingLane",
    "build_briefing_openui_messages",
    "build_lane_messages",
    "compact_briefing_snapshot",
    "generate_and_persist_briefing_openui",
    "get_latest_briefing_snapshot",
    "merge_lane_programs",
    "namespace_lane_code",
    "plan_briefing_lanes",
    "stream_briefing_openui_events",
    "upsert_briefing_snapshot",
]
