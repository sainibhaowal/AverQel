# Aevora Native Voice Architecture (`backend/docs/aevora/`)

**Status:** Implemented end-to-end (Native Live Duplex + Cross-Platform `STT → LLM → TTS` Pipeline + Built-in Local CPU ONNX Models)

Aevora is AverQel's real-time voice companion and workspace agent. It runs **100% natively** inside AverQel's FastAPI backend and Next.js / Electron frontend using direct **WebSocket PCM16 streaming** (with optional **WebRTC `RTCDataChannel`** transport and automatic WebSocket fallback), **`sherpa-onnx` C++ CPU inference**, **`ProviderRegistry` LLM streaming**, and a custom **WebGL2 particle Orb** — requiring **no external LiveKit SFU server, TURN infrastructure, or SIP gateway**.

---

## 1. End-to-End System Topology

```mermaid
flowchart TB
    subgraph Browser["Frontend (Next.js / Electron Desktop)"]
        Mic["Mic 16kHz Mono PCM16<br/>(AudioWorklet: stt-pcm-processor + AEC)"]
        Orb["WebGL2 VoiceOrb<br/>(idle · listening · thinking · speaking · duplex<br/>+ click shockwave / back-wave)"]
        UI["AevoraPage + Workspace<br/>(Native Live | Pipeline · 3-Tile Picker + Backups · Logs Tab)"]
        Echo["Barge-In / Echo-Gate<br/>(interruptOnVoice · 350ms tail when off)"]
    end

    subgraph API["FastAPI Backend (/api/v1/voice/aevora)"]
        WS["WS /voice/aevora/live<br/>(Redis Ticket Auth)"]
        Native["Native Live Relay<br/>Gemini Live · OpenAI Realtime · Groq"]
        Pipe["Pipeline Runtime<br/>(pipeline_runtime.py)"]
        Tools["Aevora MCP & Workspace Tools<br/>(web_search · web_fetch · files · memory)"]
        Store["PostgreSQL Session Store<br/>(AevoraSessionStore)"]
    end

    subgraph LocalCPU["Built-in CPU ONNX (backend/models/)"]
        VAD["Silero VAD INT8<br/>(silero_vad.int8.onnx)"]
        STT["Streaming Zipformer EN<br/>FastConformer EN·DE·ES·FR"]
        TTS["Kokoro-82M INT8<br/>Piper Lessac · Supertonic INT8"]
    end

    subgraph CloudOrLocalLLM["Connected Providers (ProviderRegistry)"]
        LLM["LM Studio · Ollama · Anthropic<br/>OpenAI · Google · DeepSeek · Groq"]
        ExtVoice["Cartesia · Deepgram · ElevenLabs · OpenAI"]
    end

    Mic -->|Binary PCM16 frames| WS
    UI -->|JSON text / pipeline_playback| WS
    WS -->|mode=native| Native
    WS -->|mode=pipeline| Pipe
    Pipe --> VAD
    Pipe --> STT
    Pipe --> ExtVoice
    Pipe --> LLM
    LLM <--> Tools
    Pipe --> TTS
    Pipe -->|audio + output_transcript + metrics| WS
    WS --> Echo
    WS --> Orb
    WS --> Store
```

---

## 2. Documentation Index

| Document | Scope | Key Diagrams Included |
| :--- | :--- | :--- |
| **[01-pipeline-architecture.md](01-pipeline-architecture.md)** | Cross-Platform `STT → LLM → TTS` pipeline, dual `asyncio` queues, preemptive LLM, tool loop | Sequence diagram, queue pipeline, pre-warm lifecycle |
| **[02-vad-turn-detection-and-interruption.md](02-vad-turn-detection-and-interruption.md)** | Neural Silero VAD, `0.65s` patience, `turn_grace_delay` utterance coalescing, barge-in & false-interruption auto-resume | State machine, pause-merging timeline, interruption matrix |
| **[03-local-onnx-models-and-tts-stt.md](03-local-onnx-models-and-tts-stt.md)** | Built-in CPU ONNX models (`Kokoro`, `Piper`, `Supertonic`, `Zipformer`, `FastConformer`, `Silero`), lexicon, streaming callback, latency telemetry | Model inventory diagram, TTS callback flow, API schema |
| **[04-frontend-ui-orb-and-sessions.md](04-frontend-ui-orb-and-sessions.md)** | Composer `Native Live \| Pipeline` UI, 3-tile picker filtering, `States` vs `Settings` separation, WebGL2 Orb shader & shockwave/back-wave | UI layout diagram, Orb shader shell diagram |
| **[05-testing-and-quality.md](05-testing-and-quality.md)** | Offline regression command, repeated interruption checks, browser/provider validation tiers, diagnostic artifacts | Test-tier and evidence matrix |
| **[../capabilities/15-native-browser-use.md](../capabilities/15-native-browser-use.md)** | Interactive headless browser (`browser_task`), per-site approvals, handoff, sidebar panel, worker/Squid isolation | Browser architecture diagram, route/action tables |
| **[../capabilities/14-proactive-automations-and-aevora.md](../capabilities/14-proactive-automations-and-aevora.md)** | Automations, proactive watchers, `AutomationAnnouncer` speech queue, floating-pill boundary | Flow diagram, API/state tables |

## 3. Aevora Quality Checks

Run the deterministic, database-free Aevora regression suite from the repository root:

```bash
./backend/scripts/test-aevora-quality.sh
```

To repeat the race-sensitive streaming-interruption and silence-turn-commit cases 20 times and retain each log and JUnit report:

```bash
./backend/scripts/test-aevora-quality.sh --repeat 20
```

See [05-testing-and-quality.md](05-testing-and-quality.md) for what these checks prove, frontend checks, and the separately controlled live-audio/provider validation procedure.

---

## 4. Dual-Mode Architecture Matrix

| Capability | **Native Live Mode** (`mode=native`) | **Cross-Platform Pipeline Mode** (`mode=pipeline`) |
| :--- | :--- | :--- |
| **Providers** | `gemini_live`, `openai_live`, `groq` | **Any** STT + **Any** Chat LLM (incl. LM Studio/Ollama) + **Any** TTS (incl. Built-in CPU ONNX) |
| **Voice Bar Selection** | Single Voice Model Picker | 3-Tile Picker (`1. Ears (STT)` → `2. Brain (LLM)` → `3. Voice (TTS)`) + optional Backup Failover |
| **Turn Detection** | Upstream server VAD | Tunable `Silero VAD` (`turnPauseMs` `250–1800ms`) + `PcmNoiseSuppressor` (85 Hz HPF + adaptive noise-floor gate) + `TurnCompletionClassifier` + `turn_grace_delay` |
| **Streaming Latency** | Direct upstream audio stream | Pre-warmed ONNX + Preemptive LLM + Sentence Chunking + `DualOutputStreamChunker` + 2.0s Tool-Wait Fillers + `durationMs`/`spokenText` |
| **Resilience & Failover** | Upstream session reconnect | Per-stage safe retry + automatic **Backup STT / LLM / TTS** failover + WebRTC `RTCDataChannel` with WS PCM fallback |
| **Tool Execution** | Gemini/OpenAI Realtime function declarations (sanitized via `_gemini_schema()`); `browser_task` hidden when the browser worker is unavailable; pending browser approval substitutes a model-safe payload (Gemini) / suppresses `response.create` (OpenAI) | Chat-format function definitions + `execute_aevora_tool()` (up to 8 interleaved rounds; tenant+user-scoped sessions via `_scoped_session` for workspace/memory tools; sequential batches stop after a pending browser approval) |
| **Talk-Over Barge-In** | Echo-safe half-duplex by default; opt-in only when browser reports AEC active | Sustained 6-frame frontend gate + `NeuralVadSession` barge-in (`low`/`balanced`/`high`) + word-level heard-offset truncation (`/barge-in`) + `1.0s` auto-resume |
| **Diagnostics & QA** | Transcript metrics | **`Logs` tab** (`trajectory` events, stage latencies, retries/failovers) + `test_aevora_pipeline_simulation.py` |
| **Global Controls & UI** | Unified `Voice Persona`, input-only `Mute`, real-time `Native ↔ Pipeline` hot-switch, dual Wake Word, `^ Show composer`, recent-14 window | Same unified controls across `/dashboard/aevora` and `AevoraGlobalFloatingPill` |
