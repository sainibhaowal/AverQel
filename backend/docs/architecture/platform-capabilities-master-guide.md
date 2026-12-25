# AverQel Platform Capabilities — Master Architecture & Engineering Guide

> **Scope:** End-to-end engineering reference covering all workspace, runtime,
> agentic skills, desktop, mobile, automation, notification, MCP, bridge, and
> self-host CLI enhancements across AverQel.

---

## 1. End-to-End System Overview

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        Web["Next.js Web App\n(frontend/)"]
        Desktop["Electron Desktop\n(applications/desktop/)"]
        Mobile["Native Android App\n(applications/mobile/android/)"]
        CLI["Self-Host CLI\n(packages/cli/)"]
    end

    subgraph Edge["API & Control Plane (averqel-api, port 1000, --workers 2)"]
        SkillsAPI["/api/v1/skills\n(+ /search, /install-github)"]
        NotifAPI["/api/v1/notifications/preferences\n(Quiet Hours)"]
        BridgeAPI["/api/v1/desktop-bridge\n(status, invoke, WS)"]
        MCPAPI["/api/v1/mcp & OAuth"]
    end

    subgraph Intelligence["Agentic Runtime (DeepSpace · Query · Aevora)"]
        Retriever["3-Stage Hybrid + JIT Skills\n(retriever + semantic RRF + load_skill)"]
        LoopGuard["ToolLoopGuard\n(cache + fail streaks)"]
        SysWF["System Workflows\n(zero-config provisioner)"]
    end

    subgraph Infra["Data & Workers"]
        PG[("PostgreSQL + pgvector\n(RLS enabled)")]
        Redis[("Redis\n(queues + dedupe + future bridge pub/sub)")]
        Celery["Celery Workers\n(mcp-worker · worker · scheduler)"]
    end

    Web --> Edge
    Desktop --> Edge
    Desktop -- "Outbound WSS\n(default-deny)" --> BridgeAPI
    Mobile --> Edge
    CLI -- "docker compose\n(shell: false)" --> Infra

    SkillsAPI --> Retriever
    NotifAPI --> PG
    MCPAPI --> Celery
    Celery --> SysWF
    SysWF --> PG
    Retriever --> LoopGuard
    LoopGuard --> PG
    Celery --> Redis
```

---

## 2. Rollout & Verification Timeline

```mermaid
flowchart LR
    T1["1. Quiet Hours\nMigration 20261225_0001\n+ modular UI + pill"] --> T2["2. System Workflows\nZero-migration\nMail/Calendar hooks"]
    T2 --> T3["3. Agent Skills\nMigration 20261225_0002\n8 built-ins + GitHub + UI"]
    T3 --> T4["4. ToolLoopGuard\n3-point wiring in\nstream_turn.py"]
    T4 --> T5["5. Desktop Shell\nUpdater · Tray · Login\n+ Bridge"]
    T5 --> T6["6. Native Android\nKotlin/Gradle android/\n+ CI APK workflow"]
    T6 --> T7["7. Self-Host CLI\n10 commands\nport 1000 default"]
    T7 --> T8["8. 3-Stage Skills\nSemantic RRF +\nJIT load_skill(slug)"]
    T8 --> T9["9. Full Verification\n109 tests passed\n0 failed · 0 skipped"]
```

---

## 3. Quiet Hours & Urgency Break-Through

- **Migration:** `backend/alembic/versions/20261225_0001_quiet_hours_preferences.py`
  (`quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`,
  `quiet_hours_urgent_breakthrough` + SQL check constraints).
- **Backend:** `backend/app/notifications/services/quiet_hours.py`
- **Frontend:** `frontend/components/settings/quiet-hours/` + live `Quiet until HH:MM` pill in `NotificationCenter.tsx`.

```mermaid
sequenceDiagram
    participant Beat as Celery Beat
    participant Task as check_proactive_todos / meetings
    participant QH as quiet_hours.py
    participant Redis as Redis Dedupe
    participant User as Notification Center / Aevora

    Beat->>Task: Run scheduled check
    Task->>QH: should_suppress_for_quiet_hours(urgency)
    alt Inside 22:00-08:00 and urgency == "routine"
        QH-->>Task: True (suppress)
        Note over Task,Redis: Dedupe key NOT consumed — alert retries after quiet hours
    else Outside quiet hours OR urgency == "urgent"
        QH-->>Task: False (allow)
        Task->>Redis: SET NX dedupe key
        Task->>User: Persist notification + broadcast Aevora alert
    end
```

---

## 4. Zero-Config System Workflows (MCP / OAuth Connect)

- **Package:** `backend/app/automations/services/system_workflows/` (`definitions.py`, `provisioner.py`, `__init__.py`, `README.md`).
- **Hooks:** called after `db.commit()` (fail-safe, non-blocking) in:
  - `backend/app/integrations/workers/tasks_mcp.py` (catalog sync → `status="connected"`)
  - `backend/app/integrations/services/mcp/mcp_oauth_service.py` (both OAuth completion flows)
- **Safety:** checks `Automation.metadata_json["system_workflow_key"]` across **all** statuses including `paused` and `deleted`, so reconnecting a tool **never** resurrects removed defaults.

| Template Key | Trigger | Local Schedule | Action |
| --- | --- | --- | --- |
| `inbox_triage_morning` | Mail MCP/OAuth | Daily `08:00` | Summarizes unread mail, suggests drafts (never sends/deletes). |
| `meeting_briefing_morning` | Calendar MCP/OAuth | Daily `08:30` | Briefs today's meetings, attendees, and prep items (read-only). |

---

## 5. Agent Skills (`SKILL.md`) — 3-Stage Hybrid + JIT + `pgvector` Ready

- **Migration:** `backend/alembic/versions/20261225_0002_agent_skills.py` (`agent_skills`).
- **Modules:** `backend/app/skills/` (`parser.py`, `builtin/`, `models/`, `schemas/`, `api/router.py`, `services/{github_installer,registry,retriever,semantic,tool,prompt_injection}.py`).
- **UI:** `/dashboard/skills` with Framer Motion spring-sliding toggles (`layoutId`), sidebar link beside **Personas**, and Mobile **Skills** tab.

```mermaid
flowchart TD
    Msg["User Message"] --> S1["Stage 1: retriever.py\nLexical + Intent Aliases (< 1 ms)"]
    S1 --> Emb{"Embeddings Provided?"}
    Emb -- "No (default)" --> Select["Top-K <= 3 · score >= 3.0\n<= 6,000 chars (~1,500 tokens)"]
    Emb -- "Yes (pgvector / ONNX)" --> S2["Stage 2: semantic.py\nCosine Similarity + RRF (k=60)"]
    S2 --> Select
    Select --> Inject["Inject full SKILL.md body\ninto DeepSpace & Query"]
    Inject --> S3["Stage 3: tool.py\nJIT load_skill(slug) (read-only)"]
    S3 --> Exec["DeepSpace / Aevora executes recipe\n(zero bloat on unrelated queries)"]
```

- **DeepSpace:** passes `user_query=prompt` in `stream_turn.py` (`workspace_enabled_skills`).
- **Query:** injects matching recipes into non-persisted `previous_messages` before `answer.synthesize(...)` in `execution.py` (citations untouched).
- **Aevora:** compact catalog injected at session bootstrap in `aevora_voice_routes.py`.
- **`load_skill` Policy:** registered as `read` in `runtime_policy.py` so `ToolLoopGuard` caches repeated reads.
- **Endpoints:** `GET /skills`, `GET /skills/search?q=...`, `GET /skills/{slug}`, `POST /skills`, `POST /skills/install-github`, `PATCH /skills/{slug}`, `DELETE /skills/{slug}`.

---

## 6. Tool-Loop Guardrail (`loop_guard.py`)

- **Location:** `backend/app/deepspace/services/runtime/loop_guard.py` + `DeepSpaceToolPolicy.is_read_only()`.
- **3-Point Wiring in `stream_turn.py`:**
  1. `check_before_call(...)` (line `3890`) — serves deep-copied cached read-only result or blocks stalled loops (`error_category: "loop_guard"`).
  2. `record_result(...)` (line `4439`) — records returned payloads and caches read-only outputs.
  3. `record_result(..., failed=True)` (line `4835`) — records exception-based `tool_error` failures.

```mermaid
stateDiagram-v2
    [*] --> Check
    Check --> CachedRead : read-only + cache hit
    Check --> Blocked : identical_failure >= 3 OR same_tool_failure >= 5 OR non_read_repeat >= 3
    Check --> Warn : identical_failure >= 2 OR same_tool_failure >= 3 OR non_read_repeat >= 2
    Check --> Allow : normal call
    Allow --> Execute
    Warn --> Execute
    Execute --> RecordSuccess : ok result (resets streak + caches reads)
    Execute --> RecordFailure : error dict OR exception (increments counters)
```

---

## 7. Local Desktop Bridge & Multi-Worker Design

- **Electron:** `applications/desktop/electron/bridge/` (all capabilities default **OFF**; `realpath` + symlink-escape containment; `shell: false` allowlist app launcher).
- **Backend:** `backend/app/desktop_bridge/` (`GET /status`, `POST /invoke`, `WS /ws` authenticating JWT `tenant_id` + `sub` claims).
- **Live Finding:** `averqel-api` runs `uvicorn app.main:app --host 0.0.0.0 --port 1000 --workers 2`. See [`capabilities/18-desktop-bridge.md`](../capabilities/18-desktop-bridge.md) for the Redis pub/sub cross-worker diagram and multi-worker failure modes.

---

## 8. Electron Desktop Polish (`electron/shell/`)

- **Auto-Updater (`auto-updater.cjs`):** `electron-updater 6.8.11`, GitHub Releases (`sainibhaowal/AverQel`), `autoDownload = false`, `autoInstallOnAppQuit = false`.
- **System Tray (`tray.cjs`):** Open AverQel, Quick Spotlight, dynamic update action, Launch at Login checkbox, Quit.
- **Launch at Login (`launch-at-login.cjs`):** native login items (Windows/macOS) + XDG `.desktop` autostart (Linux).
- **Dev Launcher (`scripts/electron.mjs`):** sets `npm_config_manage_package_manager_versions=false` and reuses an already-running frontend on `http://127.0.0.1:1030`.

```mermaid
flowchart LR
    Start["Packaged App Start\n(+4s delay)"] --> Check["Check GitHub Releases"]
    Check --> Found{"Newer Version?"}
    Found -- "No" --> Idle["Idle"]
    Found -- "Yes" --> P1["Dialog: Download Now / Later"]
    P1 -- "Download Now" --> DL["In-App Download\n(tray + taskbar progress)"]
    DL --> P2["Dialog: Install & Restart / Later"]
    P2 -- "Install & Restart" --> OS["OS Native PIN / Password / UAC\n(quitAndInstall false, true)"]
    OS --> Relaunch["Relaunch Updated AverQel"]
```

---

## 9. Native Android App (`applications/mobile/android/`)

- Real standalone Kotlin/Gradle project (`com.averqel.mobile`) generated via `expo prebuild --platform android` (zero Expo Go dependency).
- Screens: `login`, `Home` (Daily Briefing + Quiet Hours pill), `DeepSpace`, `Todos`, `Skills`, `Settings`.
- Manual GitHub Actions APK workflow: `.github/workflows/build-android.yml` (`debug` or `release`).

---

## 10. Self-Host CLI (`packages/cli/`)

Zero-dependency Node.js (`>=22`) CLI with `shell: false`, default API origin `http://127.0.0.1:1000`, and safe defaults (`init` never overwrites without `--force`, `stop` never passes `-v`, `restore` fails closed without `--yes` and previews in `--dry-run`).

| Command | Action |
| --- | --- |
| `init` | Copy `.env.localprod.example` / `.env.vps.example` |
| `up` / `stop` / `restart` | Manage Compose lifecycle safely |
| `status` / `logs` | Inspect containers, logs, and `/api/v1/health/live` |
| `doctor` | Verify Node, Docker, Compose v2, files, and API health |
| `backup` / `restore` | PostgreSQL `pg_dump` / `psql` with `--yes` guard |
| `update` | Pull latest images & recreate services |

---

## 11. MCP Tool Permissions Table UI Fix

- Fixed [MCPToolPermissionTable.tsx](../../../frontend/features/mcp/components/MCPToolPermissionTable.tsx): removed misaligned `pr-2`, added `rounded-xl border border-border`, `border-separate border-spacing-0`, rounded sticky header corners, and uniform `px-4 py-3` / `px-4 py-3.5` padding.

---

## 12. Completion & Follow-Up Status

| Item | Status |
| --- | --- |
| Redis pub/sub cross-worker routing in `DesktopBridgeHub` | **Done** (`services/pubsub.py`, wired in `main.py` lifespan) |
| Electron Desktop Bridge Settings UI card | **Done** (`frontend/components/settings/desktop-bridge/` + `/dashboard/settings/desktop-bridge`) |
| `agent_skills` embedding persistence (`pgvector`-ready) | **Done** (`20261225_0003` migration + `services/embeddings.py`) |
| First-steps / interactive onboarding checklist | **Done** (`backend/app/onboarding/` + `FirstStepsCard.tsx`) |
| Per-turn latency breakdown & LLM cost budget caps | **Done** (`turn_timings.py` + `cost_budget.py`) |
| Agent eval harness | **Done** (`backend/app/skills/evals/`, 9/9 deterministic evals) |
| Live manual smoke tests (real Gmail/Calendar MCP connect, real GitHub `SKILL.md` URL) | User-side |
| Local JDK 17 + Android SDK install for on-machine APK builds | Optional (GitHub Actions workflow builds APK without local SDK) |
| Git commit / push | Pending user instruction |

---

## Related Documentation

- [`backend/docs/README.md`](../README.md)
- [`backend/docs/capabilities/17-agent-skills.md`](../capabilities/17-agent-skills.md)
- [`backend/docs/capabilities/18-desktop-bridge.md`](../capabilities/18-desktop-bridge.md)
- [`backend/docs/capabilities/19-mobile-app.md`](../capabilities/19-mobile-app.md)
- [`backend/docs/capabilities/20-self-host-cli.md`](../capabilities/20-self-host-cli.md)
- [`backend/docs/platform/05-feedback-support-notifications.md`](../platform/05-feedback-support-notifications.md)
- [`backend/app/deepspace/services/runtime/README.md`](../../app/deepspace/services/runtime/README.md)
- [`backend/app/automations/services/system_workflows/README.md`](../../app/automations/services/system_workflows/README.md)
- [`applications/desktop/README.md`](../../../applications/desktop/README.md)
- [`applications/mobile/README.md`](../../../applications/mobile/README.md)
- [`packages/cli/README.md`](../../../packages/cli/README.md)
