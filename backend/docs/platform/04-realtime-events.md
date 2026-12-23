# 04. Shared realtime events

AverQel uses an authenticated, user-scoped realtime channel for durable UI
state changes. The migrated surfaces are the DeepSpace conversation list,
document status refreshes, storage lifecycle/usage refreshes, and automation
run/proactive-alert announcements; existing DeepSpace response SSE and
collection WebSockets remain unchanged. Note that the Daily Briefing page
does **not** subscribe to this channel — worker-generated snapshots are picked
up on full page load or manual Refresh only (capability 16 §8).

## Contract

The gateway is:

- `WS /api/v1/realtime/ws`
- authorized with the existing `queries:run` permission;
- scoped to the authenticated tenant and user;
- backed by a bounded Redis Stream at
  `averqel:realtime:v1:{tenant_id}:{user_id}`.

Browser clients call `POST /api/v1/realtime/ticket` with their normal
authenticated API session. The endpoint returns an opaque ticket that expires
after 60 seconds. The WebSocket consumes it once from Redis before accepting
the connection. The authenticated API client refreshes a near-expiry access
token before requesting a ticket, so reconnects do not reuse stale JWTs and
access JWTs do not appear in browser WebSocket URLs. Direct JWT/API-key
WebSocket authentication remains available for compatibility with existing
non-browser clients.

Each event contains `event_id`, `type`, `resource`, `data`, and
`occurred_at`. The Redis Stream ID is the replay cursor. The browser stores the
last received cursor, reconnects with it, and automatically receives missed
events still inside the bounded replay window. REST remains authoritative: a
client must re-fetch the affected resource after an event rather than treating
event payloads as permission-bearing state.

## Implemented event publishers and consumers

Conversation create, update, append-content, delete, and bulk delete emit
user-scoped `conversations` events. The
DeepSpace sidebar subscribes to those events and refreshes its authoritative
conversation list without the old ten-second polling loop.

Document ingestion publishes the shared stream alongside its existing
document-status Pub/Sub/SSE path. The documents page uses the shared stream as
an authoritative refresh trigger while retaining its existing SSE status
rendering. Storage retention/archive mutations publish storage events, and the
storage page refreshes from those events instead of a five-second polling loop.

DeepSpace queue transitions and run metrics publish user-scoped events. The
DeepSpace queue view and operational summary use those events for authoritative
snapshot refreshes and no longer use their former visible polling loops. Admin
system metrics use a separate platform-admin-only SSE endpoint backed by the
service-wide Redis metrics counters described below. MCP API actions and
background catalog/lifecycle workers publish `mcp` events; both the MCP
dashboard and inspector consume them.
Document detail status also uses the shared `documents` event stream instead
of a short polling loop.

DeepSpace answer-token streams are intentionally still dedicated per-run SSE
channels. This prevents a high-volume model response from competing with
low-volume application state events.

Automation runs and proactive watchers publish on resource `automations`:
`automation_completed`/`automation_failed` (payload includes
`automation_id`, `run_id`, `trigger_source`, `target_product`,
`conversation_id`, `href`, and advisory `speech_text`) and
`proactive_todo_due`/`proactive_meeting_soon`/`proactive_daily_briefing`.
The sole frontend consumer is `AutomationAnnouncer`
(`frontend/app/dashboard/automations/_components/AutomationAnnouncer.tsx`,
mounted inside `VoiceAssistantProvider`): it speaks `speech_text` through
Aevora TTS only in voice mode, queues behind active speech, retains items
while voice is off, and silently drops items unspoken after 120 s. The
Aevora floating pill does not consume this resource. Contract:
[`../capabilities/14-proactive-automations-and-aevora.md`](../capabilities/14-proactive-automations-and-aevora.md) §5.
Publication is advisory: publish failures are swallowed and never fail the
underlying run.

## Reconnect and failure behavior

The frontend uses a **module-level singleton** (`SharedRealtimeClient` in
`frontend/lib/realtime.ts`): one `POST /realtime/ticket` and one
`/realtime/ws` socket per browser tab, with fan-out to subscribers filtered by
each subscriber's resource set (empty set = all events; the public
`useRealtimeEvents(onEvent, resources)` hook signature and
`connecting|connected|reconnecting|disconnected` states are unchanged).
Reconnect uses exponential backoff starting at **1 s, doubling to 30 s** (was
500 ms → 10 s) and obtains a fresh one-use ticket per attempt. The replay
cursor persists in `localStorage` under
`averqel_realtime_cursor:{tenantId}:{userId}` (tenant from `averqel_tenant_id`,
user from the parsed `averqel_user.id`, both defaulting to `"unknown"`); the
socket URL carries `?ticket=…&last_event_id=<cursor>`. Behavior rules:

- A browser `online` event forces immediate reconnect (backoff reset);
  while `navigator.onLine === false` the client stays `reconnecting` without
  dialing.
- Without `averqel_token` in storage the client reports `disconnected` and
  does not dial.
- The last unsubscribe closes the socket, clears the timer, and removes the
  `online` listener; malformed frames are ignored.
- `NEXT_PUBLIC_E2E_DISABLE_REALTIME=1` still disables the connection.

The affected REST snapshot handles a missed or trimmed cursor; the application
does not delete local state or display an empty list during a transient
connection failure. A browser refresh remains an emergency recovery action,
not a normal synchronization step. Coverage:
`frontend/tests/unit/shared/realtime-singleton.test.tsx`.

## Admin service metrics stream

`GET /api/v1/metrics/summary/stream` is restricted to allowlisted platform
administrators. API and instrumented worker processes atomically update a fixed
set of low-cardinality counters in Redis and publish a change signal. The stream
sends an initial snapshot, then checks for updated totals at one-second
intervals; it sends a heartbeat while idle and closes after five minutes so the
browser can reconnect and reauthenticate. It is separate from the user-scoped
workspace event gateway.

The JSON summary endpoint reads the same counters. Totals are service-wide and
cumulative from `metrics_started_at`; they reset if the Redis metrics hash is
lost or cleared. `metrics_complete=false` means a process observed a failed
counter write, so the UI labels the snapshot as partial. A Redis read or
invalid stored value is reported as unavailable; it must never be displayed as
a successful zero snapshot. The database count covers explicitly instrumented
repository operations, not every SQL statement. Detailed per-process samples
remain available through the internal Prometheus scrape endpoint.

## Security requirements

The gateway never accepts tenant or user identity as authority from event
payloads or query parameters. The server derives both from the authenticated
session used to mint the ticket and subscribes only to that exact stream. Event
payloads are invalidated data, not commands, and must not contain access
tokens, encrypted secrets, raw provider content, or cross-tenant identifiers.

## Scope note

The shared gateway covers the workspace surfaces that have durable mutation
publishers: conversations, documents, storage, queues, DeepSpace run metrics,
MCP state, dashboard invalidation, and automations/proactive alerts.
Dedicated high-volume DeepSpace answer SSE and collection chat WebSockets
remain unchanged. Decorative UI timers and visibility-triggered recovery
loads are not data synchronization channels. The Daily Briefing OpenUI page
and the interactive browser panel are polling/REST surfaces and do not use
this gateway (capabilities 15/16).
