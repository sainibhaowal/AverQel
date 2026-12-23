# Workspace — DeepSpace and Aevora Integration

The workspace module exposes **7 agent tools** that are shared by both DeepSpace (text chat) and Aevora (voice assistant). This document covers the tool definitions, the DeepSpace registry contracts, the Aevora tool spec integration, persona prompt injection, and wake-word gating. The interactive browser tool `browser_task` lives outside the workspace tool set (`agent_tools.py` contains no browser tool); see [`../capabilities/15-native-browser-use.md`](../capabilities/15-native-browser-use.md). All seven workspace tools are mode `write` in both DeepSpace registries (approval-gated; §Registry contract).

## Tool definitions (`agent_tools.py`)

`WORKSPACE_TOOL_DEFINITIONS` is a list of 7 OpenAI-compatible function-calling tool specs. Aevora phases are derived in `aevora_tools.py`: `workspace_briefing`, `workspace_memory`, and `workspace_personas` map to `thinking`; the rest map to `coding`:

| Tool name | Operations | Mode (DeepSpace) | Aevora phase |
|---|---|---|---|
| `workspace_todos` | `list`, `create`, `update`, `complete`, `delete` | `write` | `coding` |
| `workspace_briefing` | `get_briefing` (default), `get_schedule`, `create_schedule`, `pause_schedule`, `resume_schedule`, `delete_schedule`, `update_interval` | `write` | `thinking` |
| `workspace_automations` | `list`, `get`, `draft`, `create`, `confirm`, `pause`, `resume`, `delete`, `runs` | `write` | `coding` |
| `workspace_memory` | `list`, `search`, `remember`, `update`, `forget` | `write` | `thinking` |
| `workspace_inbox_calendar` | `list_emails`, `draft_email`, `list_events`, `email_to_todo` | `write` | `coding` |
| `workspace_personas` | `list`, `create`, `activate`, `run_playbook` | `write` | `thinking` |
| `workspace_pins` | `list`, `pin`, `unpin` | `write` | `coding` |

`WORKSPACE_TOOL_NAMES` is a `frozenset` of all 7 names, used for dispatch checks. Aevora delegates `name ∈ WORKSPACE_TOOL_NAMES` to `execute_workspace_tool` on a tenant+user-scoped session (`_scoped_session`, `source_surface="aevora"`).

### Tool parameter schemas

Each tool uses JSON Schema with `additionalProperties: false` and typed enums. Key constraints:

- **`workspace_todos`**: `operation` (required enum), `todo_id`, `title` (≤300), `description` (≤4000), `status` (enum + `"all"`), `priority` (enum + `"all"`), `due_at` (ISO string), `project` (≤120), `tags` (≤20), `search` (≤200)
- **`workspace_briefing`**: `operation` (enum above; default `get_briefing` when omitted), `name` (≤160), `interval_minutes` (60–43200). **No timezone/run_time fields** — those are REST-only (`POST/PATCH /workspace/briefing/schedule`). `get_briefing` returns live briefing JSON to the model; it does not generate or persist the OpenUI page (capability 16 §7).
- **`workspace_automations`**: `automation_id`, `natural_language`, `name`, `description`, `trigger_kind`, `cadence`, `interval_seconds`, `timezone`, `run_time`, `weekday`, `target_product`, `target_prompt`, `target_conversation_id`, `trigger_slug`, `connected_account_id`, `event_filter`, `trigger_config`, `user_confirmed`. `confirm` fails closed unless `user_confirmed is True`; `list` caps at 50, `runs` at 25; there is no run-now operation (capability 14 §6).
- **`workspace_memory`**: `operation` (required enum), `memory_id`, `key` (≤200), `value` (≤4000), `query` (≤500), `scope` (`user`|`session`), `tags` (≤20), `importance_score` (0.0–1.0)
- **`workspace_inbox_calendar`**: `operation` (required enum), `limit` (1–50), `to` (≤320), `subject` (≤300), `body` (≤15000), `sender` (≤320), `snippet` (≤4000), `message_id` (≤255), `priority` (enum)
- **`workspace_personas`**: `operation` (required enum), `persona_id`, `kind` (`persona`|`playbook`), `name` (≤120), `description` (≤500), `system_instructions` (≤8000), `steps` (≤25)
- **`workspace_pins`**: `operation` (required enum), `pin_id`, `title` (≤240), `excerpt` (≤12000), `surface` (`deepspace`|`query`|`aevora`|`all`), `tags` (≤20), `search` (≤200)

## DeepSpace integration (`deepspace/services/tool_registry.py`)

### Typed argument models

Each workspace tool has a corresponding Pydantic `ToolArguments` subclass:

```python
class WorkspaceTodosArguments(ToolArguments):
    operation: Literal["list", "create", "update", "complete", "delete"]
    todo_id: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=300)
    # ... (all parameters typed and bounded)

class WorkspaceBriefingArguments(ToolArguments):
    operation: Literal["get_briefing", "get_schedule", "create_schedule",
                       "pause_schedule", "resume_schedule",
                       "delete_schedule", "update_interval"] | None = None
    name: str | None = Field(default=None, max_length=160)
    interval_minutes: int | None = Field(default=None, ge=60, le=43200)

class WorkspaceMemoryArguments(ToolArguments):
    operation: Literal["list", "search", "remember", "update", "forget"]
    # ...

class WorkspaceInboxCalendarArguments(ToolArguments):
    operation: Literal["list_emails", "draft_email", "list_events", "email_to_todo"]
    # ...

class WorkspacePersonasArguments(ToolArguments):
    operation: Literal["list", "create", "activate", "run_playbook"]
    # ...

class WorkspacePinsArguments(ToolArguments):
    operation: Literal["list", "pin", "unpin"]
    # ...
```

These are registered in `_ARGUMENT_MODELS` (lines 385–390) and `_TOOL_MODES` (lines 409–414):

```python
_ARGUMENT_MODELS = {
    "workspace_todos": WorkspaceTodosArguments,
    "workspace_briefing": WorkspaceBriefingArguments,
    "workspace_memory": WorkspaceMemoryArguments,
    "workspace_inbox_calendar": WorkspaceInboxCalendarArguments,
    "workspace_personas": WorkspacePersonasArguments,
    "workspace_pins": WorkspacePinsArguments,
}

_TOOL_MODES = {
    "workspace_todos": "write",
    "workspace_briefing": "write",
    "workspace_automations": "write",
    "workspace_memory": "write",
    "workspace_inbox_calendar": "write",
    "workspace_personas": "write",
    "workspace_pins": "write",
}
```

### Registry contract

`build_native_tool_registry()` requires every tool to have both an argument model and a mode — a missing entry raises `ValueError` at startup. This ensures no tool is exposed without typed validation.

**Concurrency:** Write-mode tools get `concurrency="write_serial"` (executed one at a time); read-mode tools get `concurrency="read_parallel"` (can run concurrently).

**Idempotency:** All workspace tools get `idempotency="safe"` (only `delete`, `write`, `edit` get `"external"`).

### Execution path

When DeepSpace's agent loop calls a workspace tool:

1. The tool name and arguments are validated against the `ToolArguments` model via `ToolRegistry.validate()`.
2. `execute_workspace_tool()` in `agent_tools.py` dispatches to the appropriate `WorkspaceService` or `InboxCalendarService` method.
3. The result is returned as a JSON-serializable dict to the agent.

## Aevora integration (`voice/services/aevora_tools.py`)

### Tool spec inclusion

`WORKSPACE_TOOL_DEFINITIONS` is imported and flattened into `_TOOL_SPECS` (line 307):

```python
_TOOLSPECS.extend(
    [
        {
            "name": item["function"]["name"],
            "phase": "thinking" if name in {"workspace_briefing", "workspace_memory", "workspace_personas"} else "coding",
            "description": item["function"]["description"],
            "parameters": item["function"]["parameters"],
        }
        for item in WORKSPACE_TOOL_DEFINITIONS
    ]
)
```

This makes all 7 workspace tools available to:
- **Gemini Live** via `gemini_tool_declarations()` (line 319) — converts parameters to Gemini schema format
- **OpenAI Realtime** via `openai_tool_declarations()` — passes through directly
- **Chat completions** via the same `_TOOL_SPECS` list

### Execution path

When Aevora's voice pipeline calls a workspace tool:

```python
if name in WORKSPACE_TOOL_NAMES:
    with _scoped_session(auth) as workspace_db:
        return await execute_workspace_tool(
            db=workspace_db,
            auth=auth,
            tool_name=name,
            arguments=args,
            source_surface="aevora",
        )
```

A **fresh, tenant+user-scoped database session** (`_scoped_session(auth)` sets both RLS contexts; previously a bare `SessionLocal()` with tenant-only context) is created for each tool call (not shared with the voice session). The `source_surface="aevora"` parameter is passed so that `workspace_todos(create)` sets `source="aevora"` and `workspace_pins(pin)` sets `source_surface="aevora"`. The same `_scoped_session` scoping now applies to Aevora web/document/MCP/memory tools. The `browser_task` tool is separate: it executes through `BrowserAutomationService` and is hidden from declarations when the browser is unavailable (capability 15 §4.5); on a pending browser approval the turn stops immediately and the frontend resumes via `resume_prompt`.

### Aevora workspace file tools (separate)

Aevora also has its own file-management tools (`aevora_workspace` service) for reading/writing files in Aevora's sandboxed workspace directory. These are **separate** from the workspace productivity tools — they manage files, not todos/memories/personas. See `backend/app/voice/services/aevora_workspace.py`.

## Persona prompt injection

### `format_active_persona_instruction()`

Defined in `services/service.py` (line 605). Returns a formatted system-prompt fragment for the user's active persona.

### DeepSpace injection (`chat_service.py:6061–6071`)

```python
from app.workspace.services.service import format_active_persona_instruction

active_persona_prompt = format_active_persona_instruction(
    self.db, auth.tenant_id, auth.user_id, mode="deepspace"
)
if active_persona_prompt:
    self._set_dynamic_system_instruction(
        conversation_messages,
        key="workspace_active_persona",
        content=active_persona_prompt.strip(),
    )
```

The persona instructions are injected as a dynamic system message **after** the base policy but **before** attachment context. The `key="workspace_active_persona"` allows the message to be replaced on subsequent turns without accumulating duplicates.

### Aevora injection (`aevora_voice_routes.py:587–591`)

```python
from app.workspace.services.service import format_active_persona_instruction

active_persona_prompt = format_active_persona_instruction(
    db, auth.tenant_id, auth.user_id, mode="aevora"
)
```

The result is passed into the voice session context prompt builder. The `mode="aevora"` filter means a persona with `default_mode="deepspace"` will NOT be injected into Aevora sessions (and vice versa).

### Mode matching rules

| Persona `default_mode` | DeepSpace (`mode="deepspace"`) | Aevora (`mode="aevora"`) |
|---|---|---|
| `"both"` | ✅ Injected | ✅ Injected |
| `"deepspace"` | ✅ Injected | ❌ Skipped |
| `"aevora"` | ❌ Skipped | ✅ Injected |

## Wake word gating

The Aevora wake word ("Hey Aevora", "Hi Aevora", etc.) is detected **on-device** in the browser/Electron renderer using the Web Speech API — no audio is sent to a server for wake-word detection.

### Frontend implementation (`frontend/lib/wake-word.ts`)

- `WAKE_WORD_PHRASES` — 24 default phrases including phonetic variants ("hey aevora", "hi avora", "ok evora", "ayvora", "aivora", "ai vora", etc.)
- `matchesAevoraWakeWord(transcript, customNames)` — normalizes text (lowercase, strip punctuation, collapse whitespace) and checks if any phrase matches as a prefix, suffix, or substring
- `extractCommandAfterWakeWord(transcript, customNames)` — strips the wake phrase and returns the trailing command text
- `AevoraWakeWordListener` — wraps `SpeechRecognition`/`webkitSpeechRecognition` with:
  - `continuous = true`, `interimResults = true`
  - 1500ms cooldown between triggers (`cooldownMs`)
  - Auto-restart on `onend` with 800ms delay (max 5 consecutive empty restarts before stopping)
  - Fatal error handling: stops immediately on `not-allowed`, `service-not-allowed`, `audio-capture`, `network`
  - Custom wake names supported via `customNames` parameter

### Wake word → Aevora activation

When the wake word is detected:

1. `onWake(phrase, trailingCommand)` fires with the full transcript and the extracted command.
2. The Aevora page (`frontend/app/dashboard/aevora/page.tsx`) or VoiceAssistantContext handles the event.
3. If a trailing command exists, it is sent as the first user message to Aevora.
4. If no trailing command, Aevora enters listening mode awaiting the user's request.

### Wake word activation and microphone permission

- Wake word is **off by default and session-only**; it is never restored from storage on dashboard mount. `AEVORA_WAKE_WORD_STORAGE_KEY = "averqel.aevora.wakeWordEnabled"` is a legacy key that `clearWakeWordEnabledPreference()` removes on provider mount.
- `isWakeWordSupported()` — checks for `SpeechRecognition` or `webkitSpeechRecognition` in `window`.
- Enabling Wake Word from the explicit toggle in Aevora calls `navigator.mediaDevices.getUserMedia({ audio: true })` from that user action, stops the permission probe track, and only then starts `SpeechRecognition`. Denial keeps Wake Word off and shows a microphone-permission error.
- Starting Aevora live voice also requests microphone access first from the explicit mic/orb/composer action, before requesting a voice ticket or opening the WebSocket. Denial stops the attempt and restores the disconnected state.
- The listener lifecycle depends only on explicit enabled state and custom wake names—not on mic state, mute state, or provider/model refreshes—so loading providers does not stop and restart the recognizer.

### Desktop (Electron) integration

The Electron main process (`applications/desktop/electron/main.cjs`) registers a global shortcut for Spotlight quick-ask (Ctrl+Shift+Space / Cmd+Shift+Space) and handles wake-word-related IPC. The wake word itself runs in the renderer process (Chromium), not the main process.

## Data flow summary

```
User speaks "Hey Aevora, add a todo for the report"
  │
  ├─ [Renderer] SpeechRecognition captures audio → transcript
  ├─ [Renderer] matchesAevoraWakeWord("hey aevora add a todo for the report") → true
  ├─ [Renderer] extractCommandAfterWakeWord(...) → "add a todo for the report"
  ├─ [Renderer] onWake fires → Aevora session starts with command
  │
  ├─ [Backend] Aevora voice session created (aevora_voice_routes.py)
  │   ├─ format_active_persona_instruction(db, tenant, user, mode="aevora")
  │   │   └─ Returns persona instructions if active persona has default_mode "both" or "aevora"
  │   ├─ gemini_tool_declarations() / openai_tool_declarations()
  │   │   └─ Includes all 7 workspace tools in _TOOL_SPECS
  │   │
  │   ├─ [Agent] LLM decides to call workspace_todos(operation="create", title="Report", ...)
  │   ├─ [Backend] execute_workspace_tool(db, auth, "workspace_todos", args, source_surface="aevora")
  │   │   └─ WorkspaceService.create_todo() → INSERT INTO workspace_todos (source="aevora")
  │   └─ [Agent] Returns confirmation to user
  │
  └─ [DeepSpace equivalent] chat_service.py does the same with mode="deepspace"
```
