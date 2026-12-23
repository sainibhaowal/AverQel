# 01 · Cross-Platform `STT → LLM → TTS` Pipeline Architecture

This document explains how Aevora's **Cross-Platform Pipeline Mode** (`WS /api/v1/voice/aevora/live?mode=pipeline`) achieves sub-second Time-to-First-Audio (TTFA) without external orchestration servers.

---

## 1. End-to-End Turn Execution Sequence

```mermaid
sequenceDiagram
    autonumber
    participant Browser as Browser (AudioWorklet + Web Audio)
    participant WS as FastAPI WS (/voice/aevora/live)
    participant Pre as Pre-Warm / Preemptive Task
    participant STT as Ears (Zipformer / FastConformer / API)
    participant LLM as Brain (ProviderRegistry + Tools)
    participant TTS as Voice (Local ONNX Callback / API TTS)

    Browser->>WS: Connect (?mode=pipeline&stt_provider_id=...&llm_provider_id=...&tts_provider_id=...)
    WS-->>Browser: {"type": "ready", "mode": "duplex"}
    WS-)Pre: Background _prewarm_local_models() (loads ONNX into RAM once)

    loop Microphone 16kHz PCM16 Stream
        Browser->>WS: Binary PCM16 frame
        WS->>STT: Streaming Zipformer feed_pcm16() OR Silero VAD accept_pcm16()
        STT-->>Browser: {"type": "live_interim", "text": "..."}
        opt >= 3 normalized words
            WS-)Pre: Speculative _run_preemptive(combined_text)
        end
    end

    Note over WS,STT: Grace timer expires cleanly -> input_transcript emitted
    WS-->>Browser: {"type": "input_transcript", "text": "..."}
    WS->>LLM: _stream_pipeline_reply_sentences() (adopts Preemptive if matched)

    loop Incremental LLM Delta Stream
        LLM-->>LLM: Strip <think>...</think> + SentenceStreamChunker
        opt Tool Call Emitted
            LLM-->>Browser: {"type": "spoken_transcript", "text": "Give me a moment..."}
            LLM-->>Browser: {"type": "tool_call"}
            LLM->>LLM: execute_aevora_tool() (<= 8 rounds, interleaved)
            LLM-->>Browser: {"type": "tool_result"}
        end
        LLM-->>Browser: {"type": "spoken_transcript", "text": "Narration...", "raw": true}
        LLM-->>Browser: {"type": "output_transcript", "text": "## Rich Markdown\n...", "raw": true}
        LLM->>TTS: tts_queue.put("Narration sentence 1.")
        TTS-->>Browser: {"type": "audio", "data": "<base64 PCM16>", "sampleRate": 24000}
        Browser->>WS: {"type": "pipeline_playback", "active": true}
    end

    WS-->>Browser: {"type": "turn_complete", "metrics": {"sttMs", "llmFirstMs", "ttsFirstMs", "totalMs"}}
    Browser->>WS: {"type": "pipeline_playback", "active": false} (after 350ms tail)
```

---

## 2. Core Pipeline Mechanisms

### 2.1 Background ONNX Pre-Warming
On connection (`ready`), `aevora.py` immediately spawns `_prewarm_local_models()`:
- `local_stt`: warms `get_online_recognizer(model_id=...)` (the selected Streaming Zipformer) or `get_offline_nemo_recognizer(model_id=...)` (the selected FastConformer).
- `local_tts`: warms `get_local_tts_engine(tts_model)` (`Kokoro-82M`, `Piper`, or `Supertonic`).
- Eliminates the cold-start `0.5s–1.5s` ONNX load penalty on Turn 1.

### 2.2 Sentence-by-Sentence `LLM → TTS` Queue (`pipeline_runtime.py`)
```
LLM token deltas ─▶ Strip <think>...</think> ─▶ SentenceStreamChunker ─▶ asyncio.Queue ─▶ clean_text_for_tts() ─▶ _tts_consumer() ─▶ WebSocket PCM16
```
- **`SentenceStreamChunker`** protects decimals (`1.2.3`), abbreviations (`Mr.`, `Dr.`, `Ph.D.`), websites (`.com`), and ellipses (`...`) before splitting at sentence boundaries (`. ! ? 。 ！ ？ ؟ ۔ । ॥`).
- **`clean_text_for_tts()`** strips Markdown syntax (`**bold**`, `*italic*`, `` `code` ``, `[label](url)`, `# headings`, `- bullets`, fenced code blocks) right before TTS synthesis while preserving rich Markdown in `output_transcript`.
- **Minimum sentence length (`20` chars)** prevents choppy 1-word TTS requests while starting audio synthesis as soon as Sentence 1 finishes.
- **Parallel Execution:** While `_tts_consumer` synthesizes and streams Sentence 1, `_stream_pipeline_reply_sentences` is already streaming Sentence 2 & 3 from the LLM.

### 2.3 Mid-Sentence Local & Hosted Streaming TTS (`tts_service.py` & `_stream_hosted_tts_audio`)
- **Local ONNX (`local_tts`):** `_tts_consumer` runs `stream_local_tts(..., on_chunk=...)` in a worker thread, pushing every partial PCM16 buffer onto `audio_q` via `loop.call_soon_threadsafe(...)`.
- **Hosted Streaming TTS (`cartesia`, `deepgram`, `elevenlabs`, `openai`):** `_stream_hosted_tts_audio()` uses `httpx.AsyncClient.stream("POST", ...)` + `aiter_bytes()` against raw `24kHz` PCM endpoints so audio chunks begin playing in the browser immediately as bytes arrive instead of waiting for the full sentence waveform.
- **Gemini Live TTS:** Pipeline mode calls Gemini's `generateContent` audio endpoint for the selected sentence, decodes its inline PCM/WAV result, and sends that audio to the browser. Gemini returns the synthesized sentence as one result rather than a stream of audio bytes.
- **Hosted Streaming STT (`deepgram`, `cartesia`):** `HostedStreamingSttSession` opens an upstream WebSocket (`/v1/listen` / `/stt/ws`) to emit live word-by-word `live_interim` transcripts and feed `Preemptive LLM` + `Smart Turn` continuously (with automatic fallback to `NeuralVadSession` + REST STT if unavailable).

### 2.4 WebSocket Failure and Shutdown
- Browser-initiated stop closes the voice connection normally (`1000`); an intentional browser disconnect is treated as normal teardown.
- If a Native Gemini/OpenAI upstream stream ends unexpectedly, Aevora sends an error event when possible and closes the browser connection with `1011` instead of silently returning and leaving the browser to report `1006`.
- Route-level errors always attempt the close frame even if sending the error event fails. The browser may still report `1006` if the network or client socket is already gone before the close frame arrives.

### 2.5 Tool Calling Loop & Dynamic Multi-Step Interleaved Timeline (`aevora_tools.py`, `llm_stream.py`)
When `auth` and `session_id` are present, `_stream_pipeline_reply_sentences`:
1. Supplies nested chat function definitions (`{type: "function", function: {name, parameters}}`) and `tool_choice="auto"` to `ChatGenerateRequest`; OpenAI Realtime keeps its separate flat declaration format.
2. Accumulates OpenAI-style `tool_calls_delta` fragments via `merge_tool_call_deltas()`.
3. Executes up to **8 interleaved tool rounds** per turn using `execute_aevora_tool()` (`web_search`, `web_fetch`, `read_url`, `aevora_save_file`, workspace/memory tools).
4. Uses `DualOutputStreamChunker` (`pipeline_runtime.py`) so `<speak>...</speak>` narration streams to `spoken_transcript` (grayed UI voice block) and `tts_queue` immediately—even *before* or *between* tool calls—while raw Markdown deltas stream verbatim via `output_transcript` (`raw: true`) in exact chronological order.
5. Streams `tool_call` and `tool_result` JSON events to the UI timeline so tool execution renders identically to Native Live mode.

**Tool alignment (current behavior):**

- **Latest-turn focus / anti-repetition:** the system identity instructs the model to answer the latest user message directly, never repeat an earlier refusal or ambient-audio disclaimer, and ground on the latest tool result; tool content carries a grounding note to the same effect. Per-turn `turn_tools_used` (`name:status`) is appended to persisted assistant history as `\n[Tools used: …]`.
- **Preemptive-reply bypass:** a keyword gate (`_needs_live_tools` in `pipeline_ws.py` — inbox/email/calendar/todo/briefing/automation/memory/MCP/browser/login/click/fill/navigate…) disables the preemptive cached-reply path for such utterances so live tools run instead.
- **Browser tool (`browser_task`):** declarations (Gemini/OpenAI/chat) hide the tool entirely when `browser_available(settings)` is false. History arguments are replaced with redacted `safe_aevora_tool_arguments`; `tool_result` events carry `status`, sanitized `display_result`, error summary, and `pending_approval`. **On a pending browser approval the turn returns immediately — no further LLM reply is generated.** In the sequential batch executor, later calls after a pending approval receive a synthetic blocked result; whether the parallel `asyncio.gather` branch has the same guard is an open verification item (release/05 §5). Live adapters substitute a model-safe pending payload ("do not retry"); the OpenAI path additionally suppresses `response.create` while pending. There is **no server-side resume** for Aevora: the frontend resolves the approval card and sends `resume_prompt` via `voice.sendLiveText`, and continuation depends on the model re-calling `browser_task` (capability 15 §5). Full browser contract: [`../capabilities/15-native-browser-use.md`](../capabilities/15-native-browser-use.md).
- **Scoped sessions:** workspace/memory/document/MCP tools execute on `_scoped_session(auth)` (tenant **+ user** RLS context), replacing bare `SessionLocal()` calls.

### 2.6 Native Frame Isolation & WebRTC Transport (`services/aevora/`)
- **Standardized Frame Pipeline (`frames.py`, `frame_pipeline.py`, `processors.py`):** Native pure-`asyncio` `SystemFrame` (`StartInterruptionFrame`, `CancelFrame`, `PlaybackStateFrame`) and FIFO `DataFrame` (`InputAudioRawFrame`, `SpeechSegmentFrame`, `TranscriptionFrame`, `TextFrame`, `OutputAudioRawFrame`) processors (`VadProcessor → SttProcessor → LlmToolProcessor → TtsProcessor → TransportSinkProcessor`) with zero external `pipecat`/`livekit` dependencies.
- **Native WebRTC + WebSocket PCM Fallback (`webrtc_transport.py`):** Exposes `GET /api/v1/voice/aevora/webrtc/capabilities`, `POST /api/v1/voice/aevora/webrtc/offer`, and `DELETE /api/v1/voice/aevora/webrtc/{peer_id}` for `RTCPeerConnection` audio + unordered `RTCDataChannel("aevora-pcm", { ordered: false, maxRetransmits: 0 })` negotiation when `aiortc`/`av` is present (`webrtcAvailable: true`), automatically falling back to `WS /api/v1/voice/aevora/live` PCM16 otherwise.
- **Dual-Output Chunking & Word-Level Audio Metadata (`pipeline_runtime.py`, `pipeline_ws.py`):** `DualOutputStreamChunker.flush()` emits a concise TTS-only summary (`tts_sentences`) when `<speak>` tags are omitted so spoken summaries are never duplicated under plain-text replies. Each TTS chunk includes `durationMs` and `spokenText` metadata for exact heard-offset tracking.
- **Tool-Wait Filler Scheduler (`_delayed_tool_filler`):** When a tool call in Pipeline mode exceeds `2.0s`, the runtime emits a natural spoken filler phrase (e.g., `"Still checking that for you—one moment."`) so conversational pacing stays fluid.
- **Gemini Live & Workspace Tool Safety (`aevora_tools.py`):** `gemini_tool_declarations()` sanitizes schemas through `GoogleProvider._gemini_schema()` (stripping unsupported keys such as `additionalProperties`, `minLength`, `minimum`, and `maximum`), and workspace/memory tools (`aevora_remember`, `WORKSPACE_TOOL_NAMES`) open dedicated tenant+user-scoped DB sessions (`_scoped_session`). Tool declarations accept `settings` and hide `browser_task` when the browser worker is unavailable (`_visible_tool_specs`).

Pipeline makes Aevora's function tools available to the selected chat provider. The provider and model must support function calling; an unsupported model may ignore or reject the definitions. Tool requests emitted by the model run through the same authenticated Aevora tool executor and appear in the transcript activity timeline.

---

## 3. Provider Routing & Auth Summary

| Stage | Built-in Local (`provider_id`) | Cloud / Local Server (`ProviderConfig` UUID) |
| :--- | :--- | :--- |
| **1. Ears (STT)** | `builtin-local-stt` (`local_stt`, no DB row/key) | `cartesia`, `deepgram`, `elevenlabs`, `groq`, `openai`, `lmstudio`, `ollama` |
| **2. Brain (LLM)** | — | Any `supports_chat` provider via `ProviderRegistry.get_chat_provider_from_selection` |
| **3. Voice (TTS)** | `builtin-local-tts` (`local_tts`, no DB row/key) | `cartesia`, `deepgram`, `elevenlabs`, `groq`, `openai`, `openai_live`, `gemini_live`, `lmstudio`, `ollama` |

---

## 4. Backup Provider Failover & Safe Retry

```mermaid
flowchart LR
    Primary["Primary Stage Provider<br/>(STT / LLM / TTS)"] -->|Success| Emit["Stream Output + Trajectory"]
    Primary -->|Error / Timeout| Check{"Backup Configured?"}
    Check -->|Yes| Failover["Switch to Backup Provider<br/>Emit trajectory: failover"]
    Check -->|No| Retry["1 Safe Retry on Primary<br/>Emit trajectory: retry"]
    Failover --> Emit
    Retry --> Emit
```

- **Query Parameters:** `backup_stt_provider_id`, `backup_stt_model`, `backup_llm_provider_id`, `backup_llm_model`, `backup_tts_provider_id`, `backup_tts_model`.
- **LLM Safety:** Failover/retry triggers only if the primary LLM fails before yielding its first sentence, preventing duplicate or spliced replies.

---

## 5. End-to-End Turn Trajectory & Simulated QA

- **Live WebSocket Trajectory (`type: "trajectory"`):** Emits timestamped events (`turnId`, `stage`, `event`, `provider`, `model`, `durationMs`, `detail`) for `stt:done`, `llm:first_token`, `tool:tool_call`, `tool:tool_result`, `tts:first_audio`, `vad:barge_in`, `turn:auto_resume`, `retry`, `failover`, and `turn:complete`.
- **Turn Telemetry (`turn_complete.metrics`):** Reports `sttMs`, `llmFirstMs`, `ttsFirstMs`, `totalMs`, `retries`, `failovers`, and `providersUsed` (`stt`, `llm`, `tts`) directly to the UI **`Logs`** tab.
- **Stage Diagnostics:** The **`Logs`** tab records the selected STT input path, browser microphone capture settings and barge-in eligibility, first microphone PCM receipt, streaming interim/final transcripts, VAD utterance readiness, hosted STT fallback, LLM start/first output/completion, and TTS start/first audio/completion. Pipeline pauses mic upload during assistant playback by default; talk-over is opt-in and requires the browser to report echo cancellation active. Failed and empty-result events identify the STT, LLM, or TTS stage. Provider error details are length-limited and credential-like values are redacted before they are sent to the browser. Diagnostics are observational; they do not make test API calls or change provider selection. The local streaming recognizer is resolved from the selected model ID and reports a clear STT initialization error if that model is not installed.
- **Automated Simulation Harness:** [`backend/tests/unit/test_aevora_pipeline_simulation.py`](../../tests/unit/test_aevora_pipeline_simulation.py) runs a full `unit_no_db` WebSocket user-vs-Aevora simulation covering tool calling, Markdown-stripped TTS audio, streaming Zipformer recognizer wiring, playback barge-in, backup failover, and trajectory/latency assertions.
