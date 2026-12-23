# 04 · Frontend UI, WebGL2 Orb Animations & PostgreSQL Sessions

This document covers the frontend architecture of `/dashboard/aevora`, `VoiceAssistantContext.tsx`, `PipelinePicker.tsx`, the WebGL2 `VoiceOrb` shader, and persistent session storage.

---

## 1. Separated `Native Live` vs. `Pipeline` Architecture

```mermaid
flowchart LR
    Toggle["Mode Toggle<br/>(Native Live | Pipeline)"] -->|Native| NUI["Single Voice Picker<br/>Gemini Live · OpenAI Live · Groq"]
    Toggle -->|Pipeline| PUI["3-Tile Cross-Platform Picker<br/>1. Ears (STT) -> 2. Brain (LLM) -> 3. Voice (TTS)"]
    NUI --> Global["Unified Global Settings<br/>Voice Persona · Interrupt on voice<br/>+ States Tab Orb Appearance"]
    PUI --> Global
```

### Key UI Separation Rules
- **Minimal Single-Row Composer (`page.tsx`):**
  - Left group (`min-w-0 flex-1`): `[Native | Pipeline]` segmented toggle + compact model/pipeline pill (`Configure pipeline` or `STT → LLM → TTS`, truncated cleanly with zero button overlap).
  - Right group (`shrink-0`): **One** `Start Live` / `Live` toggle button (`h-8 rounded-full`, no redundant Square stop button) + `Send` button.
- **Strict Per-Tile Filtering (`PipelinePicker.tsx`):**
  - **1. Ears (STT):** Only STT-capable providers (`local_stt`, `cartesia`, `deepgram`, `groq`, `openai`, `elevenlabs`, `lmstudio`, `ollama`) and STT models (`zipformer`, `fast-conformer`, `nemo`, `ink-whisper`, `nova-3`, `whisper-*`, `scribe*`).
  - **2. Brain (LLM):** All `supports_chat` providers (including connected/loaded `lmstudio`, `ollama`, `anthropic`, `openai`, `google`, `groq`, `deepseek`) excluding STT/TTS/embedding models.
  - **3. Voice (TTS):** Only TTS-capable providers (`local_tts`, `cartesia`, `elevenlabs`, `deepgram`, `groq`, `openai*`, `gemini_live`, `lmstudio`, `ollama`) and TTS models (`kokoro`, `piper`, `supertonic`, `sonic-*`, `tts-*`, `orpheus`, `aura-*`).
- **Right Workspace Tabs (`Workspace.tsx`):**
  - **`Settings` Tab:** `Voice Mode` toggle + active mode config (Native summary card *or* 3 Pipeline tiles + optional **Backup Failover Providers**) + unified `Voice Persona` + **Assistant Identity** (defaults to selected Voice Persona name or `Aevora`, or tick **Use custom assistant name** + `Apply`) + opt-in `Interrupt playback on voice` (Pipeline only streams mic during playback when browser echo cancellation is active), `Turn pause tolerance` (`250ms`–`1800ms`), and `Interruption sensitivity` (`Low` / `Balanced` / `High`).
  - **`Logs` (`Diagnostics & Logs`) Tab:** End-to-end turn telemetry (`STT`, `LLM 1st`, `TTS 1st`, `Total`, `Retries`, `Failovers`, `Providers Used`) and live **Turn Trajectory & Logs** stream.
  - **`States` Tab:** Detached **Orb Preview** box + Supported Orb States + Live Audio Frequency Bands + **Orb Appearance** (`Orb Theme`, `Intensity`, `Particles`, `Adaptive quality`, `Reduced motion`).
- **Framer Motion (`AnimatePresence`):** Popover (`bottom left`, `0.18s`), tile menus (`top center`, `0.16s`), and provider groups (`height: 0 ↔ auto`, `0.16s`) respect `prefers-reduced-motion`.

---

## 2. WebGL2 `VoiceOrb` Real-Time Audio & State Engine (`engine.ts`, `OrbView.tsx`)

### 2.1 Real-Time Signal-to-Shader Dataflow

```mermaid
flowchart LR
    subgraph InputAudio["Live Mic & Playback Audio (60fps rAF)"]
        MicNode["MediaStream -> AnalyserNode (fft=256)"] -->|"[bass, mid, treble]"| InBands["inputBands (0..1)"]
        OutNode["Web Audio Buffer -> OutAnalyser (fft=256)"] -->|"[bass, mid, treble]"| OutBands["outputBands (0..1)"]
    end

    subgraph StateEvents["WebSocket & UI State Events"]
        WS["WS Events<br/>ready · interaction_status · audio · interrupted · turn_complete"] --> OrbState["orbState<br/>(connecting -> duplex -> thinking -> speaking -> interrupting)"]
        Click["Orb / Live Button Click"] --> Wave["waveTrigger<br/>(dir: +1 outward / -1 back-wave)"]
    end

    subgraph GLSL["WebGL2 Vertex Shader (engine.ts)"]
        Smooth["Exponential Smoothing<br/>weights[11] spring + inputLevel / outputLevel EMA"]
        Shader["Particle Geometry + Color<br/>scale · radial wave · counter-rotating shells · shockBand"]
    end

    InBands --> Smooth
    OutBands --> Smooth
    OrbState --> Smooth
    Wave --> Shader
    Smooth --> Shader
```

### 2.2 End-to-End Real-Time State Synchronization

| Lifecycle Step | Trigger Event | Orb State & Visual Response |
| :--- | :--- | :--- |
| **1. Start Live** | User clicks **Orb** or **Start Live** | Fires **outward shockwave (`shockDir = +1`)** while `orbState` enters **`connecting`** (particles spiral inward) |
| **2. Ready** | Server emits `{"type": "ready"}` | Enters **`duplex`** (dual counter-rotating inner mic shell + outer speaker shell) |
| **3. Thinking / STT→LLM** | `live_interim` / `interaction_status: IN_PROGRESS` | Morphs into **`thinking`** (orbital 3D torus with `trails` ghost frames `k = 3..1`) |
| **4. Speaking** | `audio` PCM16 chunks scheduled on `AudioContext` | Enters **`speaking`** (`outputBands` drive radial surface harmonics & glow) |
| **5. Turn Complete** | `AudioBufferSourceNode.onended` drains (`size === 0`) | Smoothly springs back to **`duplex`** (listening for next utterance) |
| **6. Interrupted** | `{"type": "interrupted"}` | Fires **`interrupting`** (`age < 0.45s` core contraction), then returns to **`duplex`** after `350ms` |
| **7. Stop Live** | User clicks **Orb** or **Live** | Fires **inward back-wave (`shockDir = -1`)** and settles cleanly to **`idle` / `disconnected`** |

```
                       Click Orb (Start Live)
  ┌──────────┐    ─────────────────────────────────▶   ┌──────────┐
  │   idle   │         shockDir = +1 (Outward)         │  duplex  │
  │(j == 0)  │    ◀─────────────────────────────────   │ (j == 8) │
  └──────────┘         shockDir = -1 (Back-Wave)       └──────────┘
                       Click Orb / Stop Live
```

| State Index | Name | Visual Geometry & Motion (`engine.ts`) |
| :---: | :--- | :--- |
| `0` | `idle` | Gentle breathing sphere (`s = 1 + 0.025*sin(t*1.5)`), slow drift |
| `1` | `listening` | Compact slow sphere (`s ≈ 0.94`) with concentric ripples driven by `inputLevel` |
| `2` | `thinking` | Orbital 3D torus trails (`alpha` ghost frames `k = 3..1`) while reasoning |
| `3` | `speaking` | Expanded faster sphere (`s ≈ 1.04`) with harmonic waves driven by `outputLevel` |
| `5` | `interrupting` | Fast inward contraction spike (`age < 0.45s`) |
| `6` | `connecting` | Scattered particles coalescing along spiral trajectories into the core |
| `8` | **`duplex`** | **Dual counter-rotating shells:** inner shell (`r = 0.84`, `dir = +1`) reacts to user mic (`inputLevel`), outer shell (`r = 1.12`, `dir = -1`) reacts to Aevora output (`outputLevel`) |
| Additive | **Shockwave / Back-Wave** | `shockDir = +1`: expanding wavefront (`r + |y|*0.35` outward) on start; `shockDir = -1`: contracting inward wave rushing to core on stop |

---

## 3. PostgreSQL Session Persistence (`AevoraSessionStore`)

- Sessions are persisted in PostgreSQL (`aevora_sessions` table via `/api/v1/voice/aevora/sessions`).
- Reloading `/dashboard/aevora` preserves active `session_id` (URL `?session=...` + `localStorage`) and restores transcript history, tool timelines, sources, and per-message latency metrics.
- **Background Session Auto-Save & Cross-Route Continuity (`VoiceAssistantContext.tsx`, `AevoraGlobalFloatingPill`):** Voice sessions stay connected in the background across workspace routes, auto-saving turns cleanly with isolated per-turn IDs (`currentAssistantEntryIdRef`, `currentUserEntryIdRef`) and exposing live transcript + input-only `Mute` controls inside `AevoraGlobalFloatingPill`. The pill (`AevoraGlobalFloatingPill.tsx`, extracted from `Overlay.tsx`; renders only when voice mode is active and the route is not `/dashboard/aevora`) is minimized-voice chrome only — it does **not** consume automation/browser events. Proactive announcements are spoken by `AutomationAnnouncer` (mounted inside `VoiceAssistantProvider` in `dashboard/layout.tsx`) through `speakText`, with a 120 s queue expiry (capability 14 §5).
- **Sanitized tool-event persistence (`aevora_sessions.py`):** persisted `toolEvents`/`toolTimeline` are rebuilt sanitized on **both** save and load — browser display results re-run through the display sanitizer, fill `"value"` redacted to `[redacted]`, URL query/fragment stripped, 50-event cap. Serialized messages emit **both** `toolEvents` and `toolTimeline`. The session store binds tenant **and** user context; the voice-context prompt window is the last **8** messages × **200** chars ("past turns for background only").
- **Browser surfaces:** the Aevora right pane (`Workspace.tsx`) hosts `browser`/`browser-sites` tabs over the shared `SandboxBrowserPanel` (capability 15 §5.1); closing the Browser tab or the pane closes the server session (unlike DeepSpace). Browser approval/handoff cards render in the run-activity timeline (`RunActivity.tsx`) and resume via `voice.sendLiveText(resume_prompt)`. Note the Aevora panel and cards call the **shared** `/browser/*` routes with `?product=aevora`; the `/voice/aevora/browser/*` routes exist but no frontend code calls them (capability 15 §4.2).

---

## 4. Composer Dock, Mode Hot-Switching, Windowing, & Rich Rendering

- **Sliding Mode Pill & Real-Time Hot-Switch (`AevoraModeToggle`, `VoiceAssistantContext.tsx`):** Animated spring `layoutId` pill switches between `Native Live` and `Pipeline`; toggling while connected triggers `pendingHotReconnectRef` to reconnect cleanly while preserving `micMuted`.
- **Collapsible Composer Dock & Input-Only Mute (`aevora/page.tsx`, `PipelinePicker.tsx`):** Smooth `height: 0 ↔ auto` slide-up/down composer (`^ Show composer` / `ArrowUp` to open, `Hide composer` `ChevronDown` / `Esc` to close), right-aligned model picker (`z-30`), and an input-only **Mute (`micMuted`)** toggle that drops outgoing PCM frames without interrupting Aevora's spoken output.
- **Recent-14 Windowing & Instant Scroll (`aevora/page.tsx`):** Renders the latest `AEVORA_RECENT_WINDOW = 14` messages by default with a `"Show older messages"` toggle and instant initial scroll-to-bottom on page visit. Selecting a tracker dot for an older message expands the window through that message before scrolling to it.
- **Shared Markdown & Card Alignment (`markdown.ts`, `infographic.ts`, `CardBlock.tsx`):** `normalizeMarkdown()` splits single-line pipe tables and aligns separator column counts; `isInfographicJsonPayload()` supports `layout` + `items` payloads; card headers use `!m-0` on `<h3>` with `items-center` alignment when no subtitle is present.
