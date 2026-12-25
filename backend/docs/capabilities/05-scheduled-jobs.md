# 05. Scheduled and long-running jobs audit

## 1. What it does

1. Runs a user-owned DeepSpace prompt at a recurring interval.
2. Supports active/paused/deleted schedules.
3. Shows durable queued, running, completed, failed, and cancelled history.
4. Reuses normal DeepSpace execution, SSE recovery, cancellation, provider
   selection, and audit behavior.

```mermaid
stateDiagram-v2
    [*] --> Active
    Active --> Queued: interval becomes due
    Queued --> Running: worker claims run
    Running --> Completed: response saved
    Running --> Failed: provider or task error
    Running --> Cancelled: user cancellation
    Active --> Paused: user pauses
    Paused --> Active: user resumes
    Active --> Deleted: user deletes
    Paused --> Deleted: user deletes
```

| Public use case | What the user gets | Control available |
| --- | --- | --- |
| Refresh a research question every morning | A new DeepSpace run on schedule | Pause, resume, or delete |
| Monitor a recurring analysis | Durable run history and next-run time | Inspect each run status |
| Recover after a worker restart | Queued/running state recorded in the database | Retry or cancel through normal policy |

## 2. Exact implementation

1. Schedule model: `backend/app/deepspace/models/schedules/schedule.py`.
2. Run model: `backend/app/deepspace/models/schedules/schedule_run.py`.
3. APIs: `backend/app/deepspace/api/schedules.py`.
4. UI: `frontend/app/dashboard/deepspace/_components/SchedulesPanel.tsx`.
5. Dispatcher: `backend/app/deepspace/workers/schedules.py`.
6. Beat registration: `backend/app/infra/worker/celery_app.py`.
7. Migrations: `20260913_0001`, `20260913_0002`, and `20260913_0003` (DeepSpace
   schedules); briefing schedule kind/conversation changes in `20261220_0001`
   and `20261220_0002` (§7.1).

## 3. Execution flow

1. The authenticated user creates a schedule tied to an owned DeepSpace
   conversation (`kind="deepspace"`).
2. Celery Beat polls due `kind="deepspace"` rows every minute and claims them
   with `SKIP LOCKED`. Briefing rows (`kind="daily_briefing"`) are excluded by
   the dispatcher's kind filter and handled by the separate
   `deepspace.dispatch_briefing_schedules` worker (§7.1).
3. The dispatcher advances the next run before enqueueing to prevent duplicate
   dispatch.
4. The normal `deepspace.run` task records run status and streams its result.

## 4. What users see

1. A Schedules panel allows creation, pause/resume, and deletion.
2. Each schedule displays its next run and durable run history through the API.
3. A failure is visible as a failed run rather than silently disappearing.

## 5. Security and operations

1. Every schedule and run is scoped by tenant and user.
2. Intervals are bounded from five minutes through thirty days.
3. Prompts execute with the normal `queries:run` permission and provider policy.
4. DeepSpace schedules themselves send no unsolicited external notifications.
   Proactive delivery exists for the adjacent systems in §7 (automation
   completion notifications/realtime speech) and §7.1 (briefing notifications,
   realtime alert, and email **reply drafts** — drafts are created, never
   sent). Existing SSE and connector approval policies remain authoritative
   for chat-triggered work.

## 6. Verification and production state

1. Model registration, migration head, route registration, worker imports,
   tests, Ruff, and mypy passed (historical record for the DeepSpace-schedule
   tables).
2. Migration application is target-specific: apply to a disposable isolated
   database first, then rebuild/redeploy each environment per
   [`../release/04-vps-deployment.md`](../release/04-vps-deployment.md). The
   source migration head alone is not evidence any target has applied a
   revision (current head: `20261222_0001`, see
   [`../release/05-post-v1-8-0-change-index.md`](../release/05-post-v1-8-0-change-index.md)).

## 7. Global Automations (additive)

Global Automations extend scheduling beyond DeepSpace to Query and Aevora,
and add event-based triggers via Composio. Existing DeepSpace schedules
(`/deepspace/schedules`) and Documents automation schedules are unchanged.

1. Data models: `backend/app/automations/models/automation.py`,
   `backend/app/automations/models/automation_run.py`,
   `backend/app/automations/models/composio_webhook_subscription.py`,
   `backend/app/automations/models/automation_webhook_event.py`.
2. Service layer: `backend/app/automations/service.py`.
3. API: `backend/app/automations/api.py` — `/automations` CRUD, plain-English
   `POST /draft`, confirm, pause/resume, run-now, run history
   (`GET /{id}/runs`, `GET /runs/{run_id}`), Composio trigger catalog
   (paginated: `next_cursor`, `current_page`, `total_items`, `total_pages`),
   connected accounts, active triggers, webhook subscription (the owner's
   `GET` returns the decrypted signing `secret`), and public webhook
   ingestion. Full route/error contract:
   [14-proactive-automations-and-aevora.md](14-proactive-automations-and-aevora.md) §3.
4. UI: `frontend/app/dashboard/automations/page.tsx` (dashboard nav entry
   "Automations") — interactive time/event builder with trigger picker,
   config fields, "runs only when" filter, and confirmation dialog before
   enabling event triggers. Completion announcements are delivered by
   `AutomationAnnouncer` (mounted inside `VoiceAssistantProvider` in
   `dashboard/layout.tsx`), not by the Aevora floating pill (§7.2). The
   Session link (`/dashboard/deepspace?conversation=<id>`) is consumed by
   DeepSpace `PageClient.tsx`.
5. Workers: `backend/app/automations/workers/tasks.py` —
   `automations.dispatch_due` beat (every minute) and `automations.run`
   execution for Query/DeepSpace/Aevora. All automation tasks route to the
   `deepspace` Celery queue; `automations.run` takes a per-run Redis lock
   (`automation:worker-lock:{run_id}`, 24 h) and returns
   `completed`/`failed` (Query/Aevora; failure re-raises), `started`
   (DeepSpace hand-off), `already-running`, or `not-found`. Beat enqueue
   failure after a successful claim leaves the run `queued` (logged only) —
   asymmetric with manual (run failed + 503) and webhook (run deleted + 503)
   queue-failure handling.
6. Migrations: `20261219_0001_merge_heads`, `20261219_0002_automation_tables`.
7. Beat registration: `backend/app/infra/worker/celery_app.py`.
8. Router registration: `backend/app/main.py`.

Time automations claim due rows with `SKIP LOCKED`, advance `next_run_at`
before dispatch, and execute via the normal product worker (Query service,
DeepSpace `run_deepspace_task`, Aevora pipeline). Event automations start in
`pending_confirmation`, require explicit user confirmation to register the
Composio trigger, and run when a verified webhook event matches the optional
event filter.

### 7.1 Daily briefing schedules (separate dispatcher)

`DeepSpaceSchedule.kind="daily_briefing"` rows are excluded from
`dispatch_schedules` (`_DISPATCHABLE_KINDS={"deepspace"}`) and dispatched by
`deepspace.dispatch_briefing_schedules` (Beat every minute, `SKIP LOCKED`,
limit 100). Per due schedule the worker builds the live briefing,
pre-generates and persists the OpenUI snapshot (best-effort), creates up to 5
email reply **drafts** (never sends; deduplicated by message id in schedule
metadata, ring-capped at 200), persists a daily `UserNotification`
(idempotency `briefing-{schedule_id}-{YYYYMMDD}`), publishes the
`proactive_daily_briefing` realtime alert, and advances `next_run_at` — via
the next local `run_time` when one is set (interval then ignored), otherwise
`now + interval_minutes`. The stored schedule `prompt` is ignored by this
worker. Contract and limitations:
[16-daily-briefing-openui.md](16-daily-briefing-openui.md) §5.
Migrations: `20261220_0001` (kind column), `20261220_0002`
(nullable `conversation_id`), `20261222_0001` (snapshots).

### 7.2 Proactive Drafting, Chat Tool, and Aevora Alerts

- Plain-English drafter: `POST /api/v1/automations/draft` (`backend/app/automations/drafter.py`) parses natural language into a reviewable draft without saving or enabling triggers.
- Chat tool: `workspace_automations` (`backend/app/workspace/agent_tools.py`) is registered for both DeepSpace and Aevora. External event confirmation fails closed unless `user_confirmed=true`.
- Dynamic spoken alerts: `backend/app/automations/notifications.py` generates natural 1-2 sentence updates using the user's configured active LLM provider (falling back gracefully if unavailable) for automation runs, daily briefings, and urgent/overdue todos (`automations.check_proactive_todos`, Beat every 15 minutes).
- See [14-proactive-automations-and-aevora.md](14-proactive-automations-and-aevora.md) for the full architecture and known limits.

1. Conversation targeting: DeepSpace automations automatically create and link
   their own dedicated `Conversation(kind="deepspace", title="Automation: <name>")`
   when no `target_conversation_id` is provided (so users never need to create a
   blank chat first, and active working chats stay uninterrupted). Aevora
   automations require an Aevora session, and Query may optionally continue an
   existing conversation from `/chats`. The worker also self-heals legacy
   DeepSpace automations missing a linked conversation before running.
2. Beat dispatch: `automations.dispatch_due` first enumerates due ids without
   locking, commits, then claims each automation per-owner with
   `FOR UPDATE SKIP LOCKED`. Locking during enumeration would make every
   per-owner re-claim skip its own lock. Time automations carry
   `confirmation_state=none`; only event automations require confirmation.
3. Transaction-local RLS context: automation tables use owner-only policies
   (`app.tenant_id` + `app.user_id`). `set_config(..., true)` is cleared by
   every commit, so service/worker write paths rebind tenant+user context at
   each boundary (`create_run`, `advance_next_run`, webhook recording,
   run-completion notification, worker execution).
4. Webhook ingestion: `POST /api/v1/automations/webhooks/composio` runs on a
   fresh default-role session, verifies the Composio `v1,` HMAC-SHA256
   signature locally (300s tolerance; no Composio API call, so key rotation
   cannot break verification), resolves the owner from the verifying
   subscription, dedupes per `(external_event_id, automation_id)`, applies
   the event filter, creates a durable queued run, and enqueues
   `automations.run`. Queue failure deletes the run and returns 503 so
   Composio retries the delivery.
5. DeepSpace hand-off: DeepSpace-targeted runs share the automation
   `request_id` with `deepspace.run`; when the turn terminates, the DeepSpace
   worker finalizes the `AutomationRun` status, announces the outcome, and
   advances the schedule. Awaiting-approval/user states remain `running`.
6. Completion delivery: `backend/app/automations/notifications.py` publishes a
   realtime `automations` event with a short natural-language `speech_text`
   for every target product. Notification Centre persistence (domain
   `automations`, idempotent per run) happens on the Query/Aevora path only;
   DeepSpace-targeted runs intentionally rely on the durable DeepSpace
   `run_events` notification and do **not** get a duplicate automation entry.
   `AutomationAnnouncer` (mounted inside `VoiceAssistantProvider`) speaks
   that text through Aevora's existing TTS when voice mode is active — queued
   behind the current sentence. Items arriving while voice is off are
   retained in queue but silently dropped if still unspoken after 120 s; the
   centre entry and popup remain the fallback. The Aevora floating pill does
   not consume these events.
7. Query persistence: `QueryService.execute` already persists the user and
   assistant messages; the automation worker does not add duplicates.
