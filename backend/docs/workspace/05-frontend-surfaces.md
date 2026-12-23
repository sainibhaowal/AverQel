# Workspace — Frontend Surfaces

## Dashboard pages

The workspace module has **9 workspace dashboard pages** under `frontend/app/dashboard/` (plus the Aevora shell that hosts workspace tools):

| Route | Page file | Feature | Backend API |
|---|---|---|---|
| `/dashboard/todos` | `todos/page.tsx` | Persistent todo list with CRUD, filters, subtasks | `/api/v1/workspace/todos` |
| `/dashboard/briefing` | `briefing/page.tsx` | Daily briefing dashboard rendered with real OpenUI Lang (`@openuidev/react-lang` + `@openuidev/react-ui` in `frontend/features/openui/`), plus schedule enable/pause/resume controls outside the renderer | `/api/v1/workspace/briefing/openui/latest`, `/api/v1/workspace/briefing/openui/stream`, `/api/v1/workspace/briefing/weather`, `/api/v1/workspace/briefing/schedule` |
| `/dashboard/automations` | `automations/page.tsx` | Global automations builder/manager (plain-English draft, time/event triggers, confirm/pause/run, run history) | `/api/v1/automations` (see `frontend/lib/automations-api.ts`; capability 14 §9) |
| `/dashboard/memory` | `memory/page.tsx` | Explicit memory manager (list, search, create, edit, delete, preferences) | `/api/v1/workspace/memory` |
| `/dashboard/inbox` | `inbox/page.tsx` | Unified mail & calendar (inbox list, draft composer, email-to-todo, calendar events) | `/api/v1/workspace/inbox`, `/calendar` |
| `/dashboard/personas` | `personas/page.tsx` | Persona/playbook manager (list, create, edit, activate, delete, builtin presets) | `/api/v1/workspace/personas` |
| `/dashboard/pins` | `pins/page.tsx` | Pinned messages & bookmarks (list, filter by surface, search, delete) | `/api/v1/workspace/pins` |
| `/dashboard/quick-ask` | `quick-ask/page.tsx` | Spotlight quick-ask (global hotkey, routes to DeepSpace/Query/Todos) | Client-side + DeepSpace API |
| `/dashboard/aevora` | `aevora/page.tsx` | Aevora voice assistant (wake word toggle, voice session, workspace tools) | Aevora WebSocket + workspace tools |

## API client (`frontend/lib/workspace-api.ts`)

TypeScript client that wraps all workspace REST endpoints using `fetchWithAuth` from `@/lib/api`.

### Exported types

```typescript
TodoStatus    = "pending" | "in_progress" | "completed" | "archived"
TodoPriority  = "low" | "medium" | "high" | "urgent"

interface WorkspaceSubtask { id: string; title: string; completed: boolean }
interface WorkspaceTodoItem { id, title, description?, status, priority, due_at?, project?, tags, subtasks, source, source_ref?, completed_at?, created_at?, updated_at? }
interface WorkspaceTodoListResponse { items: WorkspaceTodoItem[]; counts: { total, pending, in_progress, completed } }

interface WorkspaceMemoryItem { id, key, value, scope, tags, importance_score, confidence_score?, status?, source?, created_at?, updated_at? }
interface WorkspaceMemoryPreferences { automatic_capture_enabled, review_inferred_memories, memory_retrieval_enabled }

interface WorkspacePersonaItem { id, kind: "persona" | "playbook", name, description?, system_instructions, steps, default_mode: "deepspace" | "aevora" | "both", is_active?, is_builtin?, created_at? }

interface WorkspacePinItem { id, source_surface: "deepspace" | "query" | "aevora", conversation_id?, message_id?, title, excerpt, tags, metadata?, created_at? }

interface DailyBriefingResponse {
  generated_at, greeting, summary,
  stats: { open_todos, overdue_todos, due_today_todos, unread_notifications, active_schedules, pinned_items, recent_emails?, upcoming_events? },
  overdue_todos: WorkspaceTodoItem[],
  due_today_todos: WorkspaceTodoItem[],
  top_todos: WorkspaceTodoItem[],
  unread_notifications: Array<{ id, title, message, event_domain, count?, created_at? }>,
  active_schedules: Array<{ id, name, next_run_at? }>,
  recent_pins: WorkspacePinItem[],
  recent_emails?: Array<{ id, subject, from, snippet, date }>,
  upcoming_events?: Array<{ id, summary, start, end, location }>,
  connected_sources: string[],
  active_persona?: WorkspacePersonaItem | null
}
```

### `workspaceApi` object

All API calls are methods on a single exported `workspaceApi` object. Each method builds the URL, calls `fetchWithAuth`, and parses the JSON response via `parseJson<T>()`.

| Group | Methods |
|---|---|
| **Todos** | `listTodos(params?)`, `createTodo(payload)`, `updateTodo(todoId, payload)`, `deleteTodo(todoId)` |
| **Briefing** | `getBriefing()`, `getBriefingSummary()`, `getBriefingSchedule()`, `createBriefingSchedule(payload)`, `updateBriefingSchedule(payload)`, `deleteBriefingSchedule()` |
| **Memory** | `listMemories(params?)`, `createMemory(payload)`, `updateMemory(memoryId, payload)`, `deleteMemory(memoryId)`, `updateMemoryPreferences(payload)` |
| **Inbox/Calendar** | `getInbox(limit?)`, `createEmailDraft(payload)`, `emailToTodo(payload)`, `getCalendar(limit?)` |
| **Personas** | `listPersonas(kind?)`, `createPersona(payload)`, `activatePersona(personaId)`, `deletePersona(personaId)` |
| **Pins** | `listPins(params?)`, `createPin(payload)`, `deletePin(pinId)` |

**Note:** There is no `updatePersona()` or `updatePin()` method — personas and pins can only be created, activated (personas only), listed, and deleted. Todo and memory items support full CRUD including updates. Memory preferences can only be updated (no separate GET — preferences are included in the `listMemories` response).

`getBriefing()` continues to call `GET /api/v1/workspace/briefing`, which includes live mail and calendar highlights when an MCP source is connected. `getBriefingSummary()` calls the DB-only `GET /api/v1/workspace/briefing/summary`, which returns the same `DailyBriefingResponse` shape without `recent_emails` or `upcoming_events` and never invokes live MCP tools. The dashboard home uses only the summary endpoint.

**Known type lag:** the TypeScript `BriefingScheduleOut` and the create/update payload types in `workspace-api.ts` lack the backend's `timezone`/`run_time` fields, and there is no timezone/run_time/interval editing UI anywhere in the frontend (Enable sends only `{name, interval_minutes: 1440, enabled: true}`). Backend REST supports all three fields (capability 16 §7).

## Daily Briefing page behavior (`briefing/page.tsx` + `frontend/features/openui/`)

State lives in a module-singleton external store (`briefing-store.ts`, via `useSyncExternalStore`): `{code, generatedAt, streaming, loadingFromDb, lanes, meta, error, dbChecked}`. The store is outside React, so an in-flight stream survives in-app navigation; there is **no realtime subscription on this page** — a snapshot generated elsewhere (e.g. by the worker) is picked up only on the next full load or manual Refresh, and within a session `dbChecked` prevents DB re-reads after the first load. (The exported `BRIEFING_CACHE_KEY` is unused; there is no localStorage caching, and `hydrateBriefingStore` is a no-op compatibility shim.)

- **DB-first load:** on mount the page loads the schedule and `GET /briefing/openui/latest` once per session. Saved code renders without generating; a miss/empty/error-swallowed load auto-starts a streaming generation (`POST /briefing/openui/stream`, body `{library_prompt}` — sent but discarded server-side, capability 16 §4).
- **Refresh:** aborts any active stream, clears in-memory `code`/`lanes` immediately, reloads the schedule, and regenerates. The persisted snapshot remains in the database as the next-load fallback.
- **Streaming UI:** header chips show the model and run state ("Running parallel lanes…" / "Saved in DB · HH:MM"); lane chips show per-lane ready/error/running status while streaming; the renderer receives merged-so-far code per lane event (`isStreaming=true` until done/error). With no code, a skeleton shows while `loadingFromDb || streaming`, otherwise the body is empty behind the error banner — there is no deterministic fallback program in the live path.
- **Schedule bar (outside the renderer):** Active/Paused badge, next-run time, Enable/Pause/Resume/Remove. Errors surface via `scheduleError` merged into the alert banner.
- **Card interactions:** EmailList "+ Todo" → `POST /workspace/inbox/to-todo` (no catch in the page handler — rejections are unhandled); Discover "Ask DeepSpace" → `/dashboard/deepspace?prompt=…`, "Pin" → `createPin(...)` (no catch); WeatherWidget city switcher → `GET /workspace/briefing/weather?city=…` replacing **local widget state only** (not persisted, briefing not regenerated) plus a local °C/°F toggle; News cards are whole-card external links. Full contract: capability 16 §8.

## Dashboard integration (`/dashboard`)

The dashboard home (`frontend/app/dashboard/page.tsx`) composes focused widgets from `frontend/app/dashboard/_components/` and data helpers from `frontend/app/dashboard/_lib/`:

- **Today and notifications:** The Today panel reads the DB-only `/api/v1/workspace/briefing/summary` endpoint. The notifications panel merges `/api/v1/notifications` with `/api/v1/collections/notifications` and reports unread counts from both feeds.
- **Workspace destinations:** Cards link to Documents Hub, Document Organization (`/dashboard/documents/organization`, available to all roles), Qel Connect collections with a capped preview plus `collections_total`, Query, DeepSpace, and Notifications. Collection preview arrows are not admin-gated.
- **Workspace suite:** Eight cards expose Todos, Daily Briefing, Memory, Inbox & Calendar, Personas & Playbooks, Pins, Quick Spotlight, and Aevora with live per-resource counts. Inbox and Calendar show explicit not-connected or error states rather than implying live data.
- **System status and settings:** Document processing, DeepSpace operational summary, capability readiness, MCP saved-versus-connected counts, storage lifecycle, and plan usage render independently. Settings shortcuts cover Profile, Security, Sessions, Privacy, Notifications, Storage, Plan, Voice, and role-gated Providers. Quick actions include upload, Query, Todos, Daily Briefing, MCP Servers, Quick Spotlight, and the role-gated Providers shortcut.
- **Aevora status:** The dashboard reads native voice readiness from `/api/v1/capabilities` (`voice_enabled`, `voice_webrtc_available`, `voice_local_stt_available`, `voice_local_tts_available`, `voice_provider_configured`) and links to `/dashboard/aevora`. It never requests microphone access or starts a wake-word listener.
- **Resource lifecycle:** Each widget owns loading, error, empty, and retry state through `useDashboardResource`. Overview, capabilities, storage, MCP, plan, and operational summary refresh every 30 seconds while visible; inbox, calendar, briefing summary, and other workspace resources reload on explicit actions or realtime events instead of periodic polling. The dashboard never requests the live `/api/v1/workspace/briefing` endpoint.

## Spotlight Quick-Ask (`/dashboard/quick-ask`)

A global quick-ask overlay accessible via keyboard shortcut:

- **Web:** `Ctrl+Shift+Space` (or `Cmd+Shift+Space` on macOS)
- **Desktop (Electron):** Registered as a global shortcut in `applications/desktop/electron/main.cjs`

### Behavior

1. User presses the hotkey → Spotlight overlay opens with a text input.
2. User types a query and submits.
3. The query is routed to one of three backends based on content:
   - **DeepSpace** — general questions, research, analysis
   - **Grounded Query** — document search, knowledge base queries
   - **Todos** — task creation, listing, updates (detected by keywords like "todo", "task", "remind")
4. Results are displayed inline in the overlay.
5. User can pin results to the workspace pins collection.

### Implementation notes

- The page is a client component (`"use client"`) that manages its own state.
- Routing logic uses keyword matching to decide which backend to call.
- The overlay is rendered as a fixed-position modal that captures focus.
- In Electron, the global shortcut is registered via `globalShortcut.register()` in the main process and communicated to the renderer via IPC.

## Wake Word (`frontend/lib/wake-word.ts`)

On-device wake-word detection for Aevora using the Web Speech API. See [04-deepspace-and-aevora-integration.md](04-deepspace-and-aevora-integration.md#wake-word-gating) for the full technical details.

### Key exports

| Export | Type | Purpose |
|---|---|---|
| `WAKE_WORD_PHRASES` | `readonly string[]` | 24 default wake phrases with phonetic variants |
| `AEVORA_WAKE_WORD_STORAGE_KEY` | `string` | Legacy localStorage key removed on provider mount; wake word is not persisted |
| `matchesAevoraWakeWord(transcript, customNames?)` | `boolean` | Check if transcript contains a wake phrase |
| `extractCommandAfterWakeWord(transcript, customNames?)` | `string` | Strip wake phrase, return trailing command |
| `isWakeWordSupported()` | `boolean` | Check if SpeechRecognition API is available |
| `clearWakeWordEnabledPreference()` | `void` | Remove the legacy auto-start localStorage flag |
| `AevoraWakeWordListener` | `class` | SpeechRecognition wrapper with auto-restart and cooldown |

### Wake word UI (`/dashboard/aevora`)

The Aevora page includes:

- **Wake word toggle** — off by default; requesting enablement asks for browser microphone permission from that click, starts the listener only after approval, and keeps it off with an error message if denied. The enabled state is session-only and not restored after reload.
- **Voice session controls** — start/stop Aevora voice session
- **Workspace tool status** — shows which workspace tools are available
- **Transcript display** — shows recognized speech and Aevora responses
- **Custom wake names** — optional custom phrases (e.g., user's name) added to the detection list

### Browser compatibility

- **Chrome/Edge:** Full support via `SpeechRecognition` or `webkitSpeechRecognition`
- **Firefox:** No support (API not implemented) — `isWakeWordSupported()` returns `false`
- **Safari:** Partial support via `webkitSpeechRecognition` (macOS only)
- **Electron:** Full support (Chromium-based)

The wake word runs entirely in the renderer process. Audio is processed by the browser's speech recognition engine (which may send audio to the browser vendor's servers for recognition — this is a browser limitation, not an AverQel server call). The wake-word **detection** (phrase matching) is local; the **speech-to-text** is handled by the browser.

## Dashboard layout integration

The workspace pages are accessible from the main dashboard navigation. The layout (`frontend/app/dashboard/layout.tsx`) includes:

- Navigation links to all 8 workspace pages
- Spotlight quick-ask keyboard shortcut registration
- `VoiceAssistantProvider` mounting with legacy wake-word preference cleanup; no microphone or wake-word listener starts on mount

## Error handling

- **API errors:** The `workspace-api.ts` client uses `fetchWithAuth` which handles 401/403 redirects and surfaces error messages from the API's `ApiError` responses.
- **MCP disconnection:** Inbox/calendar pages show a "connect your mail server" state when `connected: false` is returned.
- **Wake word unsupported:** The Aevora page shows a notice when `isWakeWordSupported()` returns `false`.
- **Network failures:** All API calls have timeout handling; briefing and inbox endpoints return partial data on MCP failures rather than throwing. Dashboard widgets isolate failures per resource and provide inline retry actions.
