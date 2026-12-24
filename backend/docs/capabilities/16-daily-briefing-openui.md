# 16. Daily Briefing and OpenUI generation

## 1. Purpose and scope

The Daily Briefing surface at `/dashboard/briefing` renders a personalized,
LLM-authored workspace page assembled from synchronized lanes of live data:
open and overdue todos, unread notifications, active schedules, pinned items,
connected inbox and calendar sources, automation activity, explicit memory
entries, auto-drafted email replies, live weather, news headlines, and
discovered stories.

The page is **not** rendered from AverQel rich-Markdown fences (the format used
by DeepSpace, Query, and Aevora chat responses; see
[12-rich-markdown-and-interactive-ui.md](12-rich-markdown-and-interactive-ui.md)).
The briefing uses a separate, dedicated format — **OpenUI Lang** — evaluated by
the `@openuidev/react-lang` renderer against a fixed AverQel component library
in `frontend/features/openui/library.tsx`. The two formats share component
names in places, but they are different specifications, different prompts, and
different renderers. Chat prompts must not contain `openui-lang` fences for the
briefing surface (asserted by
`backend/tests/unit/test_rich_markdown_prompt_parity.py`).

Four independent triggers produce briefing content:

| Trigger | Entry point | Result |
| --- | --- | --- |
| Page load | `GET /api/v1/workspace/briefing/openui/latest` | Returns the persisted snapshot if one exists; otherwise the page starts a streaming generation |
| Manual refresh | `POST /api/v1/workspace/briefing/openui/stream` | Streams a regenerated page lane by lane over SSE |
| Schedule | Celery Beat `deepspace.dispatch_briefing_schedules` (every minute) | Pre-generates and persists the snapshot, creates email reply drafts, writes a notification, and publishes a proactive alert |
| Chat/voice tool | `workspace_briefing` (`get_briefing`) | Returns the live briefing JSON to the model. Does **not** generate, stream, or persist an OpenUI program |

## 2. End-to-end flow

```text
TRIGGERS
├─ Page mount (frontend/app/dashboard/briefing/page.tsx)
│    GET /workspace/briefing/schedule
│    GET /workspace/briefing/openui/latest
│      ├─ saved code non-empty → render it, do not generate
│      └─ none/empty → POST /workspace/briefing/openui/stream
├─ Refresh button → clear in-memory code → POST .../openui/stream
├─ Beat: deepspace.dispatch_briefing_schedules (every minute)
│    for each due kind="daily_briefing" schedule:
│      build_live_daily_briefing() → generate_and_persist_briefing_openui()
│      → reply drafts → notification + proactive alert → advance next_run_at
└─ Tool workspace_briefing(get_briefing) → live briefing JSON only

GENERATION (shared by streaming and worker paths)
  build_live_daily_briefing(db, auth)
    ├─ WorkspaceService.build_daily_briefing()          (database base)
    └─ InboxCalendarService: list_inbox(6) + list_calendar_events(6)
       via connected MCP servers, 8 s timeout each
       SIDE EFFECT: if connected sources exist, ensure_briefing_schedule()
  compact_briefing_snapshot()                            (bounded snapshot)
  enrich_briefing_snapshot()
    ├─ database: automations activity, memory context, drafts-ready state
    └─ async: Open-Meteo weather, SearXNG news, SearXNG discover
  plan_briefing_lanes()                                  (14 lanes, §3)
  ProviderSelectionService.resolve_chat(...) → candidates[0] only
  per lane, in parallel:
    build_lane_messages() → provider stream (temperature 0.25,
      reasoning disabled) → buffer all tokens →
      namespace_lane_code() → status ready | empty | error
  merge_lane_programs()                                  (§4)
  upsert_briefing_snapshot()                             (§6)

STREAMING PATH ONLY
  SSE meta {snapshot, provider, model, lanes} →
  per finished lane (as_completed, not per token):
    SSE lane {lane_id, status, code = merged-so-far, lanes} →
  SSE done {ok, code, lanes, generated_at} or SSE error {code, message}

FRONTEND RENDER
  BriefingOpenUIRenderer(response=code, isStreaming, onEmailToTodo)
    → @openuidev/react-lang Renderer, library=briefingOpenUILibrary,
      root="BriefingPage", Zod-validated component props
```

Generation buffers each lane completely before emitting it; provider token
streaming is never exposed to the client. Lanes appear block by block as they
finish.

## 3. Lanes

`plan_briefing_lanes()` (`backend/app/workspace/briefing_openui/lanes.py`)
returns the always-present `summary` lane first, followed by active dynamic
lanes ordered by descending score, plus a skipped list with machine-readable
reasons. Each lane is a frozen dataclass carrying `id`, `label`, `prefix`,
`score`, `components` (the allowlist taught in that lane's prompt), `data`, and
`guidance`.

| Lane id | Label | Prefix | Active when | Data supplied |
| --- | --- | --- | --- | --- |
| `summary` | Summary & KPIs | `ln_sum` | Always (score 1000, pinned first) | Greeting, summary text, active persona, connected sources, KPI stats |
| `inbox` | Inbox Highlights | `ln_em` | `recent_emails` non-empty | Recent emails, per-sender counts |
| `tasks` | Tasks & Priorities | `ln_td` | `top_todos` non-empty | Top todos, open/overdue/due-today counts |
| `calendar` | Calendar & Agenda | `ln_cal` | `upcoming_events` non-empty | Upcoming events |
| `analytics` | Visual Analytics | `ln_an` | At least 2 non-zero metrics | Metric list, email/event counts |
| `alerts_schedules` | Alerts & Schedules | `ln_al` | Notifications or schedules exist | Unread notifications, active schedules |
| `pins` | Pinned Findings | `ln_pn` | `recent_pins` non-empty | Recent pins |
| `focus_plan` | Today's Focus Plan | `ln_fp` | Emails, todos, or notifications exist | Overdue/due counts, top todos (5), emails (5), notifications (4) |
| `automations_activity` | Automations | `ln_au` | Automations exist | Automations (limit 8), pending-confirmation count |
| `memory_context` | Memory Context | `ln_mem` | Memories exist | Active memories (limit 8) |
| `drafts_ready` | Drafts Ready | `ln_dr` | `drafts_ready.count > 0` | Drafted-message state (§5) |
| `weather` | Live Weather | `ln_wx` | Weather enrichment returned a city | Weather object, verbatim |
| `news` | Live Headlines | `ln_nw` | News enrichment returned items | Headlines with URL/title/source/thumbnail/snippet |
| `discover` | Discover | `ln_ds` | Discover enrichment returned items | Topic and items, verbatim |

Skip reasons are stable strings: `no_emails`, `no_todos`, `no_events`,
`insufficient_metrics`, `no_alerts_or_schedules`, `no_pins`, `no_items`,
`no_automations`, `no_memories`, `no_drafts`, `unavailable`, `no_headlines`,
`no_stories`.

### 3.1 Data sources upstream of the lanes

- **Database base** (`WorkspaceService.build_daily_briefing`): pending/in-progress
  todos (limit 100; overdue is `due_at < now`, due-today is `due_at ≤ now + 24h`);
  unread, non-dismissed notifications (limit 10, grouped by title+message —
  note the unread statistic is therefore capped by that limit); active
  schedules across all kinds (limit 10); connected mail/calendar names; recent
  pins (limit 5 — the pinned-items statistic is the length of that capped list,
  not a true total); the active persona. The greeting is the literal string
  `Daily Workspace Briefing`.
- **Live sources** (`build_live_daily_briefing`): MCP-backed inbox (limit 6)
  and calendar events (limit 6) from connected servers; source names are merged
  and deduplicated into `connected_sources`, and the recent-email/event counts
  in the stats are overwritten with the live values.
- **Enrichment** (`enrichment.py`): every source fails independently to an empty
  value; no enrichment failure aborts generation.
  - Automations: tenant/user rows with `status != "deleted"`, newest first,
    limit 8, fields `{id, name (≤140), status, trigger_kind, next_run_at}`.
  - Memories: `AgentMemory` rows with `status == "active"` for the tenant/user
    (string identifiers), limit 8, fields `{id, key (≤100), value (≤220)}`.
  - Drafts ready: the user's `kind="daily_briefing"` schedule metadata field
    `drafted_message_ids`, reported as `{count, message_ids (last 10), last_run_at}`.
  - Weather: Open-Meteo geocoding + forecast (no API key), default city
    `Berlin`, 12 hourly and 7 daily entries, WMO weather-code labels.
  - News/discover: local SearXNG instance, limit 6 each, deduplicated by URL,
    restricted to valid absolute http(s) URLs with a dot in the host; titles
    truncated to 160 chars, snippets to 220; favicons via Google's favicon
    service; thumbnails upgraded to HD variants where the source encodes them,
    with an `og:image` scrape fallback (4 s, first 64 KB, HTML only).
    The discover query derives from, in order: caller-supplied topics, the
    first memory whose key matches interest/topic/focus/project/goal keywords,
    pin-title words longer than 3 characters (up to 5), or the fixed fallback
    `artificial intelligence software engineering trends`. The news query is the
    topics value or `top world technology business news today`.

### 3.2 Compact snapshot bounds

`compact_briefing_snapshot()` bounds what reaches the model: todos ≤ 12
(title ≤ 180), notifications ≤ 10 (title ≤ 160, message ≤ 240), schedules ≤ 8
(name ≤ 120), pins ≤ 8 (title ≤ 160, excerpt ≤ 240), emails ≤ 12 (subject ≤ 180,
from ≤ 160, snippet ≤ 260 after unwrapping dict-shaped payloads), events ≤ 10
(summary ≤ 180). The persona is reduced to `{name}` only. The same enriched
snapshot is both persisted (§6) and sent to the selected external LLM provider;
email subjects/snippets, todo titles, and memory values (≤ 220 chars) therefore
leave the deployment boundary on every generation. Operators must treat
provider selection for briefing generation as a data-egress decision.

## 4. Lane programs and merge

Each lane prompt teaches a positional-argument-only OpenUI dialect: assignments
of the form `variable = Component(arg, ...)`, object literals `{...}`, and
arrays `[...]`. Named arguments (`items=`, `title=`, `children=`) are forbidden
by the prompts and stripped by the backend normalizer if produced anyway.

`namespace_lane_code()` post-processes each lane's buffered output:

1. Markdown code fences are stripped.
2. JS-style named arguments inside PascalCase component calls are removed;
   object-literal keys (lowercase) are preserved.
3. `CardSection` is normalized to exactly three arguments with the third
   argument as an array (single children are wrapped; one level of arrays is
   flattened; calls with fewer than three arguments are left untouched).
4. Declared variables (`name = ...`) are prefixed with the lane prefix
   (`ln_em_root`, …). Prefixing skips double-quoted string contents. The lane
   root is the variable named `root`, else `lane`, else the first declared
   variable. A lane with no declared assignment is dropped with status `empty`.

`merge_lane_programs()` composes the final program deterministically:

- The line `root = BriefingPage([...])` is emitted **first**; lane blocks and
  the footer follow. Forward references rely on OpenUI Lang hoisting.
- Wide lanes (`weather`, `inbox`, `analytics`, `news`, `discover`) are placed
  full-width: the summary lane on top, then up to the first two wide lanes,
  then compact lanes chunked into `SectionGrid(2|3, [...])` rows (chunks of 3,
  except a remainder of 4 which becomes 2+2; a single remainder is appended
  bare), then any remaining wide lanes.
- A hardcoded footer `_bf_footer_links = ActionLinks([...])` links to Todos,
  Inbox, Pins, Notifications, and Automations.

There is no content-level deduplication across lanes: the same email may
legitimately appear in both the inbox lane and the focus-plan lane. There is
also **no backend component-allowlist check, no OpenUI parse, and no retry**:
unknown component names or invalid props pass through to the frontend, where
validation is limited to the renderer's Zod schemas (see §7).

### Legacy helpers

`build_briefing_openui_messages()` (single-pass prompt; accepts a custom
library prompt capped at 40,000 chars) and
`build_briefing_openui_snapshot_program()` (deterministic program builder) in
`prompt.py` have no production caller; the live path uses
`build_lane_messages()` (`lanes.py`) exclusively. The frontend sends a
generated library prompt (`library_prompt`, from
`getBriefingOpenUIPrompt()`) with every stream request, and the backend
explicitly discards it (`stream_briefing_openui_events`, argument marked
`# noqa: ARG001`). Lane component signatures are therefore hand-maintained
strings in `lanes.py` and can drift from `frontend/features/openui/library.tsx`;
keeping them in sync is a review responsibility, not an enforced invariant.

## 5. Schedule semantics

Briefing schedules are rows in `deepspace_schedules` with
`kind = "daily_briefing"` (the column default is `"deepspace"`; migration
`20261220_0001`). `conversation_id` is nullable for this kind (migration
`20261220_0002`) because briefing schedules are user-level jobs, not chat-bound.
Exactly one briefing schedule per tenant/user is assumed by the service
(`scalar_one_or_none`); duplicates raise inside the getters and are swallowed
to `None`.

| Field | Source | Rules |
| --- | --- | --- |
| `interval_minutes` | `BriefingScheduleCreate`, default 1440 | 60–43200 |
| `timezone` | `metadata_json.timezone` | IANA name validated via `ZoneInfo`; computation default `UTC` |
| `run_time` | `metadata_json.run_time` | `HH:MM` (24-hour), schedule API and REST only |
| `enabled` | create field / `status` | `active` or `paused` |

`compute_next_briefing_run_at(now, interval, metadata)`:

- If a valid `run_time` is set, the next run is the next occurrence of that
  local wall-clock time strictly after now (today if still ahead, otherwise
  tomorrow), converted to UTC. **The interval is then ignored** — the cadence
  is effectively daily. DST gap/ambiguity is not specially handled (plain
  `replace()` on a ZoneInfo-aware datetime).
- Otherwise the next run is `now + interval_minutes`.

Dispatch is not per-schedule cron. Celery Beat runs
`deepspace.dispatch_briefing_schedules` every minute; the worker claims due
rows (`status="active" AND next_run_at <= now AND kind="daily_briefing"`,
`FOR UPDATE SKIP LOCKED`, limit 100). The regular dispatcher
(`dispatch_schedules`) filters to `kind="deepspace"` only, so briefing rows are
never dispatched as chat runs.

Per due schedule, the worker:

1. Builds the live briefing (failure yields `briefing=None`; the schedule
   still advances).
2. Calls `generate_and_persist_briefing_openui()` in `asyncio.run`
   (best-effort; exceptions are swallowed and the worker continues).
3. If recent emails exist, lists the inbox (limit 10) and creates up to 5 email
   **reply drafts** — never sends. Drafts are deduplicated by message id
   against `metadata_json.drafted_message_ids` (ring capped at 200 ids).
   Known limitation: the `create_draft` return value is ignored; a draft the
   MCP tool reports as not created (`{"created": false}`) is still counted and
   its message id is still marked seen. Only exceptions skip counting.
4. Persists a `UserNotification`
   (`event_domain="briefing"`, `event_type="daily_briefing"`,
   `idempotency_key="briefing-{schedule_id}-{YYYYMMDD}"` — one entry per UTC
   day) and publishes a `proactive_daily_briefing` realtime alert
   unconditionally after the existence check, so the announcement fires even
   when the notification row already existed.
5. Sets `last_run_at` and advances `next_run_at` via
   `compute_next_briefing_run_at(...)`, committing once after all schedules.

The stored `schedule.prompt` text is ignored by this worker; behavior is
hardcoded, unlike regular DeepSpace schedules.

### 5.1 Auto-creation side effect (must be understood by operators)

`build_live_daily_briefing()` calls `ensure_briefing_schedule()` whenever at
least one mail/calendar source is connected. `ensure_briefing_schedule()` on an
existing row delegates to `update_briefing_schedule(status="active", ...)`, and
a non-`None` interval is treated as a schedule-time change. Observable
consequences of **any** live briefing build (GET `/briefing`, the stream route,
the worker) with a connected source:

- A paused briefing schedule is silently re-activated.
- `next_run_at` is recomputed and pushed forward.

Users who pause the briefing schedule but keep a mail/calendar source connected
will therefore see the schedule re-enabled on the next briefing load. This is
current code behavior, documented here as a limitation, not as intended
configuration semantics.

## 6. Persistence

`workspace_briefing_snapshots` (migration `20261222_0001`, model
`WorkspaceBriefingSnapshot` in `backend/app/workspace/models.py`, registered in
`model_registry.py`) stores exactly one row per `(tenant_id, user_id)`,
overwritten in place on every successful generation (`upsert_briefing_snapshot`).

| Column | Type | Notes |
| --- | --- | --- |
| `id` | String PK (UUID7-with-fallback) | |
| `tenant_id`, `user_id` | String, indexed | **Not** UUID foreign keys; string equality scopes every query. No cascade on tenant/user deletion — orphan rows are possible |
| `openui_code` | Text | Full merged OpenUI Lang program |
| `provider` | String(64), nullable | Provider type that generated the snapshot |
| `model` | String(160), nullable | Model name that generated the snapshot |
| `lanes_json` | JSON, default `[]` | `[{id, label, status}]` including skipped lanes |
| `snapshot_json` | JSON, default `{}` | Enriched compact snapshot (§3.2) |
| `generated_at`, `updated_at` | DateTime(tz) | Both set to now on every upsert |

Constraints: unique `(tenant_id, user_id)`
(`uq_workspace_briefing_snapshots_tenant_user`) plus a composite index.

Lifecycle rules:

- **No versioning, no history, no TTL, no retention or purge job.** A new
  generation replaces the previous page entirely. Partial lane success
  overwrites with the partial page.
- Failed generation (no provider, all lanes empty/error, empty merge) returns
  `None` / an SSE error **before** upsert, so the previous snapshot survives.
- `get_latest_briefing_snapshot()` returns `None` when the row is missing or
  `openui_code` is blank; otherwise
  `{code, provider, model, lanes, snapshot, generated_at, updated_at}`.
- Account erasure does not reach this table through foreign-key cascade
  (§8).

## 7. API contract

All routes are under `/api/v1/workspace`, require `Depends(get_auth_context)`,
and scope by the authenticated tenant/user. Schemas:
`BriefingScheduleCreate`, `BriefingScheduleUpdate`, `BriefingScheduleOut`,
`BriefingOpenUIStreamRequest` in `backend/app/workspace/schemas.py`; handlers in
`backend/app/workspace/api/router.py`.

| Method & path | Behavior | Response / errors |
| --- | --- | --- |
| `GET /briefing/summary` | Database-only briefing (`build_daily_briefing`); no MCP calls. Used by the dashboard Today panel | `DailyBriefingResponse` without `recent_emails`/`upcoming_events` |
| `GET /briefing` | Live briefing (`build_live_daily_briefing`); **side effect:** auto-creates/re-activates the schedule when sources are connected (§5.1) | Base briefing + live emails/events |
| `GET /briefing/openui/latest` | Latest persisted snapshot | Snapshot object or `null` with HTTP 200 (never 404) |
| `GET /briefing/weather?city=Berlin` | Live weather for the widget city switcher (query `city`, 1–80 chars) | Weather dict, or `null` with HTTP 200 on any failure |
| `POST /briefing/openui/stream` | Streaming generation. Body `BriefingOpenUIStreamRequest{library_prompt? (≤40000, ignored), weather_city? (≤80), topics? (≤200)}`; the frontend sends only `library_prompt` | HTTP 200 SSE immediately (`text/event-stream`, `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`). Failures are SSE `error` events, not HTTP status codes: `no_chat_provider` (no usable provider), `stream_failed` (all lanes failed) |
| `GET /briefing/schedule` | Current user's briefing schedule | `BriefingScheduleOut` or `null` |
| `POST /briefing/schedule` (201) | Create, or re-enable/re-time an existing schedule. Note: on the existing-row branch, `name` and `enabled=false` are ignored | `BriefingScheduleOut`. Invalid timezone → `422 INVALID_TIMEZONE`; non-UUID tenant/user → `400 INVALID_ID` |
| `PATCH /briefing/schedule` | Update `status` (`active\|paused`), `interval_minutes`, `name`, `timezone`, `run_time`; timezone/interval/run_time changes recompute `next_run_at` | `404 BRIEFING_SCHEDULE_NOT_FOUND` when no schedule exists **and also when the service swallows an internal error** (e.g. an invalid timezone becomes a misleading 404) |
| `DELETE /briefing/schedule` (204) | Delete the schedule | Empty 204; `404 BRIEFING_SCHEDULE_NOT_FOUND` if none. Known frontend mismatch: `deleteBriefingSchedule()` parses a JSON body from the 204 response and rejects; the page surfaces a `scheduleError` and keeps the local schedule state. The route contract (204) is authoritative |

Chat/voice access (`workspace_briefing` tool, `agent_tools.py`): operations
`get_briefing` (default), `get_schedule`, `create_schedule`, `pause_schedule`,
`resume_schedule`, `delete_schedule`, `update_interval`, with typed arguments
`{operation, name (≤160), interval_minutes (60–43200)}`
(`WorkspaceBriefingArguments` in `tool_registry.py`). The tool schema has **no**
timezone/run_time fields; those are reachable only through REST. The tool mode
is `write` in both DeepSpace registries (`tool_registry.py`, `runtime_policy.py`)
with `write_serial` concurrency — i.e. approval-gated like other workspace
writes. `get_briefing` returns live briefing JSON to the model; it does not
render the OpenUI page (see
[`workspace/04-deepspace-and-aevora-integration.md`](../workspace/04-deepspace-and-aevora-integration.md)).

### 7.1 SSE protocol

Custom Server-Sent Events over POST (not NDJSON, not the chat delta protocol):
`event: <name>\ndata: <json>\n\n`.

| Event | Payload | Meaning |
| --- | --- | --- |
| `meta` | `{snapshot, provider, model, lanes}` | Emitted first; `provider`/`model` are `null` when no provider is available |
| `lane` | `{lane_id, status, code, lanes}` | Emitted per finished lane; `code` is the merged-so-far program |
| `done` | `{ok: true, code, lanes, generated_at}` | Terminal success |
| `error` | `{code, message}` | Terminal failure (`no_chat_provider`, `stream_failed`) |

The frontend consumer (`frontend/features/openui/stream.ts`) reads
`response.body`, splits frames on blank lines, and parses `event:`/`data:`
lines with a 180 s fetch timeout. It replaces the store's `code` wholesale on
each `lane`/`done` event. The parser also tolerates a legacy `chunk {delta}`
event that the current backend never emits.

Provider invocation inside generation: OpenAI-compatible providers are called
directly over httpx to `<base>/chat/completions` (SSE `data:` lines, `[DONE]`
terminator), trying no-reasoning variants in order —
`{"reasoning_effort": "none"}`, `{"chat_template_kwargs": {"enable_thinking": false}}`,
`{"thinking": {"type": "disabled"}}`, `{}` — advancing only on HTTP 400;
responses ≥ 400 raise. Provider types `anthropic`, `google`, `manus`, and
`opencode-zen` (or an empty base URL) bypass httpx and use the provider
registry's chat binding with `temperature=0.25`, `stream=True`,
`reasoning_enabled=False`, `reasoning_effort="none"`. Timeouts: 90 s total,
15 s connect. There is no fallback to later provider candidates: generation
uses `candidates[0]` from
`ProviderSelectionService.resolve_chat(allow_live_model_discovery=False, record_audit=False)`.

## 8. Frontend surface

`frontend/app/dashboard/briefing/page.tsx` uses a module-singleton external
store (`frontend/features/openui/briefing-store.ts`, via
`useSyncExternalStore`) holding `{code, generatedAt, streaming, loadingFromDb,
lanes, meta, error, dbChecked}`. The store lives outside React, so an in-flight
stream survives in-app navigation; the controller is not aborted on unmount.
There is **no realtime subscription on this page**: a snapshot generated by the
worker on another device is picked up only on the next full page load or a
manual Refresh, and within a session `dbChecked` prevents re-reading the
database after the first load.

Behavior:

- On mount: load the schedule, then load the persisted snapshot once per
  session. If no saved code exists (or the load fails), streaming generation
  starts automatically. If saved code exists, it renders without generating.
- Refresh clears the in-memory code immediately, aborts any active stream,
  reloads the schedule, and regenerates. The previously persisted snapshot
  remains in the database and is the fallback on the next page load.
- While streaming, lane chips show per-lane status (ready/error/running).
  Header chips show the model name and either "Running parallel lanes…" or
  "Saved in DB · HH:MM".
- The schedule bar (outside the renderer) shows Active/Paused state and the
  next run, with Enable/Pause/Resume/Remove controls. Enable sends only
  `{name: "Daily Briefing", interval_minutes: 1440, enabled: true}` — **there is
  no timezone/run_time/interval editing UI anywhere in the frontend**, and the
  TypeScript `BriefingScheduleOut`/create/update types lag the backend schema
  (no `timezone`/`run_time` fields).
- Errors render as an amber `role="alert"` banner; when a `meta.snapshot` is
  present and no code was produced, its summary sentence is appended. There is
  no deterministic fallback program in the live path (§4): with no provider or
  all lanes failed, the page shows the banner and an empty body (skeleton only
  while loading/streaming).

Card interactions (from `library.tsx`):

| Component | Interaction |
| --- | --- |
| `EmailListBlock` | "+ Todo" button → `POST /workspace/inbox/to-todo` (todo `source="mail"`, project `Inbox`), with local busy/Added state. Rejections are not caught by the page handler |
| `NewsFeedBlock` | Whole-card external links (`target="_blank"`, `rel="noopener noreferrer"`) |
| `DiscoverCardsBlock` | "Ask DeepSpace" → `/dashboard/deepspace?prompt=Summarize and analyze: {title} ({url})`; "Pin" → `workspaceApi.createPin(...)` with local Saved state (no catch) |
| `WeatherWidgetBlock` | °C/°F toggle (local state); city switcher → `GET /workspace/briefing/weather?city=…`, replacing local widget state only (not persisted, briefing not regenerated) |
| `TabsPanel` / `AccordionBlock` / charts | Local UI state only |

## 9. Component library and validation

`briefingOpenUILibrary = createLibrary({root: "BriefingPage", components: [...38]})`
in `frontend/features/openui/library.tsx` (`@openuidev/react-lang ^1.4.1`,
`@openuidev/react-ui ^0.20.8`, `zod ^4.6.7` in `frontend/package.json`;
`zustand` is installed but the briefing store does not use it):

- **Layout:** `BriefingPage`, `HeroBanner`, `KpiRow`, `KpiCard`, `SectionGrid`,
  `CardSection`, `CalloutBanner`, `TabsPanel`, `TabItem`, `AccordionBlock`.
- **Workspace data:** `TodoListBlock`, `EmailListBlock`, `CalendarListBlock`,
  `NotificationListBlock`, `ScheduleListBlock`, `PinListBlock`,
  `WeatherWidgetBlock`, `NewsFeedBlock`, `DiscoverCardsBlock`, `TagRowBlock`.
- **Charts/infographics:** `BarChartBlock`, `HorizontalBarChartBlock`,
  `LineChartBlock`, `AreaChartBlock`, `PieChartBlock`, `RadialChartBlock`,
  `RadarChartBlock`, `FunnelChartBlock`, `SegmentedBarBlock`,
  `SingleStackedBarBlock`, `ScatterChartBlock`, `HeatmapChartBlock`,
  `CalendarHeatmapBlock`, `MiniSparklineBlock`, `ProgressListBlock`,
  `DataTableBlock`, `MarkdownNote`, `ActionLinks`.
  Chart primitives come from `@openuidev/react-ui`; the rest are AverQel
  `defineComponent`s with Zod v4 object schemas.

Validation is layered, with explicit gaps:

1. **Prompt layer:** per-lane component allowlists and "never fabricate"
   instructions. Instruction-only; not enforced.
2. **Backend code layer:** fence stripping, named-argument stripping,
   `CardSection` arity fixing, variable namespacing (§4). No component
   allowlist check, no OpenUI parse, no length cap, no retry.
3. **Frontend layer:** the `@openuidev/react-lang` renderer plus per-component
   Zod schemas (required fields, enums such as `KpiCard.tone`,
   `CalloutBanner.tone`, `SectionGrid.columns` 1–3). Behavior of the library on
   invalid props or unknown components is internal to the package and is not
   verifiable from repository code; the briefing page does not pass
   `BriefingOpenUIRenderer.onError`, so renderer errors are not surfaced by
   application code. Most list components additionally null-guard empty data
   and coerce numbers.

XSS posture: no `dangerouslySetInnerHTML`/`innerHTML` in the library or
renderer. `MarkdownNote` renders plain React text (it is not Markdown despite
the name). News/discover URLs pass `safeHttpUrl` (http/https with a dot in the
hostname); external links use `target="_blank" rel="noopener noreferrer"`;
thumbnails/favicons render with `loading="lazy"` and
`referrerPolicy="no-referrer"` (one fallback favicon image omits the
referrer policy — minor inconsistency). `ActionLinks` only allows hrefs
starting with `/dashboard/`. Model-supplied strings are rendered as React text
throughout. The renderer hardcodes `<ThemeProvider mode="light">` from
`@openuidev/react-ui` and scopes all OpenUI CSS under `.openui-briefing-scope`
(`openui-theme.css`), mapping `--openui-*` tokens onto AverQel surface tokens;
dark-mode behavior of the chart primitives under the forced light theme is
package-internal and unverified.

## 10. Configuration

There are **no** `BRIEFING_*` or `OPENUI_*` backend settings. Effective
configuration:

| Setting | Default | Purpose |
| --- | --- | --- |
| `AKS_SEARXNG_BASE_URL` (`searxng_base_url`) | `http://searxng:8080` | SearXNG base URL for news/discover enrichment. Note: compose files set the unprefixed `SEARXNG_BASE_URL`; under the `AKS_` settings prefix that name is ignored by `Settings` and the default (coincidentally identical) applies. Verify before relying on compose-level override |
| `SEARXNG_SECRET` | — (service secret) | Secret for the SearXNG service itself (`backend/services/searxng/settings.yml`); briefing code never reads it |
| Provider selection (database-stored) | `candidates[0]` only | Briefing generation always uses the first resolved chat candidate with live model discovery disabled. No briefing-specific model/provider env override exists |

Hardcoded (no env control): default weather city `Berlin`; Open-Meteo,
geocoding, and favicon URLs; default news/discover queries; lane thresholds and
prompts; provider timeout 90 s; frontend stream timeout 180 s; MCP list timeout
8 s; SearXNG 12 s and og:image 4 s; Beat `crontab(minute="*")`; generation
temperature 0.25.

`OPENUI_TELEMETRY_DISABLED=1` appears only in
`frontend/docs/openui-integration-map.md`; it is not set by any package script
or build configuration found in the repository and must be treated as
unverified.

## 11. Security and tenant isolation

- Every route requires authentication; tenant/user identity comes from
  `AuthContext`, never from the request body. Snapshot storage queries filter
  on string equality of both identifiers (§6).
- The schedule is user-level state: exactly one per tenant/user, addressed by
  `(tenant_id, user_id)`, never by a client-supplied id.
- Email side effects are draft-only, at every layer: the worker creates reply
  drafts via the connected MCP mail server and never sends; the
  `workspace_briefing` tool guidance states drafts only.
- Data egress: the enriched snapshot (email subjects/snippets, todo titles,
  memory values, notification text) is sent to the external LLM provider
  selected for generation and persisted indefinitely (§6). Deployments that
  connect non-public mail/memory sources must select the briefing provider
  accordingly. There is no per-field redaction before the provider call beyond
  the length bounds in §3.2.
- No audit log entry is written for briefing generation; traceability is the
  snapshot row itself (`provider`, `model`, `generated_at`) plus DeepSpace
  schedule-run history for worker executions.

## 12. Migrations

| Revision | Change |
| --- | --- |
| `20261220_0001` | Adds `deepspace_schedules.kind` (`String(32)`, `NOT NULL`, server default `"deepspace"`) + index |
| `20261220_0002` | Makes `deepspace_schedules.conversation_id` nullable |
| `20261222_0001` | Creates `workspace_briefing_snapshots` (§6) |

Chain: `20261220_0001 → 20261220_0002 → 20261221_0001 (browser tables) →
20261222_0001`. Migration application on any target database requires the
isolated test procedure in
[`../security/isolated-test-runs.md`](../security/isolated-test-runs.md); the
source graph alone is not evidence any target has applied these revisions.

## 13. Testing

Backend (`pytest -m unit_no_db`, SQLite in-memory where a database is used):

- `backend/tests/unit/test_briefing_openui.py` — compact-snapshot bounds and
  snippet cleaning; custom library-prompt preference in the legacy helper;
  no-provider stream emits `meta` + `no_chat_provider`; parallel stream
  persists (mocks `_generate_single_lane`; asserts 6 active lanes for a sample
  briefing, one upsert, `meta`/`lane`/`done` events, skipped status present).
- `backend/tests/unit/test_briefing_openui_lanes.py` — empty snapshot activates
  only `summary` (13 skipped); full snapshot activates all 14 lanes with
  summary first; namespacing collisions and string preservation;
  `CardSection` normalization; named-argument stripping preserving object keys;
  merge root/footer shape; lane prompt scoping; thumbnail/URL helpers.
- `backend/tests/unit/test_briefing_worker.py` — due active schedule runs,
  creates 2 drafts, emits the proactive alert, persists `drafted_message_ids`,
  dedupes on rerun, advances `next_run_at`; paused schedule skipped;
  `compute_next_briefing_run_at` Europe/Berlin 08:00 same/next-day and interval
  fallback. Worker OpenUI generation is exercised only incidentally (no
  snapshot assertion; no provider candidate in the test setup).
- `backend/tests/unit/test_workspace_briefing_schedule.py` — schedule
  get/ensure idempotence and tenant isolation, dict shape, pause/resume/retime,
  delete, schema defaults, agent-tool operations, registry mode `write` with
  `write_serial`.

Frontend:

- `frontend/tests/unit/features/openui/briefing-openui.test.tsx` — library root
  is `BriefingPage` and a required component subset is present (the asserted
  subset omits several real components); `getBriefingOpenUIPrompt()` contains
  expected component names.
- `frontend/e2e/briefing-schedule.spec.ts` — route-mocked Enable → Pause →
  Resume → Remove lifecycle. Does not mock or assert `openui/latest` or
  `openui/stream` and does not render OpenUI content.

Notable untested paths: `storage.py` get/upsert against a real database and the
`20261222_0001` migration; all briefing HTTP routes (including schedule
POST/PATCH/DELETE branches, the invalid-timezone-to-404 masking, and the
DELETE 204 vs frontend `parseJson` mismatch); timezone/run_time end to end;
the `ensure_briefing_schedule` re-activation side effect (§5.1); worker
snapshot persistence and the `created: false` draft-counting limitation;
provider invocation branches (httpx 400-variant walk, registry path) and
per-lane error/empty statuses; enrichment HTTP behavior (only thumbnail helpers
are tested); frontend stream parser, store load/refresh/abort semantics,
renderer behavior on invalid props/unknown components, and component
interactions.

## 14. Known limitations (current code behavior)

1. `ensure_briefing_schedule()` re-activates a paused schedule and recomputes
   `next_run_at` on any live briefing build with a connected source (§5.1).
2. When `run_time` is set, `interval_minutes` is ignored (§5).
3. PATCH schedule errors can surface as a misleading `404` (§7).
4. Frontend schedule deletion expects a JSON body from a 204 response and
   fails locally (§7).
5. Worker counts drafts the MCP tool reports as not created (§5).
6. Snapshot retention is indefinite and single-row; account erasure has no
   cascade path into `workspace_briefing_snapshots` (§6, §11).
7. Provider choice is `candidates[0]` with no fallback (§7.1).
8. The client-sent `library_prompt` is discarded; lane signatures are
   hand-maintained and can drift from the frontend library (§4).
9. Invalid/unknown component handling in the renderer is package-internal and
   unverified (§9).
10. `AKS_SEARXNG_BASE_URL` vs compose `SEARXNG_BASE_URL` naming mismatch (§10).

## 15. Related documentation

- [13-workspace-productivity-and-desktop.md](13-workspace-productivity-and-desktop.md)
  — workspace capability overview
- [05-scheduled-jobs.md](05-scheduled-jobs.md) — schedules, automations, dispatch
- [12-rich-markdown-and-interactive-ui.md](12-rich-markdown-and-interactive-ui.md)
  — the separate chat rich-Markdown format
- [14-proactive-automations-and-aevora.md](14-proactive-automations-and-aevora.md)
  — proactive alerts, including the briefing announcement
- [`../workspace/01-architecture-and-api.md`](../workspace/01-architecture-and-api.md),
  [`../workspace/03-services-and-business-logic.md`](../workspace/03-services-and-business-logic.md),
  [`../workspace/05-frontend-surfaces.md`](../workspace/05-frontend-surfaces.md)
  — workspace API, services, and frontend surfaces
- `frontend/docs/openui-integration-map.md` — frontend integration map
  (briefing-only OpenUI; shared-chat OpenUI described there does not exist in
  this tree)
