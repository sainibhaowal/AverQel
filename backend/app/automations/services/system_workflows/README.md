# System Workflows (`automations/services/system_workflows`)

Zero-config default automations automatically provisioned when a user connects a
matching Mail or Calendar MCP/OAuth integration — no database migration required.

## Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Public exports (`provision_system_workflows_for_server`, `safe_provision_for_server`, templates). |
| `definitions.py` | Declarative templates reusing `MAIL_KEYWORDS` and `CALENDAR_KEYWORDS` from `app.workspace.services.connected_sources`. |
| `provisioner.py` | Idempotent, fail-safe provisioner storing `system_workflow_key` in `Automation.metadata_json` and notifying the user. |

## Default templates

| Key | Triggered by | Schedule (user local TZ) | Behavior |
| --- | --- | --- | --- |
| `inbox_triage_morning` | Mail MCP/OAuth (`gmail`, `mail`, `outlook`, `inbox`, `email`) | Daily `08:00` | Reviews unread mail, prioritizes, drafts replies (never sends/deletes). |
| `meeting_briefing_morning` | Calendar MCP/OAuth (`calendar`, `gcal`, `event`, `schedule`) | Daily `08:30` | Briefs today's meetings with attendees, context, and prep items (read-only). |

Short-horizon meeting reminders (≤ 30 min, urgent break-through at ≤ 10 min during
quiet hours) are already handled by `automations.check_proactive_meetings` in
`backend/app/automations/workers/tasks.py`.

## Safety & idempotency

- **Never resurrects deleted/paused defaults:** uniqueness check inspects `metadata_json["system_workflow_key"]` across *all* statuses including `paused` and `deleted`.
- **Read/draft-only:** templates are time-based and instruct DeepSpace never to send mail, delete records, or modify external state.
- **Non-blocking:** called after `db.commit()` in `tasks_mcp.py` and `mcp_oauth_service.py`; errors are caught and logged so tool connection never fails.

## Tests

- `backend/tests/unit/test_system_workflows.py`
