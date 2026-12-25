# 05. Post-v1.8.0 change index (committed and working-tree state)

**Reviewed:** 2026-12-23. **Baseline:** tag `v1.8.0` (`efe90e14`).
**Committed head at review:** `47d5fc2a` on branch
`fix/auth-layout-and-caddy-assets` (`v1.8.0-5-g47d5fc2a`).

This index separates three states that must not be conflated:

1. **Committed since `v1.8.0`** — five commits (§1). This is the only content
   attributable to the `v1.8.0` release line after the tag.
2. **Working-tree changes** — a large uncommitted diff (146 tracked files plus
   untracked feature trees: `backend/app/browser/`, `backend/services/browser-worker/`,
   `backend/app/automations/`, `backend/app/workspace/briefing_openui/`,
   `frontend/features/openui/`, and related tests). Nothing in §2–§4 is in any
   released version until it is committed, reviewed, and released.
3. **Deployment state** — no statement in this document is evidence that any
   database or environment has applied a migration or enabled a profile.

## 1. Committed since v1.8.0 (5 commits)

| Commit | Change | Documentation impact |
| --- | --- | --- |
| `271e1945` (PR #130) `fix(ci): wait for green CI and make releases manual` | Release Please is now `workflow_dispatch`-only (no `push: main` trigger), waits up to 130 minutes for a green `CI Passed` check on the exact SHA (`backend/.github/scripts/wait-for-ci-passed.sh`; limits via `CI_PASSED_MAX_ATTEMPTS=120`, `CI_PASSED_POLL_INTERVAL_SECONDS=60`), and requires `refs/heads/main`. `deploy-vps.yml` uses the same script. Tests: `test_release_please.py`, `test_wait_for_ci_passed.py`, `test_release_pipeline_blocking_rules.py`, `test_vps_deploy_workflow.py` | The release process is two manual dispatches: merge (with green CI) → dispatch Release Please to open/update the release PR → merge it → dispatch again to tag and publish. Any document stating that merging to `main` triggers Release Please automatically is stale. See [`01-end-to-end-handoff.md`](01-end-to-end-handoff.md) and [`04-vps-deployment.md`](04-vps-deployment.md) |
| `351a7268` (PR #131) `fix(deploy): switch minio compose image to pgsty/silo` | Compose `minio` service image `minio/minio:latest` → `pgsty/silo:RELEASE.2026-10-26T00-00-00Z`, preserving the `server /data --console-address ":9001"` command, `minio_data:/data` volume, root ownership, and the `http://localhost:9000/minio/health/live` healthcheck. Test: `test_minio_uses_pullable_silo_image_with_existing_data_contract` | Deployment documentation must name the silo image and its data contract, not "MinIO latest". The test-stack image (`soldevelo/minio`) is a different service and must not be substituted |
| `47d5fc2a` `fix(auth): persist auth layout and route animated logo asset` | New `frontend/app/auth/layout.tsx` owns `AuthVideoBackground` and the brand lockup so login↔signup navigation does not remount the video/brand; login/signup pages are card-only; `Caddyfile.localprod` `@frontendAssets` gains `/brand/AverQel_Animated_Letters.svg`. Test: `auth-layout-persistence.test.ts` | Auth page structure is layout-owned; localprod asset routing includes the animated brand SVG (extended further in the working tree, §4) |

Merges `71ec1537` (PR #130) and `3e9b6d53` (PR #131) introduce no additional
changes.

## 2. Working-tree feature families (uncommitted — not in v1.8.0)

### 2.1 Native browser use: headless worker, right-sidebar panel, DeepSpace + Aevora control

- Isolated Playwright (`playwright-core`) worker in `backend/services/browser-worker/`
  (hardcoded `headless: true`; no headful mode exists), behind a Squid egress
  proxy, on internal-only networks under the `browser-use` Compose profile,
  disabled by default (`AKS_BROWSER_WORKER_ENABLED=false`).
- Backend service `backend/app/browser/` (policy, actions, client, service,
  models, API): per-site approvals, human handoff, fill-value redaction,
  owner-only RLS tables (§3), synchronous HTTP to the worker — no Celery queue,
  no WebSocket/SSE for the browser itself.
- One model tool, `browser_task`, in both DeepSpace and Aevora, gated by
  `browser_available(settings)`. DeepSpace pauses/resumes server-side around
  approvals; Aevora resume is model-driven via `resume_prompt`.
- Right-sidebar browser panel in both products (`SandboxBrowserPanel.tsx`,
  polling JPEG frames at 1.8 s, click/wheel/type/key forwarding, shared session
  with the agent). Panel-initiated opens auto-approve the site. No automatic
  panel opening on agent activity.
- Full contract: [`../capabilities/15-native-browser-use.md`](../capabilities/15-native-browser-use.md).
  Read-only research rendering remains a separate system
  ([`../capabilities/03-browser-research.md`](../capabilities/03-browser-research.md)).

### 2.2 Daily Briefing over OpenUI Lang (14 lanes, persisted snapshot)

- Generation in `backend/app/workspace/briefing_openui/` (lanes, enrichment,
  prompt, storage, service): database base + MCP live sources + enrichment
  (automations, memories, drafts-ready, Open-Meteo weather, SearXNG
  news/discover), per-lane parallel model calls, deterministic merge into one
  OpenUI Lang program.
- Frontend renderer `frontend/features/openui/` (`@openuidev/react-lang`,
  38-component library, root `BriefingPage`), SSE stream
  `POST /api/v1/workspace/briefing/openui/stream`, persisted snapshot
  `GET /api/v1/workspace/briefing/openui/latest`, weather lookup route.
- Briefing schedules (`deepspace.dispatch_briefing_schedules`, Beat every
  minute): pre-generates the snapshot, creates up to 5 email reply drafts
  (never sends), writes a daily notification, publishes a proactive alert.
- Full contract: [`../capabilities/16-daily-briefing-openui.md`](../capabilities/16-daily-briefing-openui.md).

### 2.3 Proactive automations and Aevora announcements

- Global automations (`backend/app/automations/`): time and Composio event
  triggers, plain-English drafter (deterministic baseline + optional
  whitelist-merged LLM refinement), HMAC-verified webhook ingestion (300 s
  tolerance, no Composio API call), durable runs with per-target execution
  (Query synchronous, Aevora pipeline, DeepSpace hand-off sharing
  `request_id`), auto-created dedicated DeepSpace sessions.
- Proactive watchers outside automation rows: urgent-todo checker (Beat
  `*/15`), upcoming-meeting checker (Beat `*/10`), briefing dispatcher.
- Announcements: Notification Centre entries plus realtime `automations`
  events with `speech_text`; `AutomationAnnouncer` speaks through Aevora TTS
  only in voice mode (120 s queue expiry). The floating pill is minimized
  chrome only and does not consume automation events.
- Full contract: [`../capabilities/14-proactive-automations-and-aevora.md`](../capabilities/14-proactive-automations-and-aevora.md);
  scheduling integration in [`../capabilities/05-scheduled-jobs.md`](../capabilities/05-scheduled-jobs.md).

### 2.4 Shared-prompt and tool-mode changes (chat surfaces)

- `SHARED_RICH_MARKDOWN_PROMPT` is now visual-first by default; `radar`,
  `gauge`, and `stats` are valid extended fence kinds; a `gallery` fence and
  stricter `card` evaluation/referral payload requirements were added. Query's
  inline visual/table/Mermaid instruction blocks were removed in favor of the
  shared prompt (see [`../capabilities/12-rich-markdown-and-interactive-ui.md`](../capabilities/12-rich-markdown-and-interactive-ui.md)).
- All `workspace_*` tools are now mode `write` in both DeepSpace registries
  (including `workspace_briefing`, previously `read`); `workspace_briefing`
  gained schedule operations and typed arguments. MCP policy blocks in
  DeepSpace are no longer terminal: the policy error is returned to the model,
  and the action is still not executed. Native `discover_tools` calls are
  budgeted per turn (default 6 via a settings fallback name not present in
  `config.py`; see capability 14 flags). Clarification-only detection and
  citation fence-repair behavior changed (details in
  [`../deepspace/04-deepspace-agent-runtime.md`](../deepspace/04-deepspace-agent-runtime.md)).

### 2.5 Aevora alignment changes

- Persisted tool events/timelines are re-sanitized on save **and** load (fill
  values redacted, URL query/fragment stripped); sessions now bind tenant
  **and** user context; voice-context window shrank to 8 messages × 200 chars.
- Latest-turn focus / anti-repetition grounding; a keyword gate disables the
  preemptive cached-reply path for workspace/browser utterances; per-turn
  `[Tools used: …]` suffix persisted in assistant history; pending browser
  approval truncates the turn immediately (Gemini substitutes a model-safe
  payload; the OpenAI path suppresses `response.create` while pending).
- Tool declarations hide `browser_task` when the browser is unavailable.
  Details: [`../aevora/01-pipeline-architecture.md`](../aevora/01-pipeline-architecture.md),
  [`../aevora/04-frontend-ui-orb-and-sessions.md`](../aevora/04-frontend-ui-orb-and-sessions.md).

### 2.6 Realtime client, storage quota locks, Caddy routing

- `frontend/lib/realtime.ts` is now a module-level singleton
  (`SharedRealtimeClient`): one ticket + one socket per tab, fan-out filtered
  by subscriber resources, cursor persisted per tenant/user in `localStorage`
  (`averqel_realtime_cursor:{tenantId}:{userId}`), backoff 1 s doubling to
  30 s (was 500 ms → 10 s), `online` event forces reconnect. Public hook
  signature unchanged. Contract:
  [`../platform/04-realtime-events.md`](../platform/04-realtime-events.md).
- `backend/app/system/services/storage_quota.py`: tenant-row locks changed
  from `FOR UPDATE` to `FOR NO KEY UPDATE` (`key_share=True`) at three sites —
  quota writers still serialize against each other, but foreign-key checks
  referencing the tenant row are no longer blocked. **No quota amounts or
  limits changed.** Covered by `backend/tests/integration/test_storage_quota_locks.py`
  (isolated runner only).
- `backend/ops/caddy/Caddyfile.localprod`: HTTP/2 enabled (`h1 h2`), `@appPaths`
  adds `/`, `@frontendAssets` adds `/favicon.ico`, `/icon.svg`, `/providers/*`
  and widens the logo asset match to `/AverQel Logo/*`. No production Caddyfile
  change is in the working tree; production webhook reachability through the
  existing API proxy is not evidenced by a gateway change here.

### 2.7 Error-code registry additions

`backend/app/system/schemas/errors.py` (`Week2ErrorCode`) gains 21
`AUTOMATION_*` codes and `APPROVAL_EXPIRED`, `APPROVAL_INVALID`,
`INVALID_DECISION`. **Registry membership is not proof of emission:** several
codes (`AUTOMATION_NOT_ACTIVE`, `AUTOMATION_WEBHOOK_DUPLICATE_EVENT`,
`AUTOMATION_NO_COMPOSIO_CREDENTIAL`, `AUTOMATION_EXECUTION_FAILED`,
`AUTOMATION_TRIGGER_UNREGISTER_FAILED`, `AUTOMATION_INVALID_TRIGGER_CONFIG`,
`APPROVAL_INVALID`, `INVALID_DECISION`) were not observed being emitted in the
audited automation/browser code, where most errors are string literals in
`ApiError(...)`. Capabilities 14 and 15 list only codes with confirmed emission
sites. The full registry is a code-level contract, not an API guarantee.

## 3. Migration chain (source graph)

Single source head after the merge revision; verified from revision files in
the working tree. This is a source-graph statement only (§"Deployment state").

| Revision | Change |
| --- | --- |
| `20261219_0001_merge_heads` | No-op merge of `20261028_0001` and `20261208_0001` (resolves the former two-head graph) |
| `20261219_0002_automation_tables` | `automations`, `automation_runs`, `composio_webhook_subscriptions`, `automation_webhook_events` with owner-only RLS |
| `20261220_0001` | `deepspace_schedules.kind` column (default `"deepspace"`) + index |
| `20261220_0002` | `deepspace_schedules.conversation_id` nullable |
| `20261221_0001` | `browser_site_approvals`, `browser_approvals`, `browser_sessions` with owner-only RLS |
| `20261222_0001` | `workspace_briefing_snapshots` (single-row-per-owner, §2.2) |

`20261222_0001` is the current head. Statements in older documents naming
`20261028_0001`/`20261206_0001` as heads, or `20261221_0001` as head, are
historical. Apply migrations only to disposable isolated databases first
([`../security/isolated-test-runs.md`](../security/isolated-test-runs.md)), then
follow the staging procedure in [`04-vps-deployment.md`](04-vps-deployment.md)
per target, recording target, commit, heads, and results.

## 4. Configuration delta (working tree)

New settings (`AKS_` prefix, `backend/app/core/config.py`):

| Variable | Default | Bounds |
| --- | --- | --- |
| `AKS_BROWSER_WORKER_ENABLED` | `false` | availability also requires URL + token |
| `AKS_BROWSER_WORKER_URL` | `None` (examples: `http://browser-worker:3030`) | http/https |
| `AKS_BROWSER_WORKER_TOKEN` | `None` | worker enforces ≥ 32 chars at startup |
| `AKS_BROWSER_WORKER_TIMEOUT_SECONDS` | `20` | 5–30 (client clamps) |
| `AKS_BROWSER_WORKER_SESSION_TTL_SECONDS` | `300` | 60–600 (hard cap 900 s) |
| `AKS_BROWSER_WORKER_APPROVAL_TTL_SECONDS` | `1800` | 300–86400 |
| `AKS_BROWSER_WORKER_HANDOFF_TTL_SECONDS` | `900` | 60–3600 |

Only the first three variables appear in compose `environment:` blocks and in
`.env.localprod.example` / `.env.vps.example`. Automations add **no** new env
var; they reuse `AVERQEL_PUBLIC_ORIGIN` (required for event confirmation) and
existing per-owner Composio credential rows. Briefing adds **no** new env var;
its only effective external setting is `AKS_SEARXNG_BASE_URL` (note the
unprefixed `SEARXNG_BASE_URL` set by compose, which `Settings` ignores;
see capability 16 §10).

## 5. Open verification items (do not document as facts until executed)

These were identified by code audit and deliberately left as limitations in
the capability documents. Each requires a live-route or runtime check before
being stated as behavior:

1. **Automation literal-route shadowing (F1):** single-segment literals
   (`/connected-accounts`, `/active-triggers`, `/webhook-subscription`) are
   declared after `/{automation_id}` in `backend/app/automations/api.py`.
   Whether FastAPI's UUID converter shadows them must be confirmed against a
   live route table.
2. **`AutomationRead` wire shape (F2):** trigger fields live in
   `metadata_json`; top-level `trigger_slug`/`connected_account_id`/
   `event_filter` in read responses are expected to be null/default. Confirm
   against a live response before documenting the wire contract.
3. **Automation update target guard (F4):** updating an automation whose
   resulting product is DeepSpace/Aevora without a conversation may return
   `422 AUTOMATION_TARGET_NOT_FOUND` even for updates that do not touch the
   target. Confirm semantics before documenting.
4. **ORM/migration mismatch (F3):** `automation_webhook_events.external_event_id`
   is single-column `unique=True` in the ORM but composite-unique with
   `automation_id` in migration `20261219_0002`. The database enforces the
   composite only.
5. **Aevora parallel-batch pending guard:** the sequential tool batch stops
   after a pending browser approval; whether the parallel `asyncio.gather`
   branch can still execute post-pending calls was not confirmed by execution.
6. **DNS rebinding enforcement point (browser):** the worker interceptor
   performs string validation only and does not resolve DNS; rebinding
   protection rests on Squid `dst` ACLs evaluated on resolved IPs at proxy
   time. See capability 15 §6.
7. **`OPENUI_TELEMETRY_DISABLED`:** referenced only in
   `frontend/docs/openui-integration-map.md`; no script sets it. Treat as
   documentation-only until a build path is identified.
8. **Shared-chat OpenUI:** `frontend/docs/openui-integration-map.md`,
   `frontend/README.md`, and the pre-existing section of
   [`../platform/01-api-reliability.md`](../platform/01-api-reliability.md)
   describe a shared chat OpenUI system (` ```openui-lang ` fences,
   `openui_state` routes, a generated prompt module) that does not exist in
   this tree. Only the briefing-only system in capability 16 is implemented.
   The shared-chat descriptions are marked superseded in those documents.

## 6. Verification state of the working tree

No live browser-worker smoke test, no isolated-database migration run, and no
end-to-end run of the new automation/briefing/browser routes are recorded in
this index. Unit-test coverage exists per feature (capabilities 14 §Testing,
15 §10, 16 §13) but several paths are explicitly uncovered there — notably
`backend/services/browser-worker/server.mjs`, the `/browser/*` HTTP layer, briefing
HTTP routes, and snapshot storage against a real database. Historical dated
evidence in [`03-current-worktree-change-index.md`](03-current-worktree-change-index.md)
remains valid only for its stated dates and targets and does not extend to
the changes above.

## Related documentation

- [`../capabilities/15-native-browser-use.md`](../capabilities/15-native-browser-use.md)
- [`../capabilities/16-daily-briefing-openui.md`](../capabilities/16-daily-briefing-openui.md)
- [`../capabilities/14-proactive-automations-and-aevora.md`](../capabilities/14-proactive-automations-and-aevora.md)
- [`../capabilities/05-scheduled-jobs.md`](../capabilities/05-scheduled-jobs.md)
- [`03-current-worktree-change-index.md`](03-current-worktree-change-index.md)
  (historical index, superseded for migration heads by §3 above)
