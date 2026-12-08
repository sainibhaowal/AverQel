# Workspace Productivity, Proactive Briefing, and Desktop Controls

AverQel includes a unified suite of eight native workspace productivity, memory, persona, and desktop-launcher capabilities—accessible both through dedicated dashboard views and natively via **DeepSpace** chat tools and **Aevora** real-time voice commands.

## Capabilities Overview

| Capability | Dashboard Route | Backend API Prefix | DeepSpace & Aevora Tool |
| :--- | :--- | :--- | :--- |
| **Persistent Todo & Project Workspace** | `/dashboard/todos` | `/api/v1/workspace/todos` | `workspace_todos` |
| **Proactive Daily Briefing** | `/dashboard/briefing` | `/api/v1/workspace/briefing` | `workspace_briefing` |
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
    Svc --> DB["PostgreSQL (workspace_todos, workspace_personas, workspace_pins, agent_memory)"]
    Svc --> MCP["Connected MCP Servers (Gmail, Outlook, Calendar)"]
    Desktop["AverQel Desktop (Ctrl/Cmd+Shift+Space)"] --> UI
    Wake["On-Device Wake Word ('Hey Aevora')"] --> AE
```

## Key Details

- **Tenant & User Isolation:** All workspace endpoints and DeepSpace/Aevora tool calls enforce authenticated `tenant_id` and `user_id` scoping.
- **Active Persona Injection:** Activating a custom or built-in persona automatically injects its instructions into both DeepSpace and Aevora turns (`format_active_persona_instruction()`).
- **Separation from Internal Agent Ledger:** Persistent user todos (`workspace_todos`) are stored separately from DeepSpace's internal multi-step execution ledger (`todo_write` / `agent_todos`), so user tasks and agentic plan steps never collide.
- **Desktop Quick Spotlight:** In AverQel Desktop (`applications/desktop/`), pressing `Ctrl+Shift+Space` (Linux/Windows) or `Cmd+Shift+Space` (macOS) toggles a compact always-on-top spotlight window for instant DeepSpace prompts, Grounded Query searches, or quick todo capture.
- **Hands-Free Aevora Wake Word:** When enabled in Aevora, the on-device wake-word listener recognizes `"Hey Aevora"`, `"Hi Aevora"`, and `"Aevora"` locally without streaming idle audio externally.
