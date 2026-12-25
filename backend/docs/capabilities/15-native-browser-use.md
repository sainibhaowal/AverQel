# 15. Native browser-use capability (DeepSpace + Aevora)

## 1. What it does

AverQel provides a dedicated, isolated browser automation capability for
DeepSpace and Aevora so an assistant can log in, fill forms, and click through
public web workflows end to end. It is deliberately separate from the read-only
[Controlled browser research](03-browser-research.md) profile
(`research-renderer`, read-only `/content`), which never performs
side-effecting interactions. The two systems use different workers, tokens,
Squid configurations, Compose profiles, and environment families (§8).

The native capability:

1. Runs browser execution only in an isolated Playwright worker
   (`backend/services/browser-worker/server.mjs`) on an internal container network.
   The API process never launches or controls a host/desktop browser.
2. Requires per-site approval before an agent opens any site (`browser_site`
   approval kind), enforced by owner-only RLS on `browser_site_approvals`.
3. Supports human handoff (`browser_handoff` approval kind) for CAPTCHA, MFA,
   payment, consent, or anything requiring the user personally.
4. Scrubs `fill` values from observations and results so secrets never appear
   in tool request events, results, approval records, logs, SSE, or frontend
   display. **`select` values are not redacted** (§6).
5. Restricts navigation to public HTTPS on port 443, blocks private/link-local
   IP targets and service hostnames, and routes all egress through Squid with
   private-destination deny ACLs (SSRF protection, §6).
6. Renders the live session into an in-app right-sidebar panel in both
   products, driven by polling JPEG screenshots — there is no screencast, CDP
   stream, or WebRTC (§5).

Execution is **synchronous request/response HTTP** between the API and the
worker. There is no Celery queue, Redis pub/sub, or WebSocket/SSE for the
browser itself (`celery_app.py` contains no browser tasks); DeepSpace `browser_task`
calls execute inline inside the existing `deepspace.run` turn, and Aevora calls
execute inline in the voice pipeline.

### 1.1 Headless only

The worker launches Chromium with `headless: true` hardcoded
(`server.mjs`). **There is no headful/headed mode and no environment toggle.**
"Watching the browser" means the sidebar panel rendering periodic JPEG frames
from the headless page (§5), or the panel's ExternalLink button opening the
site root in the user's own system browser — a separate browser with no shared
cookies or session (§5.3).

## 2. Architecture

```text
 DeepSpace model ────────► chat_service.py   (browser_task tool; preflight →
 (browser_task tool)       pause turn → resume server-side)
 Aevora model ───────────► aevora_tools.py   (browser_task spec; pending
 (browser_task spec)       result → frontend resume_prompt → model re-call)
 Right-sidebar panel ────► SandboxBrowserPanel via lib/browser-api.ts
 (user click/type/open)    shared /browser/session* routes,
                           product=deepspace|aevora
                                        │
                                        ▼
              BrowserAutomationService (app.browser.service)
               • RLS binding (tenant + user contexts)
               • approvals (browser_site / browser_handoff)
               • BrowserSessionRecord ↔ worker_session_id
               • sanitize/scrub worker results
                    │ DB (PostgreSQL, owner-only RLS)   │ HTTP + Bearer token
                    ▼                                   ▼
        browser_site_approvals / browser_approvals   BrowserWorkerClient (httpx)
        browser_sessions                                  │
                                                          ▼
                                              browser-worker:3030 (Node, raw http)
                                              playwright-core 1.51.0,
                                              chromium headless, proxy→Squid
                                                          │ http://browser-egress-proxy:3128
                                                          ▼
                                              browser-egress-proxy (Squid, port 443 only)
                                                          ▼
                                              public HTTPS :443 only
```

Distinct system not to conflated with this capability:
`backend/app/deepspace/services/research/browser_reader.py` + `backend/services/research-renderer/`
(`AKS_DEEPSPACE_RESEARCH_BROWSER_*`, port 3010, profile `research-browser`) is
the **read-only** research renderer behind `read_url`/`web_fetch` fallback. It
cannot interact with pages, forms, or logins.

## 3. Security boundaries

| Boundary | How it is enforced |
| --- | --- |
| Sandbox-only execution | Worker is `backend/services/browser-worker/` with its own `Dockerfile`, `squid.conf`, and `package.json` (only `playwright-core`). Compose `browser-use` profile places it on the `browser_worker` network (`internal: true`); no host port is published (`expose` only). Squid is dual-homed on `browser_worker` + `browser_egress` (non-internal) and is the only egress path. API and Celery worker join `browser_worker`; the worker container has no route to PostgreSQL/Redis/MinIO |
| Token-auth worker API | `Authorization: Bearer <token>` compared with `crypto.timingSafeEqual`; unauthorized requests receive a stealth `404 {"error":"not_found"}` (except unauthenticated `/health`). Token must be ≥ 32 chars or the worker throws at startup (container restart-loops under `restart: unless-stopped`). Compose wires API-side `AKS_BROWSER_WORKER_TOKEN` → worker-side `BROWSER_WORKER_TOKEN`; the two names are distinct (§8) |
| Per-site approval | `browser_site_approvals` table with owner-only RLS (`app.tenant_id` + `app.user_id`, forced). Agent `open` preflights the approved site; cross-site main-frame navigation returns `blocked_site`. Site approvals themselves **never expire** — they persist until revoked or denied |
| Human handoff | `handoff` is backend state, not a worker action. `browser_handoff` approval gates taking over; denied/cancelled handoff closes the worker session |
| No fill-value leakage | Worker scrubs fill values in-memory from observations; backend defensively redacts public `fill` arguments (`fill value` → `[redacted]`); URL query/fragment stripped for display and durable public inputs. **`select` values are retained** in public arguments and display (§6) |
| Tenant/user scoping | All DB writes bind tenant+user contexts **and** add explicit query filters (defense in depth over RLS). Session scope key is `(tenant_id, user_id, product, conversation_id)`; `conversation_id = NULL` is a distinct scope |
| Bounded resources | Session TTL with 900 s hard cap, max 50 sites per session, max 60 actions per session (worker env `BROWSER_MAX_ACTIONS`, §8), max 4 worker sessions per worker process (`BROWSER_MAX_SESSIONS`) — the session cap is **global per process, not per tenant/user** (§6), bounded observation/body sizes |
| Public HTTPS only | Backend and worker URL validators reject non-HTTPS, credentials, non-443 ports, IP literals, and blocked hostnames (§6) |

Container hardening: `read_only: true`, `cap_drop: ["ALL"]` (Squid adds back
only `SETUID`/`SETGID`), `no-new-privileges: true` on the worker (the Squid
service has **no** `security_opt` in either compose file), `init: true`,
`USER pwuser` in the image, tmpfs `/tmp` 512m. **No CPU, memory, or PID limits
are set for `browser-worker` or `browser-egress-proxy` in either compose
file** — unlike the sandbox executor (§01). Resource bounding for the browser
relies on the in-code TTL/action/session caps above.

## 4. Backend implementation

- `backend/app/browser/policy.py` — site/URL validation
  (`validate_browser_url`, `validate_site`, `sanitize_display_url`,
  `browser_available`); the blocked-hostname regex and its exact anchoring are
  specified in §6.
- `backend/app/browser/actions.py` — `BROWSER_ACTIONS` canonical action set,
  strict per-action field allowlists (unexpected non-`None` fields rejected),
  `public_browser_arguments` redaction.
- `backend/app/browser/models.py` — `BrowserSiteApproval`, `BrowserApproval`,
  `BrowserSessionRecord`; registered in `model_registry.py`.
- `backend/app/browser/client.py` — token-authenticated worker HTTP client
  (`follow_redirects=False`, `trust_env=False`, timeout clamped 5–30 s,
  connect 3 s). No retries anywhere: transient HTTP failure raises
  `browser_unavailable`; malformed responses raise `invalid_worker_response`.
- `backend/app/browser/service.py` — `BrowserAutomationService`: owner-scoped
  approval/session/worker orchestration, preflight/execute/continue flows,
  panel operations (`panel_open_url`, `panel_frame`, `panel_input`,
  `panel_close`), result sanitization.
- `backend/app/browser/api.py` — shared `/browser/*` router (§4.1).
- `backend/app/voice/api/aevora_browser_routes.py` — Aevora
  `/voice/aevora/browser/*` approval/site routes (§4.2).
- `backend/app/deepspace/api/chats.py` — canonical DeepSpace approval
  resolution (§4.3).
- `backend/app/deepspace/services/chat/chat_service.py` — `browser_task`
  declaration, write-mode policy, preflight/pause/resume wiring,
  `DEEPSPACE_AGENT_POLICY` browser guidance (discover-tools-first,
  observe-before-act).
- `backend/app/voice/services/aevora_tools.py` — `browser_task` spec (hidden
  entirely when `browser_available` is false), pending payloads, execution
  through the browser service. Aevora identity/guidance in
  `aevora/constants.py` (`AEVORA_SYSTEM_IDENTITY`).
- `backend/app/voice/services/aevora/pipeline/tool_events.py` — browser display-result
  sanitization (elements ≤ 80, options ≤ 12, safe URLs), `pending_approval`
  attachment, blocked-site summary. In the **sequential** tool batch, execution
  stops after a pending approval (later calls receive a synthetic blocked
  result); whether the parallel `asyncio.gather` branch has the same guard is
  an open verification item (§10).
- `backend/app/voice/services/aevora/providers/llm_stream.py` / `pipeline_ws.py` /
  `live_adapters.py` — on pending approval the turn returns immediately (no
  further LLM reply). Live adapters substitute a model-safe pending payload
  ("do not retry"); the OpenAI path additionally suppresses `response.create`
  while approval is pending. The pipeline **preemptive cached-reply** path is
  disabled for workspace/browser utterances by the `_needs_live_tools` keyword
  gate (`pipeline_ws.py`).
- `backend/app/voice/services/aevora_sessions.py` — persisted `toolEvents` and
  `toolTimeline` are rebuilt sanitized on **both** save and load (fill values
  redacted, URL query/fragment stripped, 50-event cap); serialized messages
  emit both keys; session store sets **tenant + user** context; voice-context
  window is the last 8 messages × 200 chars.
- `backend/app/system/schemas/errors.py` — `APPROVAL_EXPIRED`,
  `APPROVAL_INVALID`, `INVALID_DECISION` registered (see §10 on emission).
- `backend/app/core/config.py` — `AKS_` browser worker settings (§8).
- `backend/alembic/versions/20261221_0001_browser_agent_tables.py` — tables +
  owner-only RLS, `aks_app` grants, `down_revision = "20261220_0002"`. Current
  source head is `20261222_0001` (briefing snapshots); `20261221_0001` is no
  longer head (see [`../release/05-post-v1-8-0-change-index.md`](../release/05-post-v1-8-0-change-index.md)).

Worker:

- `backend/services/browser-worker/server.mjs` — Node ESM raw `node:http` service (no
  framework), `playwright-core 1.51.0`, image
  `mcr.microsoft.com/playwright:v1.51.0-jammy`, `pwuser`, internal port 3030.
  Internal API (§4.4): token-authenticated session create/act/observe/sites/
  screenshot/input/delete plus unauthenticated `GET /health`.
- `backend/services/browser-worker/squid.conf` — HTTPS/port-443-only, private-destination
  and internal-hostname deny ACLs, no caching, `via off`, `forwarded_for delete`.
- `backend/services/browser-worker/Dockerfile` / `package.json` — worker image.

Compose (both `docker-compose.yml` and `docker-compose.prod.yml`):

- `browser-worker` and `browser-egress-proxy` services under the
  `browser-use` profile on `browser_worker` (internal) / `browser_egress`
  networks; API and Celery worker receive the three `AKS_BROWSER_WORKER_*`
  variables and join `browser_worker`.
- `backend/.env.vps.example` / `backend/.env.localprod.example` — disabled by
  default (`AKS_BROWSER_WORKER_ENABLED=false`, comment: keep disabled until the
  `browser-use` profile passes its smoke test).

### 4.1 Shared public routes (`/api/v1/browser/*`)

All routes require `get_auth_context` **and** `queries:run`. Tenant/user always
come from the auth context, never the body. Router in
`backend/app/browser/api.py` (`prefix="/browser"`).

| Method & path | Request | Response | Errors |
| --- | --- | --- | --- |
| `GET /browser/approvals` | query `product` (`deepspace\|aevora`, optional), `conversation_id` (optional UUID) | `{"items": [...]}` unexpired pending approvals, owner-scoped. Approval shape: `{approval_id, product, conversation_id, kind, approval_kind, action, site, status, tool_input (redacted), message, resolution_note, requested_at, resolved_at, expires_at}` | 401/403 standard |
| `POST /browser/approvals/{approval_id}` | query as above; body `{decision: "approved"\|"denied", note? ≤1000}` (`extra="forbid"`) | `{approval_id, kind, approval_kind, product, conversation_id, decision, status, site, note, resume_prompt}` | `APPROVAL_NOT_FOUND` 404, `APPROVAL_EXPIRED` 410, `APPROVAL_ALREADY_RESOLVED` 409, `APPROVAL_INVALID` 400, `INVALID_DECISION` 400 |
| `GET /browser/sites` | — | `{"items": [{site, approved_at, created_at}]}` approved and not revoked only | — |
| `DELETE /browser/sites/{site}` | path `site` | `{revoked, site, closed_sessions}` | `VALIDATION_ERROR` 400 for invalid site |
| `GET /browser/session` | query `product` (default `deepspace`), `conversation_id?` | `{active, session_id (database row id, not worker id), site, url, expires_at, approved_sites[]}`; inactive → `active: false` with nulls. **Does not require availability** — returns inactive state when the browser is disabled | — |
| `POST /browser/session/open` | query as above; body `{url: 4–2048 chars}` (bare hostnames get `https://` prepended) | `{active: true, session_id, site, url, title, expires_at}` | `VALIDATION_ERROR` 400 (policy), `browser_unavailable` and other service codes 400 |
| `GET /browser/session/frame` | query as above, `width` 360–1920, `height` 360–1600 | `image/jpeg`, `Cache-Control: no-store`, `X-Browser-Url`/`X-Browser-Title` headers (URL-quoted sanitized values) | `session_not_found` → **404**, anything else → **502** |
| `POST /browser/session/input` | query as above; body `{kind: click\|type\|key\|scroll\|back\|forward\|reload, x?/y? 0.0–1.0, text? ≤2000, key? ≤32, delta_x?/delta_y? ±2000}` (`extra="forbid"`) | Worker result `{ok, url, title}` | `session_not_found` → 404, else 400 |
| `DELETE /browser/session` | query as above | `{closed: true, closed_sessions: {status: "closed", action: "close", closed_sessions: n, message}}` (nested shape) | — |

### 4.2 Aevora routes (`/api/v1/voice/aevora/browser/*`)

`GET/POST /approvals`, `GET/DELETE /sites` with `product` forced to `aevora`
and `conversation_id` as a query parameter; the decision body type is
`AevoraBrowserApprovalDecisionRequest` (identical fields). **No frontend code
calls these routes**: the Aevora approval card and panel use the shared
`/browser/*` routes with `?product=aevora`. The Aevora routes exist and are
functional duplicates retained for the voice API surface. There are no
Aevora-specific panel-session routes; the Aevora panel uses shared
`/browser/session*`.

### 4.3 DeepSpace canonical approval resolution

`POST /api/v1/deepspace/chats/{conversation_id}/approvals/{approval_id}` (body
`{decision, note?}`) is what `ChatClient.tsx` calls. It records the
runtime-store decision **first**, then resolves the browser row, and returns
`{approval_id, decision, tool_name, status: "resolved", browser: true, kind?,
site?, note?, resume_prompt? | browser_error?}`. Errors: `APPROVAL_NOT_FOUND`
404, `APPROVAL_EXPIRED` 410 (also expires the runtime checkpoint),
`APPROVAL_ALREADY_RESOLVED` 409. Resume execution happens later via the chat
stream with `resume_approval_id`.

### 4.4 Internal worker API (`http://browser-worker:3030`, not public)

Auth: `Authorization: Bearer <BROWSER_WORKER_TOKEN>` (`timingSafeEqual`);
unauthorized → stealth `404 {"error":"not_found"}` for everything except
health. Session ids must match `^[a-f0-9-]{36}$` (enforced worker-side and in
`client.py`).

| Method & path | Auth | Body/params | Success |
| --- | --- | --- | --- |
| `GET /health` | none | — | `200 {ok, sessions, max_sessions}` |
| `POST /sessions` | Bearer | `{allowed_sites[] (≤50), ttl_seconds}` | `201 {session_id, expires_at, site: ""}` |
| `POST /sessions/{id}/act` | Bearer | action object (§4.5) | `200` observation |
| `POST /sessions/{id}/observe` | Bearer | body ignored | `200` observation |
| `POST /sessions/{id}/sites` | Bearer | `{site}` | `200 {session_id, allowed_sites[]}` |
| `DELETE /sessions/{id}` | Bearer | — | `200 {closed: true}` (idempotent) |
| `GET /sessions/{id}/screenshot?w=&h=` | Bearer | `w`/`h` clamped 360–1920 / 360–1600 | `200 image/jpeg` + `X-Browser-Url`/`X-Browser-Title`, `no-store` |
| `POST /sessions/{id}/input` | Bearer | `{kind, x, y, text, key, delta_x, delta_y}` | `200 {ok, url, title}` |

Worker error codes: `session_not_found` 404, `session_limit` 429,
`action_budget_exhausted` 429, `payload_too_large` 413, `blocked_url`,
`invalid_url`, `blocked_site`, `invalid_input`, `element_not_found`,
`action_timeout` 504, `screenshot_timeout` 504, `invalid_json`, `worker_error`
500. Request bodies are capped at 32 KiB. Action/screenshot timeouts use
`Promise.race` — the underlying Playwright action is **not cancelled** on
timeout and may still complete in the worker.

`BrowserWorkerClient.healthy()` exists but has no callers; readiness gating is
compose-healthcheck-level only.

### 4.5 Model tool contract (`browser_task`)

One tool name in both products. Canonical actions (`BROWSER_ACTIONS` in
`actions.py`), with strict per-action field allowlists:

| Action | Required | Optional | Limits | Worker? |
| --- | --- | --- | --- | --- |
| `open` | `url` | — | public HTTPS only (policy) | yes |
| `observe` | — | — | — | yes |
| `click` | `ref` (`^e[1-9]\d{0,2}$`) | — | — | yes |
| `fill` | `ref`, `value` (string, may be `""`) | — | ≤ 4000 chars | yes |
| `press` | `key` | `ref` | 14-key allowlist: `Enter Tab Escape Backspace Delete ArrowDown ArrowUp ArrowLeft ArrowRight PageDown PageUp Home End Space` | yes |
| `select` | `ref`, `value` (non-empty ≤ 240) | — | — | yes |
| `scroll` | — | `direction` (default `down`), `amount` (default 600) | direction ∈ `up down top bottom`; amount 50–5000 | yes |
| `back` | — | — | — | yes |
| `wait` | — | `seconds` (default 1.0) | 0.2–5 | yes |
| `handoff` | `message` 1–1000 chars | — | backend-only | no |
| `close` | — | — | backend-only (closes DB + worker sessions for the scope, cancels pending approvals) | no |

Tool mode is `write` in both DeepSpace registries
(`tool_registry.py`, `runtime_policy.py`) with serialized execution. The tool
is offered only when `browser_available(settings)` is true. Provider-schema
limits are looser than backend validation in one place (`key ≤ 30` in schema
vs the 14-key allowlist) — disallowed keys pass schema validation and fail in
`actions.py`. The DeepSpace provider schema additionally requires
`url`/`ref`/`value`/`key`/`message` per action via model validators.

Approval behavior (identical service logic for both products, via `product=`):

- `open` on a **new site** → creates/reuses a pending `browser_site` approval,
  returns `{status: "pending_approval", approval_id, approval_kind:
  "browser_site", site, action: "open", message, expires_at, tool_input}` and
  stops. No per-action confirmation thereafter.
- `open` on an **already-approved site** → executes immediately (creates a
  worker session if none is active; otherwise adds the site).
- `handoff` → **always** requires approval; requires an active session
  (else `{status: "error", error_code: "no_active_session"}`). Approved →
  `{status: "handoff_resolved", …}`; denied/cancelled → session closed,
  `{status: "handoff_cancelled"}`.
- All other actions require an active session (else `no_active_session`).
- `close` → closes all active sessions for the
  `(tenant, user, product, conversation)` scope and cancels its pending
  approvals.

Result shape (worker observation sanitized by the service):
`{status: "ok"|"blocked_site", action, site, url (query/fragment stripped),
title ≤300, text ≤12000, elements[≤80]{ref, tag, role, label, input_type,
href?, checked?, required?, options[≤12]}, remaining_actions, blocked_site?,
dialog?}`. Errors: `{status: "error", error ≤500, error_code}`.

Observations: the worker scans `a[href], button, input, select, textarea` and
selected ARIA roles, keeps ≤ 80 **visible, enabled, non-`aria-hidden`**
elements, stamps `data-averqel-ref="eN"`, and collapses body text (worker cap
14000 chars → backend cap 12000). Refs are positional per observation and go
stale after navigation.

### 4.6 Session and approval data model

Migration `20261221_0001` (current source head is `20261222_0001`). All three
tables: `ENABLE` + `FORCE` RLS with `<table>_owner_only` policies
(`tenant_id::text = current_setting('app.tenant_id', true) AND user_id::text =
current_setting('app.user_id', true)`), grants to `aks_app`; the service
additionally binds tenant+user context and filters explicitly on every query.

**`browser_site_approvals`** — durable per-owner site consent:
`id` PK, `tenant_id` FK→tenants CASCADE, `user_id` FK→users CASCADE,
`site` String(253), `decision` ∈ `approved|denied`, `approved_at?`,
`revoked_at?`, timestamps. Unique `(tenant_id, user_id, site)`. **No expiry.**

**`browser_approvals`** — one approval request:
`id`, `tenant_id`, `user_id`, `product` ∈ `deepspace|aevora`,
`conversation_id?` (no FK), `kind` ∈ `browser_site|browser_handoff`, `site?`,
`worker_session_id?`, `status` ∈ `pending|approved|denied|expired|cancelled`
(default `pending`), `tool_input` JSON, `message`, `resolution_note?`,
`requested_at`, `resolved_at?`, `expires_at?`, timestamps. Index
`(tenant_id, user_id, status)`.

**`browser_sessions`** — ownership metadata for an ephemeral worker session:
`id`, `tenant_id`, `user_id`, `product`, `conversation_id?`,
`worker_session_id` String(80) **unique**, `site` default `""`, `status` ∈
`active|closed|expired`, `created_at`, `last_used_at`, `expires_at` NOT NULL
(indexed), `closed_at?`. Index `(tenant_id, user_id, conversation_id)`.

TTLs (settings, clamped in code): site-approval request 1800 s (300–86400);
handoff request 900 s (60–3600); initial worker session 300 s (60–600) with a
**900 s hard cap from creation** (service and worker). Each agent action or
panel input extends expiry by +30 s, never beyond the hard cap. Approvals
expire lazily on list/resolve paths (`expires_at <= now` → 410 on resolve;
`continue_after_approval` returns `{status: "expired"}`). At most one active
worker session exists per scope; expired rows are marked `expired` and closed
worker-side best-effort. A worker `session_not_found` marks the database row
`expired`.

State transitions: approval `pending → approved|denied|expired|cancelled`
(terminal; re-resolve → 409). Denying a `browser_site` writes
`decision="denied", revoked_at=now` and closes active sessions on that
site/conversation. Revoking a site closes active sessions on that site only.
There is no Celery upkeep for these tables.

## 5. Execution flow

1. The model calls `browser_task(action=open, url=...)` on a public HTTPS URL.
2. Backend preflight validates the URL and checks per-site approval. On first
   open of a site it creates a pending `browser_site` approval and returns
   `pending_approval`; execution stops and waits.
3. The user approves or denies in the UI. DeepSpace resumes **server-side**:
   the stream is continued with `resume_approval_id` →
   `continue_after_approval`. Aevora resumes **model-side**: the frontend
   sends `resume_prompt` via `voice.sendLiveText(...)` and there is no
   server-side continue call — resumption depends on the model re-calling
   `browser_task(open, …)` after approval. This asymmetry is current behavior.
4. On approval, a worker session is created if none is active (or the site is
   added to the existing session, max 50 sites), `open` runs, and the scrubbed
   observation is returned.
5. Subsequent actions (`observe`, `click`, `fill`, `press`, `select`,
   `scroll`, `back`, `wait`) run against the active session; `fill` values are
   scrubbed, `select` values are not (§6).
6. `handoff` creates a pending `browser_handoff` approval. Approved handoff
   continues; denied/cancelled handoff closes the session. `close` ends the
   session.
7. Approvals expire lazily before list/resolve; expired resolution returns
   410. Revoking/denying a site closes active sessions on that site.

### 5.1 The sidebar panel (right panel)

The panel is hosted **per product**, not in the dashboard layout
(`frontend/app/dashboard/layout.tsx` has no browser references):

- **DeepSpace:** `PageClient.tsx` renders a resizable right panel
  (`#deepspace-browser-panel`, default width 560, range 320–720, persisted in
  `localStorage averqel_deepspace_browser_pane_width`; draggable separator and
  keyboard resize; full-width stacked below 1024 px). Surfaces: `start`,
  `browser`, `browser-sites`. Header "Right panel" toggle opens it. The panel
  mounts `SandboxBrowserPanel` with the active conversation id.
- **Aevora:** `Workspace.tsx` right pane tabs include `browser` and
  `browser-sites`, mounting the same panel with `product="aevora"` and the
  active Aevora session id.

Shared behavior:

- Panel and agent drive the **same worker session** (same
  `product` + `conversation_id` scope) with no locking: user input and a
  running agent task interoperate on one page concurrently.
- Live view is polling: `GET /browser/session/frame` every **1800 ms** while
  the tab is visible, plus a debounced (180 ms) refresh after input/open and
  on resize. Frames are JPEG (quality 62, CSS scale, animations disabled,
  10 s timeout race). Frame errors are non-fatal: the last frame is retained
  behind a "temporarily delayed" banner.
- Screenshot requests may resize the shared page viewport to the panel size —
  agent observations therefore shift layout with panel size.
- Input forwarding: click (normalized 0–1 coordinates × viewport), type
  (keyboard into the focused element, 1–2000 chars; the mask toggle is UI-only
  and panel typing is not written to the database), key (14-key allowlist;
  the bottom bar renders only Enter/Tab buttons), scroll (`mouse.wheel`,
  ±2000 per axis, bursts coalesced over 70 ms), back/forward/reload. Agent
  actions use Playwright locators instead. No drag, text selection, hover,
  file chooser, or multi-touch.
- One page per worker session: popups/new pages are closed by the worker
  (`context.on("page")`), so page "tabs" are host-UI surfaces over a single
  page; the panel tab strip shows a single tab (page title/site + ×).
- No-session state shows shortcut links (OpenAI, GitHub, Wikipedia, Hacker
  News). Panel states are only `active/inactive × loading/busy/error` — there
  is **no paused state** in the panel (handoff-pending appears on the chat
  approval card, §5.4), and `session.expires_at` is fetched but never displayed.
- **Nothing auto-opens the panel.** Opening happens only through the header
  toggle or the Start launcher; no SSE/tool-event/approval code opens it.
- Closing asymmetry: in **Aevora**, closing the Browser tab or the whole pane
  closes the server session. In **DeepSpace**, closing the Browser tab or
  hiding the panel does **not** close the session — it lives until TTL. The
  panel's own × (non-embedded mode) closes the session in both products.

### 5.2 Panel-initiated open auto-approves the site

`panel_open_url` — used only when the user types a URL into the panel —
**auto-approves the site** (`BrowserSiteApproval decision="approved"`) with no
approval step. User navigation in the panel is itself the consent, and that
approval then also satisfies later agent `open` calls for the site. This is
intentionally different from agent-initiated opens (§4.5).

### 5.3 ExternalLink (system browser)

The panel's ExternalLink button opens the site in the user's system browser
(`window.open(..., "_blank", "noopener,noreferrer")`). This is a **separate**
browser: no cookies or session state are shared with the sandbox. The target
is synthesized as `https://{site}/` (the site root from session state), not
necessarily the current in-sandbox path.

### 5.4 What users see

- **Approval cards (chat surface):** DeepSpace `Thread.tsx` — "Browser approval
  required" with `Isolated browser`/action/site/expiry badges; Approve becomes
  "Approve site", or "Handoff done" for handoff, "Expired" (disabled) when
  expired. Aevora `RunActivity.tsx` — "Browser approval required" / "Human
  handoff required", site+action+expiry badges, "Approve site"/"Handoff done"
  and "Deny"/"Cancel handoff"; resolution via the shared endpoint, then
  `voice.sendLiveText(resume_prompt || fallback)`. Both cards check the local
  expiry timer, show a checking state until it is known, and disable decisions
  after expiry; the server remains authoritative when resolving a request.
  Both cards render redacted `tool_input` as JSON.
- **Browser sites surface:** duplicated `BrowserSitesPanel` components in
  DeepSpace `PageClient.tsx` (rendered from both the legacy workspace panel
  and the right-panel surface) and Aevora `Workspace.tsx`: approved-site list
  with dates and revoke (notice: "`{site}` revoked — active sessions on that
  site were closed.").
- **Fill values and URL query/fragment tokens never appear** in any UI,
  history, SSE, or transcript. **`select` values do appear** in public
  arguments/display (§6).

## 6. Security audit and limitations

1. **No host/desktop browser:** the worker is a separately isolated Playwright
   service; the API talks to it only over an internal token-authenticated HTTP
   boundary. The worker container has no route to application databases,
   queues, or object storage.
2. **SSRF guards (three layers):** (a) backend policy (§6.1); (b) worker route
   interceptor re-validates every request URL string; (c) Squid deny ACLs for
   private/link-local/reserved destination ranges and internal hostnames
   (`.localhost`, `.local`, `.internal`, `.home.arpa`), HTTPS/443 only.
3. **DNS rebinding caveat:** the worker interceptor performs **string checks
   only and does not resolve DNS**. The `policy.py` docstring claim that
   rebinding protection is enforced "in the worker request interceptor" is
   not implemented there; effective protection rests on Squid `dst` ACLs
   evaluated against the resolved IP at proxy time. There is no DNS pinning.
   Documentation must not overclaim worker-side rebinding protection.
4. **Navigation vs subresources:** the per-site allowlist gates **main-frame
   document navigations only**. Subresources (scripts, images, XHR) from any
   public HTTPS host are allowed. Squid policy is deny-private, **not** a
   destination allowlist.
5. **Per-site approval + RLS:** `open` preflights the approved site;
   cross-site main-frame navigation returns `blocked_site`; all rows are
   owner-scoped (§4.6). Panel opens auto-approve (§5.2) — the consent boundary
   therefore includes any site the user themselves navigates to in the panel.
6. **Secret handling:** fill values are scrubbed in-worker (last 50 fill values
   kept in memory for scrubbing) and redacted at the backend; durable/public
   inputs store sanitized display URLs (query/fragment stripped). **Limitation:
   `select` values (≤ 240 chars) are retained in public arguments and display
   results** — only `fill` is redacted — despite DeepSpace prompt text stating
   that fill and select values are hidden. Treat select values as non-secret.
7. **No AuditLog trail:** there is no `AuditLog` write in
   `backend/app/browser/`. The audit trail is the database rows themselves
   (`browser_approvals` with `resolution_note` and timestamps) plus sanitized
   tool activity in DeepSpace runtime steps / Aevora transcripts (re-sanitized
   on save and load). Worker logs capture error names only.
8. **Bounded resources:** session TTL + 900 s hard cap, action budget,
   observation caps (text ≤ 12000 after sanitization, elements ≤ 80, options
   ≤ 12), 32 KiB request bodies, goto 15 s, action race 20 s, screenshot 10 s,
   client timeout 20 s (clamp 5–30). **Limits:** the worker session cap
   (`BROWSER_MAX_SESSIONS`, default 4) is **global per worker process, not per
   tenant/user** — one owner's sessions can exhaust capacity for others
   (`session_limit` 429). No browser-specific HTTP rate limiting exists in
   `api.py`. No CPU/memory/PID container limits are set (§3).
9. **Downloads/uploads:** downloads are cancelled (`acceptDownloads: false` +
   download-cancel handler); dialogs are auto-dismissed (message ≤ 300 kept
   as a one-shot `dialog` in the next observation); service workers are
   blocked; TLS errors are not ignored. **There is no upload capability** — no
   file-input action exists in `BROWSER_ACTIONS`; `fill` on
   `<input type=file>` fails at the Playwright level, unhandled specially.
10. **Auth walls:** there is no auth-wall detection. Password fields appear in
    observations as `{role: "password"}` (label from aria-label/placeholder/
    text). Model guidance (DeepSpace policy, Aevora identity) instructs:
    never enter credentials the user has not supplied for that site; use
    `handoff` for CAPTCHA/MFA/payment/consent. Credential-bearing URLs are
    blocked everywhere.
11. **Approval state cannot diverge (DeepSpace):** DeepSpace resolves the
    runtime checkpoint first, then reconciles the browser row; terminal
    browser states are re-read on resume via `continue_after_approval`.
    Aevora has no equivalent server-side reconciliation (§5 step 3).

Worker page guards (`installRoute`, applied to every request): `about:`/
`data:`/`blob:` continue; any other non-HTTPS scheme aborts; every URL is
re-validated by `publicHttpsUrl`; main-frame navigations must be in the
session's allowed sites (else `blocked_site` is recorded and the navigation
aborted). Browser context: JavaScript enabled, downloads denied, service
workers blocked, TLS errors surfaced, viewport 1280×900, locale `en-US`,
timezone `UTC`.

### 6.1 URL policy (backend `policy.py`, mirrored in `server.mjs`)

- HTTPS only (scheme case-insensitive, normalized to `https`); no
  username/password; port only absent/443; no control characters; length
  ≤ 2048.
- Hostname: IDNA-encoded, ≤ 253 chars, ≥ 2 labels, label regex
  `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`, numeric TLD rejected, all-numeric
  rejected, **IP literals rejected outright** (IPv4 + IPv6).
- Blocked-host regex (both languages):
  `(^|\.)(localhost|local|internal|home\.arpa|host\.docker\.internal|api|postgres|redis|minio|clamav|inference|searxng|research-egress-proxy|browser-egress-proxy|sandbox-executor|browser-worker)$`
  — suffix-anchored, so `foo.localhost` and `x.api` are blocked, but
  `api.example.com` **passes** (the match requires the blocked label to be
  final, after `(^|\.)`). Do not overclaim coverage for mid-name labels.
- `sanitize_display_url`: HTTPS + valid host + port 443 only, strips
  query/fragment, ≤ 1000 chars. Used for all durable/display URLs (approval
  `tool_input`, observations, SSE, Aevora display results, frontend
  `safeBrowserDisplayUrl`).

## 7. Frontend implementation

- `frontend/lib/browser-api.ts` — `listBrowserSites`, `revokeBrowserSite`,
  `listPendingBrowserApprovals`, `resolveBrowserApproval`,
  `getBrowserSessionState`, `openBrowserSessionUrl`,
  `fetchBrowserSessionFrame`, `sendBrowserSessionInput`,
  `closeBrowserSession`; `BrowserApiError {code, status}` parsed from API
  error envelopes.
- `frontend/app/dashboard/deepspace/_components/SandboxBrowserPanel.tsx` —
  shared panel (props `{visible, conversationId, onClose,
  product="deepspace", embedded?}`): toolbar (back/forward/reload/home,
  address form, ExternalLink, "Sandbox active" indicator), single fake tab
  with close-session ×, expand overlay, no-session shortcuts, active `<img>`
  viewport, click/wheel forwarding, bottom type/key bar with mask toggle.
- `frontend/app/dashboard/deepspace/_components/PageClient.tsx` — right panel
  hosting the panel + `BrowserSitesPanel` (§5.1).
- `frontend/app/dashboard/aevora/_components/Workspace.tsx` — Aevora right
  pane browser/browser-sites tabs + `BrowserSitesPanel`.
- `frontend/app/dashboard/deepspace/_components/Thread.tsx` — DeepSpace
  browser approval card (§5.4).
- `frontend/app/dashboard/aevora/_components/RunActivity.tsx` — Aevora browser
  observation/approval/handoff card (`data-testid="aevora-browser-approval"`).
- `frontend/app/dashboard/deepspace/_components/ChatClient.tsx` —
  `resolveMCPApproval` error handling for browser approval errors
  (`APPROVAL_EXPIRED`, `APPROVAL_ALREADY_RESOLVED`, `APPROVAL_NOT_FOUND`).
- `frontend/app/dashboard/deepspace/_lib/thread.ts` — browser pending metadata
  (site, `approval_kind`, `action`, `expires_at`, `browser` flag) preserved
  through history reload.
- `frontend/app/context/VoiceAssistantContext.tsx` — Aevora `browser` display
  result parser, `pendingApproval` event fields, sanitized reload hydration,
  `resume_prompt` resume via `voice.sendLiveText`.

## 8. Configuration

Settings use `env_prefix="AKS_"` (case-insensitive). Compose wires only the
first three variables into API/worker `environment:`; production services also
load an env file, so the TTL/timeout variables can be set there, but the
`.example` files document only three.

| Env var (exact) | Settings field | Default | Bounds | Purpose |
| --- | --- | --- | --- | --- |
| `AKS_BROWSER_WORKER_ENABLED` | `browser_worker_enabled` | `false` | — | Master switch; availability also requires URL + token ≥ 32 chars |
| `AKS_BROWSER_WORKER_URL` | `browser_worker_url` | `None` (examples: `http://browser-worker:3030`) | http/https | Worker base URL |
| `AKS_BROWSER_WORKER_TOKEN` | `browser_worker_token` | `None` | worker enforces ≥ 32 chars | Shared Bearer secret API↔worker |
| `AKS_BROWSER_WORKER_TIMEOUT_SECONDS` | `browser_worker_timeout_seconds` | `20` | 5–30 (client clamps; connect 3 s) | Worker HTTP timeout |
| `AKS_BROWSER_WORKER_SESSION_TTL_SECONDS` | `browser_worker_session_ttl_seconds` | `300` | 60–600 (hard cap 900 s) | Initial session TTL |
| `AKS_BROWSER_WORKER_APPROVAL_TTL_SECONDS` | `browser_worker_approval_ttl_seconds` | `1800` | 300–86400 | `browser_site` approval request expiry |
| `AKS_BROWSER_WORKER_HANDOFF_TTL_SECONDS` | `browser_worker_handoff_ttl_seconds` | `900` | 60–3600 | `browser_handoff` approval expiry |

Worker-process env (set by compose `environment:`; only the first three are
wired): `BROWSER_WORKER_TOKEN` ← `${AKS_BROWSER_WORKER_TOKEN:-}` (≥ 32
required), `BROWSER_EGRESS_PROXY=http://browser-egress-proxy:3128` (hardcoded
in compose; code default identical), `PORT=3030`. Optional, unwired:
`BROWSER_MAX_SESSIONS` (default 4, clamp 1–16), `BROWSER_MAX_ACTIONS`
(default 60, clamp 1–200). Hardcoded worker constants: default TTL 300 s,
hard TTL 900 s, 32 KiB body cap, 14000-char observation cap, 80-element cap;
cleanup sweep every 15 s; SIGTERM/SIGINT close all contexts and the browser.

Distinct research-renderer variables (do not confuse):
`AKS_DEEPSPACE_RESEARCH_BROWSER_ENABLED=false`,
`AKS_DEEPSPACE_RESEARCH_BROWSER_URL=None` (example
`http://research-renderer:3010`), `AKS_DEEPSPACE_RESEARCH_BROWSER_TOKEN=None`.

## 9. Operations

Enable (per target environment, after smoke testing):

```bash
# .env.vps / .env.localprod — strong token, keep the profile opt-in
AKS_BROWSER_WORKER_ENABLED=true
AKS_BROWSER_WORKER_URL=http://browser-worker:3030
AKS_BROWSER_WORKER_TOKEN=<random secret, at least 32 characters>
docker compose --profile browser-use up -d browser-worker browser-egress-proxy
curl -s http://browser-worker:3030/health   # unauthenticated by design; internal network only
```

Failure modes: worker refuses to start with a token < 32 chars (restart loop);
`session_limit` 429 when the process-global session cap is reached; action
timeouts do not cancel the underlying Playwright action (§4.4); there are no
retries — transient HTTP errors surface as `browser_unavailable` and the model
may retry the tool call. The backend `healthy()` probe has no callers, so
availability gating is configuration-level (`browser_available`) plus the
compose healthcheck (`node fetch http://127.0.0.1:3030/health`, 15 s/5 s/×5).

## 10. Verification

Backend unit tests (`pytest -m unit_no_db`):

- `backend/tests/unit/test_browser_policy.py` (9) — URL/SSRF validation,
  display-URL sanitization, public-argument redaction, `browser_available`,
  action set contents.
- `backend/tests/unit/test_browser_service.py` (8) — result sanitization,
  approval transitions (approved/denied/expired/already-resolved), worker
  session-id rejection, select-kept/fill-redacted pinning. Known test defect:
  `FakeWorkerClient.act` appends to a dict and would raise if called —
  `execute()` happy paths are not actually exercised by this file.

Frontend tests:

- `frontend/tests/unit/features/deepspace/sandbox-browser-panel.test.tsx` —
  wheel-burst coalescing, resize-debounced frame sizing, Home button open.
- `frontend/tests/unit/features/aevora/workspace-tabs.test.tsx` — open calls
  `getBrowserSessionState(product="aevora")`; close closes the session;
  cleanup failure still closes the tab and alerts.
- `frontend/tests/unit/features/deepspace/page.test.tsx` — panel presence,
  drag/keyboard resize, width persistence, surfaces reachable.

Not covered (explicit gaps): `server.mjs` entirely (no JS tests for actions,
route interceptor, screenshot/input endpoints, popup/download/dialog handling,
or `publicHttpsUrl` parity); `squid.conf` and compose `browser-use` wiring;
the `/browser/*` HTTP layer (no TestClient tests); panel service methods
(`panel_open_url` auto-approve, frame/input/close, session state);
`execute()`/`preflight()` happy paths, revoke/close/expiry transitions,
handoff flows; DeepSpace preflight/resume integration; Aevora pending flows;
the `20261221_0001` migration/RLS against a database (requires
`./backend/scripts/test-isolated.sh`); any live Playwright/Chromium E2E (no
browser E2E specs exist). `node --check backend/services/browser-worker/server.mjs`
passes (syntax only — not a runtime smoke test).

Open verification items: Aevora parallel tool-batch pending-approval guard
(§4); renderer behavior claims are repo-verified, worker runtime behavior is
not exercised by tests.

### Current implementation status

Backend wiring is complete for DeepSpace and Aevora, including settings,
migration, routes, service, worker, redaction, pending/handoff flows, and the
sidebar panel in both products. The browser worker is **disabled by default**
(`browser_worker_enabled = false`) and requires the `browser-use` Compose
profile plus a ≥ 32-character token before it can execute a live page. Do not
claim production readiness until the worker profile is deployed and
smoke-tested in the target environment, and the §10 gaps are closed or
accepted. This document is distinct from `03-browser-research.md`, which
describes the read-only research renderer and must remain separate from this
interactive browser-use capability.
