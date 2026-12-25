"""Declarative zero-config system workflow definitions provisioned on tool connect.

Notes:
- Reuses ``MAIL_KEYWORDS`` and ``CALENDAR_KEYWORDS`` from
  ``app.workspace.services.connected_sources`` so matching stays consistent.
- Every template is a read/draft-only time automation (never sends emails,
  deletes records, or modifies external state without explicit user action).
- Short-horizon meeting reminders (<= 30 min, urgent break-through at <= 10 min)
  are already built into ``automations.check_proactive_meetings`` and do not
  need a duplicate Automation row.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.workspace.services.connected_sources import CALENDAR_KEYWORDS, MAIL_KEYWORDS


@dataclass(frozen=True)
class SystemWorkflowTemplate:
    """Default automation blueprint provisioned automatically when a matching tool connects."""

    key: str
    name: str
    description: str
    keywords: tuple[str, ...]
    cadence: str
    run_time: str
    target_product: str
    target_prompt: str


SYSTEM_WORKFLOW_TEMPLATES: tuple[SystemWorkflowTemplate, ...] = (
    SystemWorkflowTemplate(
        key="inbox_triage_morning",
        name="Morning Inbox Triage",
        description=(
            "Automatically reviews unread emails each morning, highlights urgent items "
            "and follow-ups, and prepares draft replies without sending anything."
        ),
        keywords=MAIL_KEYWORDS,
        cadence="daily",
        run_time="08:00",
        target_product="deepspace",
        target_prompt=(
            "Review my unread emails from the last 24 hours. Group them into Urgent, "
            "Action Required, Waiting on Others, and Low Priority. Summarize the key "
            "threads and suggest draft replies for items that need a response. "
            "Never send emails or delete anything."
        ),
    ),
    SystemWorkflowTemplate(
        key="meeting_briefing_morning",
        name="Morning Meeting Briefing",
        description=(
            "Prepares a concise briefing each morning for today's calendar meetings, "
            "including attendees, context, and suggested prep steps."
        ),
        keywords=CALENDAR_KEYWORDS,
        cadence="daily",
        run_time="08:30",
        target_product="deepspace",
        target_prompt=(
            "Check my calendar events for today and prepare a concise morning briefing: "
            "list each meeting with time, attendees, agenda/context, and any helpful "
            "preparation items or open follow-ups. Keep it scannable. "
            "Never modify or cancel calendar events."
        ),
    ),
)


def matching_system_templates(
    *,
    server_name: str | None,
    provider_slug: str | None,
) -> list[SystemWorkflowTemplate]:
    """Return templates matching the connected MCP server name or provider slug."""
    haystack = f"{server_name or ''} {provider_slug or ''}".lower()
    if not haystack.strip():
        return []
    return [
        template
        for template in SYSTEM_WORKFLOW_TEMPLATES
        if any(keyword in haystack for keyword in template.keywords)
    ]
