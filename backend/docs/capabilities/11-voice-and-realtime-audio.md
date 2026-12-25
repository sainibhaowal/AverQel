# Voice and Realtime Audio Architecture Blueprint

**Status:** Implemented end-to-end (offline `sherpa-onnx` streaming STT + Aevora Native Voice Assistant + Cross-Platform `STT → LLM → TTS` Pipeline + Voice API Providers).

> **Aevora Engineering Docs:** For the complete deep-dive Aevora architecture (Cross-Platform Pipeline, Neural Silero VAD & Utterance Coalescing, Interruption & False-Interruption Auto-Resume, Built-in CPU ONNX TTS/STT models, and WebGL2 Orb), see **[`backend/docs/aevora/README.md`](../aevora/README.md)**.

This document is the technical blueprint for AverQel's voice subsystem, replacing the legacy LiveKit / Faster-Whisper / Pocket-TTS stack.

---

## 1. High-Level Architecture

AverQel separates voice into two clean, non-conflicting systems:

1. **Offline Real-Time Composer Dictation (STT):**
   - Browser `AudioWorklet` (`16 kHz` mono Int16 PCM) → FastAPI WebSocket (`/api/v1/deepspace/stt/stream`) → local `sherpa-onnx` streaming Zipformer transducer (`backend/models/stt/`) → live `interim` and `final` words streamed into `Message DeepSpace...`.
   - Runs 100% locally on CPU with zero external cloud calls.
2. **Aevora Voice Assistant & Voice API Providers:**
   - Dashboard-scoped React Context (`VoiceAssistantContext`) + WebGL2 `VoiceOrb` V3.2 (`engine.ts`) + `Settings → Providers → Voice` (`gemini_live`, `openai_live`, `cartesia`) + `Settings → Voice Assistant` (`/dashboard/settings/voice`).
   - Persists across all dashboard routes (`DeepSpace`, `MCP`, `Query`, `Documents`, `Settings`) and syncs with DeepSpace chat streaming while automatically disabling composer STT when active.

---

## 2. Offline Streaming STT Pipeline

### 2.1 Audio Capture & Resampling (`frontend/public/worklets/stt-pcm-processor.js`)
- `useStreamingStt.ts` requests `navigator.mediaDevices.getUserMedia` with:
  - `channelCount: 1`
  - `echoCancellation: false`
  - `noiseSuppression: false`
  - `autoGainControl: true`
- Creates `new AudioContext({ sampleRate: 16000 })` (native Chromium anti-aliased sinc resampler) and connects `source -> AudioWorkletNode("stt-pcm-processor") -> GainNode(0) -> destination`.
- If the browser ignores `sampleRate: 16000`, `SttPcmProcessor` applies a boxcar anti-aliasing averaging downsampler and emits `1024`-sample (`64 ms`) transferable `Int16Array` buffers plus normalized RMS level (`min(1, rms * 4.5)`).

### 2.2 WebSocket Auth & Streaming Contract (`backend/app/deepspace/api/stt.py`)
- `POST /api/v1/deepspace/stt/ticket`:
  - Requires `AuthContext` + `_require_websocket_permissions`.
  - Stores a 60-second single-use ticket in Redis (`averqel:deepspace:stt:ticket:{ticket}`).
- `WS /api/v1/deepspace/stt/stream?ticket=...`:
  - Consumes the ticket atomically via Lua `GET + DEL` (or falls back to `_authenticate_websocket_auth_context`).
  - Emits `{"type": "ready", "sample_rate": 16000}`.
  - Accepts binary PCM16 frames (`<= 65,536` bytes) and JSON controls (`{"type": "flush"}`, `{"type": "stop"}`).
  - Runs `StreamingSttSession.feed_pcm16()` in `asyncio.to_thread(...)` and emits `{"type": "interim" | "final", "text": "..."}`.
  - Frontend enforces a `600`-second (`10:00`) session limit; backend uses a `120`-second per-frame receive timeout.

### 2.3 Recognizer Configuration (`backend/app/deepspace/services/voice/stt_service.py`)
- Auto-discovers `encoder*.onnx`, `decoder*.onnx`, `joiner*.onnx`, and `tokens.txt` under `<AKS_LOCAL_MODELS_ROOT>/stt/` (default `/app/models/stt/sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06`).
- Uses `sherpa_onnx.OnlineRecognizer.from_transducer(...)` with:
  - `decoding_method="modified_beam_search"`, `max_active_paths=4`
  - `enable_endpoint_detection=True`, `rule1_min_trailing_silence=2.2`, `rule2_min_trailing_silence=1.1`, `rule3_min_utterance_length=25.0`

---

## 3. Voice API Providers (`Settings → Providers → Voice`)

| `provider_type` | Display Name | Default Base URL | Health Check Endpoint |
| --- | --- | --- | --- |
| `gemini_live` | Google Gemini Live | `https://generativelanguage.googleapis.com/v1beta` | `GET /models?key=...` |
| `openai_live` | OpenAI Live | `https://api.openai.com/v1` | `GET /models` (`Bearer`) |
| `cartesia` | Cartesia Voice | `https://api.cartesia.ai` | `GET /models?capability=tts` (`Authorization: Bearer`, `Cartesia-Version: 2026-08-14`) |

- `supports_voice` is derived in `backend/app/providers/api/router.py` and stored in `metadata_json` alongside `default_voice_model` (requiring zero database migrations).
- `VoiceApiProvider` (`backend/app/providers/services/adapters/voice_api_provider.py`) validates credentials during `POST /api/v1/providers/{id}/test`.
- `GET /api/v1/providers/{id}/voice-options?model_name=...` returns provider/model-specific persona IDs and labels without returning credentials. Gemini and OpenAI use their built-in voice catalogs; Cartesia voices are loaded from `GET /voices` with pagination and the configured API key. Persona selection is saved in browser settings by provider ID and model name.
- `GET /api/v1/capabilities` reports native voice readiness as `voice_enabled` plus `voice_webrtc_available`, `voice_local_stt_available`, `voice_local_tts_available`, and `voice_provider_configured`. `voice_provider_configured` is true when the tenant/user has an enabled accessible voice-capable provider; `voice_enabled` is true when any of the four signals is available. The dashboard home consumes these fields for Aevora status and link-only entry, without calling `getUserMedia` or starting wake-word detection.

---

## 4. Aevora Voice Assistant & App-Wide Wiring

### 4.1 Backend Endpoints (`backend/app/voice/api/aevora.py`)
- `GET /api/v1/voice/aevora/identity`: returns `{"name": "Aevora", "system_instruction": ...}`.
- `POST /api/v1/voice/aevora/ticket`: issues a short-lived single-use Redis ticket for the live WebSocket.
- `WS /api/v1/voice/aevora/live`: real-time full-duplex bidirectional WebSocket relay to Gemini Live (`BidiGenerateContent`) or OpenAI Realtime GA (`v1/realtime`, without the retired `OpenAI-Beta` header). Pipeline mode uses the same authenticated WebSocket (with optional unordered WebRTC `RTCDataChannel("aevora-pcm")` via `POST /api/v1/voice/aevora/webrtc/offer` and `DELETE /api/v1/voice/aevora/webrtc/{peer_id}` when `webrtcAvailable: true`) and processes each utterance through `PcmNoiseSuppressor` (85 Hz HPF + adaptive noise-floor soft-gate), Silero/RMS VAD, `TurnCompletionClassifier` (acoustic pause rhythm + semantic completeness), STT, chat LLM, and TTS providers. During generated speech, the browser can pause mic upload or use opt-in AEC-gated talk-over interruption (`localBargeInStreakRef >= 6` frames), while outgoing `audio` chunks carry `durationMs` + `spokenText` for word-level heard-offset truncation on `interrupted` (`/barge-in`). When a tool call takes longer than `2.0s`, the pipeline emits a natural spoken filler cue.
- `POST /api/v1/voice/aevora/synthesize`:
  - Resolves the user's selected enabled `supports_voice` provider and decrypts `api_key` via `ProviderSecretService.get_secret_value`.
  - Calls Cartesia `/tts/bytes` (`audio/wav`), OpenAI `/audio/speech` (`audio/mpeg`), or Gemini `generateContent` (`responseModalities: ["AUDIO"]`, wrapped to `audio/wav`). The selected provider model is included in synthesis requests. Cartesia Sonic is a speech-synthesis provider, not a conversational model; live listening and tool use require Gemini Live or OpenAI Realtime.
- The Aevora system instruction defines the assistant identity and behavior for both Gemini Live and OpenAI Realtime. A voice persona only selects the audio speaker. If a saved session has been removed, `PATCH /sessions/{session_id}` returns the registered `AEVORA_SESSION_NOT_FOUND` 404; the frontend creates a replacement session and saves the current transcript.
- Aevora tool calls include `web_search`, `read_url`, and `web_fetch`:
  - `web_search` uses the shared tenant-scoped web-search provider resolver, honoring configured provider assignments and the deployment's built-in SearXNG endpoint (`searxng_base_url`).
  - `read_url` remains available for compatibility; `web_fetch` is its explicit page-fetch tool name. Both use the public HTTPS URL reader, enforce the configured URL allowlist and private-network protections, and use the isolated browser renderer for JavaScript pages only when that feature is enabled.
  - SearXNG supplies search results; page content is fetched separately by the URL reader.
- Tool execution emits a stable call ID and bounded Aevora-only display summaries over the live WebSocket. The transcript updates while calls run and preserves completed or failed activity in session history. Independent batches of read-only web and workspace tools can run concurrently, with up to four calls executing at once and no cap on the number of calls in a batch; batches containing a write or connected-app call remain sequential. Web search returns up to eight results per query. Search results and fetched pages are deduplicated into one numbered source list at the end of the assistant's response for that user turn. The source count follows the actual unique URLs and has no overall five-source cap; selecting a number opens the Sources tab in Aevora's right workspace. MCP arguments and results are deliberately excluded from activity payloads. MCP results reach the model in one canonical representation. For email lists, Aevora follows the requested count when the connected tool supports it, reports provider or context-budget truncation, and never repeats rows to fill a count.
- Gemini Live only receives `thinkingConfig.thinkingLevel` for a model explicitly named `extended-thinking`; standard Gemini 3.x Live models omit that unsupported field. If an Extended Thinking model rejects the setting during setup, Aevora retries once without it. Extended Thinking keeps its non-blocking tool declarations, interrupt scheduling hint, and `interactionStatus: IDLE` turn completion behavior. Spoken filler turns marked `IN_PROGRESS` no longer clear pending tool activity.
- Aevora exposes workspace and memory tools (`aevora_remember`, `WORKSPACE_TOOL_NAMES`, `workspace_personas(operation="run_playbook")`) backed by dedicated `SessionLocal()` DB sessions, and Gemini Live tool declarations are sanitized through `GoogleProvider._gemini_schema()`.

### 4.2 Frontend State & Separation (`frontend/app/dashboard/aevora/page.tsx`)
- `VoiceAssistantProvider` (`frontend/app/context/VoiceAssistantContext.tsx`) wraps `DashboardLayout` (`frontend/app/dashboard/layout.tsx`) so Aevora remains mounted, active, and auto-saving cleanly in the background across all dashboard routes (`/dashboard/aevora`, `/dashboard/mcp`, `/dashboard/settings`, `/dashboard/query`, etc.) with isolated per-turn IDs (`currentAssistantEntryIdRef`, `currentUserEntryIdRef`).
- **Dedicated Page, Composer Controls & Floating Pill:**
  - `/dashboard/aevora` hosts Aevora's standalone full-duplex voice workspace, with sliding `AevoraModeToggle` real-time `Native Live ↔ Pipeline` hot-switching (`pendingHotReconnectRef`), input-only **Mute (`micMuted`)**, collapsible composer (`^ Show composer` / `ArrowUp` / `Esc`), recent-14 message windowing (`AEVORA_RECENT_WINDOW = 14`), and dual browser + server Wake Word gating (`wake_word_config`, `matches_aevora_wake_word()`, `wake_triggered`). Wake Word is off by default and session-only; microphone permission is requested only from an explicit live-voice start or Wake Word enable click, never on dashboard mount.
  - On other routes while live voice is active: renders `[data-testid="aevora-global-pill"]` (`AevoraGlobalFloatingPill`) in the bottom-right corner with live transcript, click-to-open (`/dashboard/aevora`), input-only mute/unmute, and stop controls.
  - The dashboard home (`frontend/app/dashboard/page.tsx`) shows Aevora capability readiness from `/api/v1/capabilities` and only links to `/dashboard/aevora`. It does not mount a listener, request microphone permission, or start a voice session.
- The Aevora workspace animates its session and right-side panes, Files/States/Settings transitions, folder and file rows, open-file tabs, previews, and conversation entries. Motion follows the operating system's reduced-motion preference.

---

## 5. Voice Orb V3.2 Mathematics & 11-State Machine

Implemented in `frontend/app/dashboard/deepspace/_components/voice-orb/engine.ts`:

1. **Fibonacci Sphere Distribution:**
   For particle index $i \in [0, N-1]$ ($N \in [2000, 20000]$):
   - $y_i = 1 - \frac{2(i + 0.5)}{N}$
   - $r_i = \sqrt{\max(0, 1 - y_i^2)}$
   - $\theta_i = i \cdot 2.39996323$ (golden angle)
   - $p_i = (r_i \cos\theta_i,\; y_i,\; r_i \sin\theta_i)$
2. **Damped Spring State Blending:**
   The 11-state weight vector $w \in \mathbb{R}^{11}$ evolves via:
   - $v_j \leftarrow (v_j + 60(\mathbb{I}[j = s] - w_j)\Delta t)\cdot e^{-15\Delta t}$
   - $w_j \leftarrow w_j + v_j \Delta t$
3. **Audio Band Decomposition (`AnalyserNode`, `fftSize = 256`):**
   - **Bass:** bins $0..7$, **Midrange:** bins $8..27$, **Treble:** bins $28..63$.
   - Exponential smoothing in shader/engine: $L \leftarrow L + (L_{\text{target}} - L)(1 - e^{-10\Delta t})$.
   - **Barge-in:** when `interruptOnVoice` is enabled and mic Bass or Midrange exceeds `0.36` during playback, playback stops and the orb executes a `450 ms` `interrupting` collapse before returning to `listening`.
4. **11 Supported States:** `idle`, `listening`, `thinking`, `speaking`, `searching`, `interrupting`, `connecting`, `disconnected`, `duplex`, `coding`, `executing`.
   Live audio, connection, turn, interrupt, and tool events drive the runtime state. Tool phases are preserved as `searching`, `coding`, or `executing`; the clickable state legend is a visual preview, not a simulation of provider activity.
5. **Persisted Preferences (`localStorage` key `averqel_voice_orb_settings_v1`):** `themeId` (`ice`, `monochrome`, `emerald`, `violet`, `custom`), `customColor`, `intensity` (`0.2–2.0`), `particles` (`2000–20000`), `adaptiveQuality`, `reducedMotion`, and `interruptOnVoice`, editable in `frontend/app/dashboard/settings/voice/page.tsx`.
