# Workspace Productivity, Proactive Briefing, and Desktop Controls

AverQel includes a unified suite of eight native workspace productivity, memory, persona, and desktop-launcher capabilities—accessible both through dedicated dashboard views and natively via **DeepSpace** chat tools and **Aevora** real-time voice commands.

## Capabilities Overview

| Capability | Dashboard Route | Backend API Prefix | DeepSpace & Aevora Tool |
| :--- | :--- | :--- | :--- |
| **Persistent Todo & Project Workspace** | `/dashboard/todos` | `/api/v1/workspace/todos` | `workspace_todos` |
| **Proactive Daily Briefing** | `/dashboard/briefing` | `/api/v1/workspace/briefing`, `/api/v1/workspace/briefing/schedule`, `/api/v1/workspace/briefing/openui/latest`, `/api/v1/workspace/briefing/openui/stream`, `/api/v1/workspace/briefing/weather` | `workspace_briefing` |
| **Proactive Automations** | `/dashboard/automations` | `/api/v1/automations` | `workspace_automations` |
| **Explicit User Memory Manager** | `/dashboard/memory` | `/api/v1/workspace/memory` | `workspace_memory` |
| **Unified Mail & Calendar Workspace** | `/dashboard/inbox` | `/api/v1/workspace/inbox`, `/calendar` | `workspace_inbox_calendar` |
| **Custom Personas & Playbooks** | `/dashboard/personas` | `/api/v1/workspace/personas` | `workspace_personas` |
| **Pinned Messages & Bookmarks** | `/dashboard/pins` | `/api/v1/workspace/pins` | `workspace_pins` |
| **Quick Spotlight Launcher** | `/dashboard/quick-ask` | *(Client & Electron IPC)* | Routes to DeepSpace / Query / Todos |
| **On-Device Wake Word** | `/dashboard/aevora` | *(On-device speech trigger)* | Activates Aevora (`"Hey Aevora"`, `"Hi Aevora"`, `"Aevora"`) |

## End-to-End Architecture

```mermaid
flowchart LR
    UI["Dashboard Views & Quick Spotlight"] --> API["/api/v1/workspace/* (FastAPI + AuthContext)"]
    DS["DeepSpace Native Tool Registry"] --> Broker["execute_workspace_tool()"]
    AE["Aevora Voice Tools"] --> Broker
    Broker --> Svc["WorkspaceService / MemoryService / InboxCalendarService"]
    API --> Svc
    Svc --> DB["PostgreSQL (workspace_todos, workspace_personas, workspace_pins, agent_memory, workspace_briefing_snapshots, deepspace_schedules, automations)"]
    Svc --> MCP["Connected MCP Servers (Gmail, Outlook, Calendar)"]
    Desktop["AverQel Desktop (Ctrl/Cmd+Shift+Space)"] --> UI
    Wake["On-Device Wake Word ('Hey Aevora')"] --> AE
```

## Key Details

- **Tenant & User Isolation:** All workspace endpoints and DeepSpace/Aevora tool calls enforce authenticated `tenant_id` and `user_id` scoping.
- **Active Persona Injection & Playbook Execution:** Activating a custom or built-in persona automatically injects its instructions into both DeepSpace and Aevora turns (`format_active_persona_instruction()`). Calling `workspace_personas(operation="run_playbook")` returns a structured `playbook_execution` payload (`status: "ready_to_execute"`, `steps`, `execution_directive`) for step-by-step execution.
- **Separation from Internal Agent Ledger:** Persistent user todos (`workspace_todos`) are stored separately from DeepSpace's internal multi-step execution ledger (`todo_write` / `agent_todos`), so user tasks and agentic plan steps never collide.
- **DeepSpace Scroll Tracker Collapse (`ScrollTracker.tsx`):** Tracks mounted `[data-message-id]` nodes via `MutationObserver` and collapses older unmounted messages (behind `"Show older messages"`) into a compact 3-micro-dot cluster with tooltip and scroll-to-top navigation.
- **Dashboard Workspace Home:** `/dashboard` exposes all eight workspace surfaces (Todos, Daily Briefing, Memory, Inbox & Calendar, Personas & Playbooks, Pins, Quick Spotlight, Aevora) plus Document Organization, Qel Connect previews, merged notifications, plan/storage usage, MCP saved-versus-connected status, and DeepSpace operational health. Its Today panel uses the DB-only `/api/v1/workspace/briefing/summary` endpoint rather than live MCP-backed briefing calls.
- **Proactive Daily Briefing Schedule:** When a mail or calendar MCP server is connected, `build_live_daily_briefing` auto-creates a pausable `daily_briefing` schedule (`DeepSpaceSchedule.kind="daily_briefing"`). The Celery beat task `deepspace.dispatch_briefing_schedules` (every minute) runs morning triage on each due schedule: builds the live briefing, **pre-generates and persists the OpenUI briefing page** (best-effort), prepares up to 5 email reply drafts (drafts only — never sends), posts a daily workspace notification, and publishes a `proactive_daily_briefing` realtime alert for Aevora announcement. Schedule timing supports `interval_minutes` (60–43200) or a daily `run_time` in an IANA `timezone` (when `run_time` is set, the interval is ignored); `timezone`/`run_time` are REST-only — the chat tool and the frontend expose interval/status controls only. Two code-observable behaviors operators must know: any live briefing build with a connected source re-activates a paused schedule and recomputes `next_run_at` (`ensure_briefing_schedule` side effect), and the persisted snapshot is a single row per user overwritten in place with no retention. Users can enable, pause, resume, or remove the schedule at `/dashboard/briefing` or via `POST`/`PATCH`/`DELETE /api/v1/workspace/briefing/schedule`. Full contract: [16-daily-briefing-openui.md](16-daily-briefing-openui.md).
- **Daily Briefing page rendering:** `/dashboard/briefing` renders an LLM-authored **OpenUI Lang** page (14 lanes: summary KPIs, inbox, tasks, calendar, analytics, alerts/schedules, pins, focus plan, automations, memory, drafts-ready, weather, news, discover), streamed lane-by-lane over SSE and persisted in `workspace_briefing_snapshots` across devices. Manual Refresh clears the in-memory page and regenerates; the previously saved snapshot remains the fallback on next load. This format is separate from chat rich-Markdown fences (capability 12); asking DeepSpace/Aevora for the briefing via `workspace_briefing(get_briefing)` returns live JSON to the model, not the OpenUI page.
- **Desktop Quick Spotlight:** In AverQel Desktop (`applications/desktop/`), pressing `Ctrl+Shift+Space` (Linux/Windows) or `Cmd+Shift+Space` (macOS) toggles a compact always-on-top spotlight window for instant DeepSpace prompts, Grounded Query searches, or quick todo capture.
- **Hands-Free Dual Aevora Wake Word Gating:** Wake Word is off by default and session-only; enabling it in Aevora requests browser microphone permission from that explicit click and denial leaves it off with an error. When enabled, the browser recognizer matches `"Hey Aevora"`, `"Hi Aevora"`, `"Aevora"`, phonetic variants, and custom assistant names, extracting trailing commands via `extractCommandAfterWakeWord()` and opening a 14-second command window. If browser speech recognition hits `network`/`audio-capture` errors, backend `matches_aevora_wake_word()` enforces wake-word gating and emits `wake_triggered` over the live socket.
