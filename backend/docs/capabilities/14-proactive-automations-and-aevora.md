# 14. Proactive automations and Aevora alerts

## 1. Purpose

Global automations let users create time-based and event-triggered workflows
(Gmail, Outlook, Google Calendar, GitHub, Slack, Linear, Notion, Google Drive
via Composio) without manual DeepSpace chat setup, run them in durable
isolated sessions, and announce completions proactively — including spoken
updates through Aevora when voice mode is active.

Key properties:

- Every automation's DeepSpace runs are isolated in a dedicated auto-created
  conversation, so active working chats are never interrupted.
- Event automations are **fail-closed**: they start in `pending_confirmation`
  and register nothing externally until explicit user confirmation.
- DeepSpace and Aevora share the full workspace tool surface
  (`WORKSPACE_TOOL_DEFINITIONS`), including `workspace_automations`; all
  workspace tools are mode `write` (approval-gated) in DeepSpace (§6).
- Proactive alerts (automation completions, ready briefings, urgent todos,
  upcoming meetings) persist Notification Centre entries and publish realtime
  events; speech is advisory and never fails the underlying work.

Scheduling integration is documented in
[05-scheduled-jobs.md](05-scheduled-jobs.md); Daily Briefing generation and
its proactive alert are documented in
[16-daily-briefing-openui.md](16-daily-briefing-openui.md).

## 2. Architecture

```text
CREATE / DRAFT
  UI ──POST /api/v1/automations/draft──► drafter (deterministic + optional LLM)
  UI / DeepSpace / Aevora chat ──workspace_automations(create|draft)──► service
        ├─ trigger_kind=time  → status active, next_run_at computed
        └─ trigger_kind=event → status pending_confirmation, next_run_at NULL
        └─ target_product=deepspace & no conversation → auto-create
           Conversation(kind="deepspace", title="Automation: <name>"[:120])

CONFIRM (event only)
  POST /automations/{id}/confirm  or  workspace_automations(confirm, user_confirmed=true)
        → ensure webhook subscription (Composio set V3, needs AVERQEL_PUBLIC_ORIGIN)
        → ComposioService.create_trigger(slug, account, config)
        → confirmation_state=confirmed, status=active,
          metadata.composio_trigger_id recorded

TRIGGERS → durable run (automation_runs.status=queued,
           request_id="automation-<automation_id>-<uuid4>")
  a) Beat automations.dispatch_due (every min): enumerate due ids without
     lock → per-owner FOR UPDATE SKIP LOCKED claim → advance_next_run BEFORE
     enqueue → create_run(trigger_source="beat")
  b) Composio webhook POST /automations/webhooks/composio (HMAC) → create run
  c) Manual POST /automations/{id}/run → create run → automations.run.delay()

EXECUTION (automations.run, queue "deepspace", Redis lock
           automation:worker-lock:{run_id}, ex=86400)
  target_product=query     → QueryService.execute(...) synchronously
  target_product=aevora    → pipeline reply streamed into the Aevora session
  target_product=deepspace → run_deepspace_task.delay(client_request_id =
                             run.request_id); DeepSpace worker finalizes the
                             AutomationRun at turn termination

TERMINAL DELIVERY
  persist_run_notification()  [Query/Aevora path only]
  + publish_run_event()       [realtime resource="automations", speech_text]
  + advance_next_run() for time automations
  → AutomationAnnouncer speaks speech_text iff Aevora voice mode is active

PARALLEL PROACTIVE WATCHERS (not Automation rows)
  automations.check_proactive_todos    Beat */15  → prose todo due/overdue alerts
  automations.check_proactive_meetings Beat */10  → meetings starting ≤30 min
  deepspace.dispatch_briefing_schedules Beat *    → daily briefing ready
  (all proactive alerts respect user-local quiet hours; default 22:00–08:00;
   only urgent items break through when quiet_hours_urgent_breakthrough=true:
   urgent-priority todos, meetings ≤10 min away, and failed automation runs)
  (connecting a Mail or Calendar MCP/OAuth tool auto-provisions default
   read/draft-only system workflows via app/automations/services/system_workflows/:
   inbox_triage_morning at 08:00 local and meeting_briefing_morning at 08:30 local)
```

Implementation: `backend/app/automations/{api,service,drafter,schemas,notifications}.py`,
`models/{automation,automation_run,automation_webhook_event,composio_webhook_subscription}.py`,
`workers/tasks.py`; migrations `20261219_0001_merge_heads` (no-op merge) and
`20261219_0002_automation_tables`; router mounted in `backend/app/main.py` at
`settings.api_prefix` (`/api/v1`); models registered in `model_registry.py`;
all four Celery tasks routed to the `deepspace` queue in
`backend/app/infra/worker/celery_app.py`; Beat entries every minute
(dispatch), `*/15` (todos), `*/10` (meetings).

## 3. API contract

Router `APIRouter(prefix="/automations")` in `backend/app/automations/api.py`,
mounted at `/api/v1/automations`. **Every route requires
`Depends(get_auth_context)` except the Composio webhook.** Frontend client:
`frontend/lib/automations-api.ts`.

### 3.1 Route inventory

| Method & path (under `/api/v1/automations`) | Input | Output / errors |
| --- | --- | --- |
| `GET ""` | — | `200 {items: AutomationRead[]}`, own tenant/user, excludes `status="deleted"`, `created_at` desc |
| `POST "/draft"` | `{prompt: str 1..2000, timezone: str = "UTC" ≤64}` | `200 {draft, source, needs_confirmation, explanation, warnings[], matched_trigger, matched_account}`. Fetches catalog/accounts (limit 100 each; failures degrade to `[]`). Never saves. Empty prompt → `400 AUTOMATION_DRAFT_INVALID` |
| `POST ""` | `AutomationCreate` (§3.2) | `201 AutomationRead`. `422 AUTOMATION_INVALID_SCHEDULE`, `422 AUTOMATION_TRIGGER_NOT_FOUND`, `422 AUTOMATION_NO_CONNECTED_ACCOUNT`, `422 AUTOMATION_EVENT_FILTER_INVALID`, `422 AUTOMATION_TARGET_NOT_FOUND` (Aevora without session), `400 INVALID_REQUEST` |
| `GET "/{automation_id}"` | UUID | `200 AutomationRead`; `404 AUTOMATION_NOT_FOUND` |
| `PATCH "/{automation_id}"` | `AutomationUpdate` (all optional; `trigger_kind` cannot be changed) | `200 AutomationRead`. `409 AUTOMATION_NOT_CONFIRMED` when setting `status=active` on an unconfirmed event automation. **Changing trigger fields (`trigger_config`, `connected_account_id`, `trigger_slug`, `event_filter`) on an event automation resets it to `pending_confirmation`** (clears `confirmed_at`/`next_run_at`, pops Composio trigger ids, best-effort unregisters the old Composio trigger; unregister failure is logged only). Scheduling-field changes recompute `next_run_at` for active time automations, else `NULL`. Post-check `422 AUTOMATION_TARGET_NOT_FOUND` applies whenever the resulting product is DeepSpace/Aevora without a conversation — including updates that do not touch the target (open verification item, release/05 F4) |
| `POST "/{automation_id}/confirm"` | empty body model (frontend sends `{}`) | `200 AutomationRead`. `409 AUTOMATION_NOT_CONFIRMED` (non-event), `409 AUTOMATION_ALREADY_CONFIRMED`, `409 AUTOMATION_CONFIRMATION_REQUIRED` (not pending), `409 AUTOMATION_TRIGGER_NOT_FOUND` (no slug), `409 AUTOMATION_NO_CONNECTED_ACCOUNT`, `503 AUTOMATION_SUBSCRIPTION_NOT_FOUND` (no `AVERQEL_PUBLIC_ORIGIN`), `502 AUTOMATION_TRIGGER_REGISTRATION_FAILED` (Composio failure or empty trigger id; automation stays `pending_confirmation`) |
| `POST "/{automation_id}/pause"` / `"/resume"` | — | `200 AutomationRead`. Pause clears `next_run_at`; resume recomputes it (time automations) and rejects unconfirmed event automations with `409 AUTOMATION_NOT_CONFIRMED` |
| `DELETE "/{automation_id}"` | — | `204`. **Soft delete**: `status="deleted"`, `next_run_at=NULL`; row and runs retained. Best-effort Composio trigger unregister; webhook subscription removed only when the owner's last event automation is deleted (best-effort) |
| `GET "/{automation_id}/runs?limit=100"` | `limit` query | `200 {items: AutomationRunRead[]}`, `created_at` desc (404 first if not own) |
| `GET "/runs/{run_id}"` | UUID | `200 AutomationRunRead`; `404 AUTOMATION_RUN_NOT_FOUND` |
| `POST "/{automation_id}/run"` | optional `{trigger_source: "beat"\|"manual"\|"webhook"}` (default `manual`) | `202 AutomationRunRead` (still `queued`). `409 AUTOMATION_NOT_CONFIRMED` for unconfirmed event automations. **No status check: paused time automations can be run manually.** Queue failure marks the run `failed` and returns `503 AUTOMATION_QUEUE_FAILED` |
| `GET "/triggers/catalog?toolkit_slugs=&toolkit_versions=latest&cursor=&limit=100"` | comma-split slugs (≤ 50), limit clamped 1–1000 | `200 {items: TriggerTypeRead[], next_cursor, current_page, total_items, total_pages}` |
| `GET "/triggers/{slug}"` | slug | `200 TriggerTypeRead`; Composio 400/404 → config error with 404 |
| `GET "/connected-accounts?toolkit_slugs=&statuses=&cursor=&limit=100"` | comma-split, statuses upper-cased (≤ 50) | `200 ConnectedAccountRead[]` (bare list) |
| `GET "/active-triggers"` | — | `200 TriggerInstanceRead[]` |
| `GET "/webhook-subscription"` | — | `200 {…, secret}` — **the decrypted signing secret is returned to the owner**; `404 AUTOMATION_SUBSCRIPTION_NOT_FOUND` |
| `POST "/webhook-subscription"` | `{webhook_url: str, enabled_events?: list[str]}` (no URL validation in the audited code) | `200` (no secret) |
| `DELETE "/webhook-subscription"` | — | `204` |
| `POST "/webhooks/composio"` (`include_in_schema=False`) | Headers `webhook-id`, `webhook-timestamp`, `webhook-signature`; raw UTF-8 JSON object body | `204` on success/no-match/missing ids. `400 AUTOMATION_WEBHOOK_INVALID` (bad body, no subscription, owner mismatch), `401 AUTOMATION_WEBHOOK_INVALID` (no candidate subscription verifies), `401 AUTOMATION_WEBHOOK_SIGNATURE_INVALID`, `503 AUTOMATION_QUEUE_FAILED` (queue failure: run deleted so Composio retries) |

Open verification item (release/05 F1): single-segment literals
(`/connected-accounts`, `/active-triggers`, `/webhook-subscription`) are
declared after `/{automation_id}`; whether the UUID converter shadows them
must be confirmed against a live route table before those endpoints are
asserted in client contracts. Two-segment literals (`/triggers/catalog`,
`/runs/{run_id}`) are not shadowed.

### 3.2 Request schemas

`AutomationBase` (create + read): `name*` (1–160), `description` (≤ 2000),
`trigger_kind` (`time|event`, default `time`), `cadence`
(`interval|hourly|daily|weekly`), `interval_seconds` (60–2678400),
`timezone` (≤ 64), `run_time` (`HH:MM`), `weekday` (0–6),
`target_product` (`query|deepspace|aevora`, default `query`),
`target_prompt` (≤ 20000), `target_conversation_id?`,
`status` (`active|paused|pending_confirmation|deleted`),
`trigger_config?` / `event_filter?` (JSON objects), `connected_account_id?`
(≤ 256), `trigger_slug?` (≤ 256).

Service validation (create): time automations require a valid cadence
(`cadence=None` passes the schema but is rejected with 422 by the service —
create uses `cadence or "interval"` only for next-run computation after
validation); `interval` requires `interval_seconds`; `daily`/`weekly` require
`run_time`; `weekly` requires `weekday`; timezone must parse as `ZoneInfo`.
Event automations require `trigger_slug` + `connected_account_id`. Event
filters: `match ∈ {all, any}`, ≤ 50 rules, operators
`equals|not_equals|contains|not_contains|exists|not_exists` (non-exists
operators require a `value` key); dotted-path lookup against the event
payload; `contains`/`not_contains` are string-only; absent/empty filter
matches everything; malformed rule lists match nothing.

`AutomationRead` adds `id, tenant_id, user_id, confirmation_state, confirmed_at,
next_run_at, last_run_at, metadata_json, created_at, updated_at`. **Wire-shape
caveat (release/05 F2):** the read model is built from
`automation.serialize()`, which does not contain the trigger fields — they live
in `metadata_json` (`trigger_config`, `connected_account_id`, `trigger_slug`,
`event_filter`, plus `composio_trigger_id`/`composio_connected_account_id` after
confirmation). Consumers must read `metadata_json.trigger_slug` etc.; top-level
trigger fields in read responses are expected to be null/default. Confirm
against a live response before documenting the wire contract.

### 3.3 Data model

Migration `20261219_0002_automation_tables`; all four tables use
`ENABLE` + `FORCE` RLS owner-only policies
(`tenant_id::text = current_setting('app.tenant_id', true) AND
user_id::text = current_setting('app.user_id', true)`), grants to `aks_app`.
Every service method additionally binds tenant+user context and filters
explicitly. Known mismatch (release/05 F3): `automation_webhook_events.external_event_id`
is single-column `unique=True` in the ORM but composite-unique
`(external_event_id, automation_id)` in the migration; the database enforces
the composite only, and NULL-automation rows are subject to Postgres
NULL-distinct semantics.

| Table | Key columns | Constraints / states |
| --- | --- | --- |
| `automations` | `id` UUID7 PK, `tenant_id`, `user_id`, `name` (160), `description?`, `trigger_kind`, `cadence?`, `interval_seconds?`, `timezone?`, `run_time?`, `weekday?`, `target_product`, `target_prompt?`, `target_conversation_id?` (SET NULL), `status`, `confirmation_state`, `confirmed_at?`, `next_run_at?` (indexed), `last_run_at?`, `metadata_json` JSONB, timestamps | Checks on kind/status/confirmation/target. `is_active` = status active AND (time OR confirmed); `can_run` adds `next_run_at` set. Trigger fields stored in `metadata_json` (§3.2) |
| `automation_runs` | `id`, `automation_id` (CASCADE), `tenant_id`, `user_id`, `trigger_source`, `request_id` **UNIQUE** (`automation-{automation_id}-{uuid4}`), `status` (default `queued`), `error?`, `started_at?`, `completed_at?` | Status ∈ `queued|running|completed|failed|cancelled` |
| `composio_webhook_subscriptions` | **(`tenant_id`, `user_id`) composite PK**, `external_subscription_id` UNIQUE, `webhook_url`, `secret_ciphertext`/`secret_nonce`/`secret_kid`, `enabled_events` JSONB | One row per owner. Secret encrypted with AAD `composio:webhook:{tenant}:{user}` |
| `automation_webhook_events` | `id`, `automation_id?` (CASCADE), `tenant_id`, `user_id`, `external_event_id`, `trigger_slug`, `payload` JSONB, `matched`, `run_id?` (SET NULL), `received_at` | Composite unique per migration (F3 above) |

## 4. Triggers and execution

**Time** (`trigger_kind="time"`): cadences `interval` (seconds, 60–2678400),
`hourly` (next top-of-hour in `timezone`), `daily` (`run_time` in timezone),
`weekly` (`weekday` 0=Mon..6=Sun + `run_time`). Invalid timezone/missing
fields → `422 AUTOMATION_INVALID_SCHEDULE`.

**Event** (`trigger_kind="event"`): a Composio trigger instance is created
only at confirmation. Delivery envelope: `id` → `external_event_id` (fallback
`metadata.log_id`; **never** `trigger_id`), `metadata.trigger_slug` +
`data` payload (normalized to `{trigger_slug, payload: data, metadata}`).
Matching: automations with `trigger_kind=event`, `status=active`,
`confirmation_state=confirmed`, and `metadata_json.trigger_slug == slug`,
then the optional event filter (§3.2) against the payload.

**Manual**: `POST /{id}/run` only — there is no chat-tool run operation.

Beat dispatch is two-phase (§2): enumerate due ids **without** locking and
commit, then per owner open a scoped session (`SET ROLE aks_app` + tenant/user
context), claim each with `FOR UPDATE SKIP LOCKED` re-checking due/active,
advance `next_run_at` (committed inside the claim), create the run, commit.
Enqueue failure after the claim is logged only — **the queued run is not
deleted** (unlike manual/webhook paths) and will sit `queued` (release/05 §5
related variance; documented behavior, not a silent retry).

Execution (`automations.run`): Redis `SET NX ex=86400` lock per run;
contention returns `"already-running"` (no requeue). The run row is located
on the default role by `(id, tenant_id)`, then rebound + `SET ROLE aks_app`;
a non-`queued` run returns `f"already-{status}"` without re-executing. A
synthetic worker `AuthContext` (`token_id="automation-worker:{request_id}"`)
is used.

- `query`: `QueryService.execute(...)` synchronously (top_k 5, hybrid search,
  thinking disabled); the service persists user+assistant messages.
- `aevora`: requires `target_conversation_id` (else `ValueError` → run
  `failed`); builds voice context (last-8-turn window) + active persona +
  Aevora identity; streams pipeline sentences, collecting them; fallback text
  `"I have processed your request."`; appends user+assistant messages to the
  session store.
- `deepspace`: self-heals a missing linked conversation
  (`ensure_automation_conversation`, commit + rebind), then
  `run_deepspace_task.delay(client_request_id=run.request_id, thinking_enabled=True)`
  and returns `"started"` immediately. Finalization happens in
  `deepspace/workers/tasks.py::update_automation_run` (only for
  `request_id` starting `automation-`): non-terminal states coerce to
  `running`; terminal states (from `running` only) publish the realtime event
  and advance the schedule. **DeepSpace runs deliberately get no automation
  Notification Centre entry** — the durable DeepSpace `run_events`
  notification remains the entry; only Query/Aevora completions persist an
  automation notification (§5). Bookkeeping errors are swallowed with rollback.

Terminal handling (Query/Aevora path): success → `completed`, best-effort
notification (failure rolls back and restores status, logged), event publish,
schedule advance. Failure → `failed` with `error[:2000]`, best-effort failed
notification + event + advance, then **re-raise** (Celery marks the task
failed; no autoretry policy is configured for this task in `celery_app.py`).

## 5. Notifications, speech, and the Aevora announcer

`backend/app/automations/notifications.py`:

- `persist_run_notification`: Notification Centre entry
  (`event_domain="automations"`, type `automation_completed|automation_failed`,
  href `/dashboard/deepspace?conversation=<id>` when DeepSpace-linked else
  `/dashboard/automations`, `idempotency_key="automation:{run.id}:{status}"`).
  Flush only; the caller commits. Called on the Query/Aevora path only (§4);
  DeepSpace completion relies on `run_events`.
- `publish_run_event`: realtime event on resource `automations`
  (`automation_completed|automation_failed`) with
  `{automation_id, automation_name, run_id, trigger_source, status,
  target_product, conversation_id, href, speech_text}`. All exceptions
  swallowed (debug log) — delivery is advisory.
- `publish_proactive_alert`: same channel for `proactive_todo_due`,
  `proactive_meeting_soon`, `proactive_daily_briefing` with
  `{title, href, conversation_id, speech_text, **extra}`.
- Speech generation: with an active LLM provider configured, a 1–2 sentence
  spoken update (prompt caps at 35 words) is generated via the voice provider
  path (`aevora_api._select_voice_provider` +
  `_stream_pipeline_reply_sentences`, 8 s timeout), joined and truncated to
  **320 chars**. Fallback is a deterministic context-built sentence
  (`"Heads up: {title}. {details}.{destination}"`; failures include
  `run.error[:120]`). Notification persistence, speech, and broadcast failures
  never fail a completed run.

Frontend announcer (`AutomationAnnouncer.tsx`, mounted in
`frontend/app/dashboard/layout.tsx` **inside** `VoiceAssistantProvider`):

- Subscribes to realtime resource `automations`; accepts `automation_*` and
  `proactive_*` types with non-empty string `speech_text`.
- Dedupe set keyed by `event_id` (fallback `run_id:type:automation_id`) for
  the component lifetime (no eviction).
- Queue semantics: items are **retained** while voice mode is off (not
  discarded on arrival) and spoken when voice mode becomes active, but items
  older than **120 s** (`MAX_ANNOUNCEMENT_AGE_MS`) at processing time are
  silently dropped. Speaking also requires `orbState !== "speaking"`; the
  queue re-checks on voice/orb context changes. Documentation stating only
  "silent when off" is incomplete.

**Floating pill:** `AevoraGlobalFloatingPill.tsx` (extracted from
`Overlay.tsx`) renders only when voice mode is active and the route is not
`/dashboard/aevora`. It shows orb state, mic mute toggle, and transcript
preview. **The pill does not consume automation events** — announcements are
spoken by `AutomationAnnouncer` through `VoiceAssistantContext.speakText`;
the pill is purely minimized-voice chrome. (Earlier drafts of this document
implied pill-mediated delivery; that framing is superseded.)

### 5.1 Proactive watchers

| Watcher | Beat | Selection | Dedupe |
| --- | --- | --- | --- |
| `automations.check_proactive_todos` | `*/15` | Owner `high`/`urgent` todos in `pending`/`in_progress` with `due_at ≤ now + 2h` (includes overdue), limit 100 | Redis NX `proactive:todo:{id}:{overdue\|due_soon}:{YYYYMMDDHH}` (ex 6 h) **and** notification idempotency key. Redis failure is swallowed, so a Redis outage can duplicate alerts (notification key still dedupes within the hour bucket) |
| `automations.check_proactive_meetings` | `*/10` | Owners with enabled calendar MCP servers (discovery over ≤ 200 servers); events starting within `now-2m … now+30m` (`list_calendar_events(limit=10)`) | Redis NX `proactive:meeting:{tenant}:{user}:{event_id}`; notification key truncated to 160 chars |
| `deepspace.dispatch_briefing_schedules` | every minute | Due `kind="daily_briefing"` schedules | Notification idempotency `briefing-{schedule_id}-{YYYYMMDD}`; alert published unconditionally after the existence check (see capability 16 §5) |

## 6. Workspace tool parity (DeepSpace & Aevora)

Both products load and dispatch `WORKSPACE_TOOL_DEFINITIONS`
(`backend/app/workspace/agent_tools.py`); all seven tools are mode `write` in
both DeepSpace registries (`tool_registry.py`, `runtime_policy.py`), i.e.
approval-gated. Aevora delegates `name ∈ WORKSPACE_TOOL_NAMES` with a
tenant+user-scoped session.

| Tool | Dashboard route | Operations |
| --- | --- | --- |
| `workspace_todos` | `/dashboard/todos` | `list`, `create`, `update`, `complete`, `delete` |
| `workspace_briefing` | `/dashboard/briefing` | `get_briefing`, `get_schedule`, `create_schedule`, `pause_schedule`, `resume_schedule`, `delete_schedule`, `update_interval` (see capability 16 §7) |
| `workspace_memory` | `/dashboard/memory` | `list`, `search`, `remember`, `update`, `forget` |
| `workspace_inbox_calendar` | `/dashboard/inbox` | `list_emails`, `draft_email`, `list_events`, `email_to_todo` |
| `workspace_personas` | `/dashboard/personas` | `list`, `create`, `activate`, `run_playbook` |
| `workspace_pins` | `/dashboard/pins` | `list`, `pin`, `unpin` |
| `workspace_automations` | `/dashboard/automations` | `list`, `get`, `draft`, `create`, `confirm`, `pause`, `resume`, `delete`, `runs` (no run-now operation) |

`workspace_automations` specifics: `create` requires `name` + `target_prompt`;
`draft` requires `natural_language` (falls back to `target_prompt`);
`list` caps at 50 items, `runs` at 25; event-create results carry
`confirmation_required: true` plus a confirmation prompt, time-create
`confirmation_required: false`; **`confirm` fails closed unless
`user_confirmed is True`**; `delete` returns `{deleted: true, automation_id}`.
Tool arguments mirror the REST fields (§3.2). Targeting rules: DeepSpace
auto-creates a dedicated conversation on create when none is supplied (and
self-heals in the worker, but **not** on update — see F4, §3.1); Aevora
requires an existing session at create; Query may optionally continue an
existing conversation.

## 7. Plain-English drafter

`backend/app/automations/drafter.py` (exposed via `POST /automations/draft`
and the chat-tool `draft` operation) never writes, saves, or registers
anything.

- **Deterministic baseline** (always runs, `source="deterministic"`):
  ordered keyword phrase tables, time-vs-event cue disambiguation (event wins
  when an event cue exists without a time cue), run-time extraction (12-hour
  preferred, then 24-hour; morning→`09:00`, evening→`18:00`, night→`21:00`),
  weekday extraction, `every N minute|hour|day` intervals (floor 60 s),
  target-product extraction (Aevora keywords first, then DeepSpace, then
  Query; defaults: event→`deepspace`, time→`query`), action-prompt extraction
  (clause after the first `,`/` then `/`:` when the head carries a cue,
  else the whole text), and suggested event filters (sender/subject contains
  for Gmail/Outlook/Slack; repository contains for GitHub) from hardcoded
  phrase tables. Catalog scoring prefers an exact slug match, then toolkit
  (+5) and keyword hits; the first ACTIVE connected account for the toolkit
  wins. Suggested slugs include `GITHUB_PULL_REQUEST_EVENT`,
  `GMAIL_NEW_GMAIL_MESSAGE`, `OUTLOOK_NEW_MESSAGE_TRIGGER`,
  `GOOGLECALENDAR_GOOGLE_CALENDAR_EVENT_CHANGE`, `SLACK_RECEIVE_MESSAGE`,
  `LINEAR_ISSUE_CREATED`, `NOTION_PAGE_ADDED`, `GOOGLEDRIVE_FILE_CREATED` —
  catalog matches are preferred over suggestions. Draft shape: `name`
  truncated to 120 chars (schema allows 160), `description` = raw text
  truncated to 500, `target_conversation_id` always `None`, and **no
  `trigger_config` key** (create defaults it to `{}`).
- **Optional LLM refinement** (`source="llm"`): only when database + settings
  + tenant/user are supplied, via the voice provider path with an 8 s timeout
  and the first 40 catalog slugs in context. Merge is **whitelist-only**:
  `name`, `target_prompt`, `run_time`, `trigger_slug` (strings, ≤ 2000),
  `trigger_kind`, `cadence`, `target_product`, `interval_seconds` (≥ 60),
  `weekday` (0–6), `event_filter` (rules truncated to 50), `explanation`.
  All other baseline fields remain authoritative. Any failure silently returns
  the deterministic baseline. `needs_confirmation` is true exactly for event
  drafts.

## 8. Webhook ingestion and Composio subscriptions

Verification is local HMAC-SHA256 (base64) over
`"{webhook_id}.{timestamp}.{raw_payload}"`, header part prefixed `v1,`, 300 s
timestamp tolerance (absolute difference), timing-safe comparison. **No
Composio API call is made during verification**, so signing-key rotation
cannot break it. Owner resolution: the unverified payload may carry an owner
hint `averqel:{tenant}:{user}` (`metadata.user_id` / `data.user_id` /
`user_id`); if present, only that owner's subscription is tried (missing →
`401`); otherwise **all** subscription rows are tried until one verifies. A
claimed owner that differs from the verifying owner is rejected (`401` owner
mismatch). Ingestion runs on a fresh default-role session (documented RLS
reason), then rebinds tenant+user for owner-scoped writes.

`ComposioService` additions (`backend/app/integrations/services/composio/composio_service.py`):
trigger-type catalog/accessors, connected-account listing, trigger
create/delete, active-trigger listing, and webhook-subscription
get/set/delete. `set_webhook_subscription` calls Composio's
`webhooks.subscriptions.set` with `version="V3"` and requires a returned
`id` + `secret`; the secret is encrypted with the AAD in §3.3;
`enabled_events` defaults to `["composio.trigger.message"]` when the caller
passes `None`. `_ensure_webhook_subscription` builds the URL as
`{AVERQEL_PUBLIC_ORIGIN}/api/v1/automations/webhooks/composio` and fails with
`503` when the origin is unset. The manual `POST /webhook-subscription`
endpoint accepts an arbitrary `webhook_url` string (no public-HTTPS validation
in the audited code) — live delivery therefore requires a publicly reachable
HTTPS endpoint only for the confirmation path, and operators must supply a
valid URL on the manual path themselves.

## 9. Frontend surface

- `frontend/lib/automations-api.ts` — typed client mirroring §3 (CRUD, draft,
  confirm with `{}` body, runs, catalog/accounts/active-triggers, webhook
  subscription including owner secret read, target-conversation listing per
  product), plus `formatScheduleDescription` (reads trigger fields from
  `metadata_json`, §3.2) and `automationTargetLabel`.
- `frontend/app/dashboard/automations/page.tsx` — plain-English "Draft with
  AI" flow (applies draft fields, surfaces `matched_account`), time/event
  builders with connected-account and conversation pickers, pending-confirmation
  badge, `averqelConfirm` dialogs before enabling event automations and before
  destructive/run actions, and a **Session** link
  (`/dashboard/deepspace?conversation=<id>`; consumed by DeepSpace
  `PageClient.tsx` via `useSearchParams` plus a `location.search` re-read for
  in-app navigation). Dashboard nav entry "Automations" (`Clock` icon) added
  in `frontend/app/dashboard/layout.tsx`, which also mounts
  `AutomationAnnouncer` and the Aevora floating pill inside
  `VoiceAssistantProvider`.

## 10. Configuration

Automations add **no new environment variable**. Reused settings:

| Setting | Default | Use |
| --- | --- | --- |
| `AVERQEL_PUBLIC_ORIGIN` (`averqel_public_origin`) | `None` | **Required for event confirmation**: builds `{origin}/api/v1/automations/webhooks/composio`; unset → `503 AUTOMATION_SUBSCRIPTION_NOT_FOUND` |
| Per-owner Composio credential rows | — | Resolved inside `ComposioService._client(tenant_id, user_id)`; no env var |

Examples carry pre-existing values (`.env.localprod.example`:
`https://localhost`; `.env.vps.example`: `https://averqel.com`). A plain
`https://localhost` origin requires a tunnel/domain for live Composio
delivery. No automation-specific service, port, or Compose profile exists —
automations run on the existing API/worker/Celery `deepspace` queue.

## 11. Security boundaries

- **Owner-only RLS + explicit filters** on all four tables (§3.3); every
  service method binds tenant+user context. Worker/webhook paths locate rows
  on the default role only, then rebind and `SET ROLE aks_app`; commits clear
  transaction-local `set_config(..., true)`, so write paths rebind at each
  boundary. The webhook owner is determined by the **verifying secret**; the
  payload owner is an untrusted hint (§8).
- **No silent external triggers:** event automations start
  `pending_confirmation`; the REST confirm endpoint registers the Composio
  trigger only on explicit POST; the chat tool fails closed without
  `user_confirmed=true`; the UI requires `averqelConfirm`. Editing trigger
  fields resets confirmation and unregisters the old trigger (§3.1).
- **Advisory delivery:** speech, realtime broadcast, and notification
  persistence never fail a completed automation run (§5).
- **Email safety:** briefing auto-drafts and `draft_email` create drafts only;
  nothing sends automatically (capability 16 §5).

Idempotency: run `request_id` unique (worker/DeepSpace hand-off key);
Redis NX worker lock (24 h) + `queued`-only execution guard; webhook
composite unique + check-then-insert returning the existing row; notification
idempotency keys per run-status, per todo hour-bucket, per meeting, and per
briefing day; frontend announcer dedupe. `create_run` always generates a fresh
`uuid4` request id — there is no caller-supplied idempotency key on
manual/beat/webhook creation (webhook dedupe is at the event level). Retry
asymmetry: manual queue failure fails the run with 503; webhook queue failure
deletes the run and returns 503 so Composio retries; beat queue failure leaves
the run `queued` (§4). Composio registration failure leaves the automation
`pending_confirmation` with 502. Delete/unregister failures are logged and
swallowed (soft delete still succeeds).

## 12. Known limitations

1. Live external Composio webhooks require a publicly reachable HTTPS
   endpoint at `{AVERQEL_PUBLIC_ORIGIN}/api/v1/automations/webhooks/composio`
   (§8, §10).
2. Manual webhook-subscription URLs are not validated (§8).
3. Drafter LLM refinement is whitelist-merged and optional; the deterministic
   baseline is authoritative for timezone, description, and account (§7).
4. Proactive speech falls back to a deterministic sentence without a
   configured provider (§5); announcer items expire after 120 s in queue (§5).
5. Aevora-targeted automations require an existing Aevora session at create;
   the update-path target guard is an open verification item (§3.1, §6).
6. Paused time automations can still be run manually (§3.1).
7. Beat enqueue failure can orphan a `queued` run (§4).
8. DeepSpace-targeted runs produce no automation notification (§4, §5).
9. `external_event_id` ORM/migration uniqueness mismatch (§3.3).
10. several `AUTOMATION_*` codes exist in the error registry without confirmed
    emission sites (release/05 §2.7).

## 13. Testing

Backend (`pytest -m unit_no_db` unless integration):

- `test_automations_drafter.py` — sender/repo filters, catalog matching,
  offline warnings, time schedules, empty-text rejection, tool registration,
  confirm-requires-`user_confirmed`, draft-without-creating.
- `test_automations_logic.py` — `compute_next_run` cadences/bad timezone,
  `match_event_filter`, dotted-path lookup, owner-id parsing, HMAC verify.
- `test_proactive_automations.py` — speech text, shared DeepSpace
  `request_id`, target validation, auto-created conversation, LLM-preferred
  speech with fallback, alert payloads, drafter refine/fallback, meeting
  watcher scheduling.
- `test_automations_worker_routing.py` — task queue routing to `deepspace`,
  dispatch in Beat schedule.
- `backend/tests/integration/test_automations_crud.py` (isolated runner
  only) — time CRUD + run lifecycle, event pending state, cross-tenant
  isolation, target requirements, beat claims, signed webhook
  create/enqueue/dedupe, worker completion notification + announcement.

Frontend: `frontend/tests/unit/features/automations/{automation-announcer,automations-page,plain-english-creator}.test.tsx`
— announcer speak/silent/queue/dedupe behavior, page empty state and pickers,
plain-English draft flow.

Not covered: live Composio webhook delivery (requires a public endpoint);
the F1/F2/F4 verification items in §3; beat orphan-run recovery.

## Related documentation

- [05-scheduled-jobs.md](05-scheduled-jobs.md) — scheduling substrate
- [16-daily-briefing-openui.md](16-daily-briefing-openui.md) — briefing
  generation, schedules, and the `proactive_daily_briefing` alert
- [13-workspace-productivity-and-desktop.md](13-workspace-productivity-and-desktop.md)
- [`../workspace/04-deepspace-and-aevora-integration.md`](../workspace/04-deepspace-and-aevora-integration.md)
- In-app help: `frontend/app/documentation/automation/page.tsx`
