# 02 · VAD, Continuous Turn Detection & Interruption Engineering

This document details how Aevora handles **neural speech detection**, **mid-sentence pause tolerance**, **preemptive generation**, **echo-gating**, **barge-in interruption**, and **false-interruption auto-resume**.

---

## 1. Turn-Detection State Machine

```mermaid
stateDiagram-v2
    [*] --> Listening: Mic Active (duplex)
    Listening --> SpeechActive: Silero VAD >= 0.5 / Zipformer interim
    SpeechActive --> SpeculativeWarmup: >= 3 words (Preemptive LLM started)
    SpeculativeWarmup --> GraceWindow: Pause detected
    SpeechActive --> GraceWindow: Pause detected

    GraceWindow --> SpeechActive: User resumes talking before deadline<br/>(Chunks merged continuously)
    GraceWindow --> Generating: Silence > turn_grace_delay<br/>(0.22s clean end / 0.45s neutral / 0.95s connector)

    Generating --> Speaking: Sentence 1 PCM16 streams<br/>(pipeline_playback = true)
    Generating --> Interrupted: Neural VAD voice OR Orb Click

    Speaking --> Listening: All sentences done + 650ms tail guard<br/>(pipeline_playback = false)
    Speaking --> Interrupted: Orb Click / End Live (back-wave)

    Interrupted --> FalseInterruptResume: No speech/transcript within 1.0s
    FalseInterruptResume --> Speaking: Auto-resume remaining sentences
    Interrupted --> SpeechActive: Real user speech arrives
```

---

## 2. Continuous Listening & Pause Tolerance

To prevent cutting users off when they pause to think mid-sentence:

### 2.1 Neural Silero VAD (`NeuralVadSession`)
- **Weights:** `backend/models/vad/silero_vad.int8.onnx` (`208 KB`), loaded via `sherpa_onnx.VoiceActivityDetector`.
- **Parameters:**
  - `sample_rate = 16000`, `window_size = 512` (`32 ms`)
  - `threshold = 0.5`
  - `min_speech_duration = 0.18s` (rejects short clicks/pops)
  - `min_silence_duration = 0.65s` (keeps natural breathing/thinking pauses in **one** segment)
  - `max_speech_duration = 20.0s`
- **Fallback:** If `silero_vad.int8.onnx` is absent (e.g., isolated unit tests), automatically falls back to RMS pre-roll VAD (`rms >= 160.0`, 4-frame `deque` pre-roll, `AdaptiveEndpointing`).

### 2.2 Smart Utterance Coalescing (`turn_grace_delay`)
For **Streaming Zipformer EN**, even after an acoustic endpoint fires, Aevora holds chunks in `pending_user_texts` across a dynamic grace window:

| Last Words Before Pause | Grace Window | Behavior When User Continues Speaking |
| :--- | :--- | :--- |
| Ends with **`.`**, **`?`**, or **`!`** | **`0.22s`** | Commits quickly as a finished turn |
| Neutral phrase (no punctuation) | **`0.45s`** | Cancels timer on new `interim`, merges text |
| Ends with connector (`and`, `or`, `but`, `so`, `because`, `to`, `for`, `of`, `with`, `the`, `und`, `oder`, `aber`, `weil`, `mit`, `zu`, `für`) | **`0.95s`** | Waits for continuation and merges into one complete query |

```
User: "I want to check"  ──[0.50s pause]──▶ "the weather in Berlin"
         │                                          │
  pending_user_texts = ["I want to check"]    Timer cancelled!
  Preemptive LLM warms up silently            Merged: "I want to check the weather in Berlin"
```

---

## 3. How Interruption Works (Exact Behavior Matrix)

| Scenario | Trigger Mechanism | What Happens Under the Hood |
| :--- | :--- | :--- |
| **1. User speaks while Aevora is *Thinking / Generating*** | `NeuralVadSession.is_speech_detected()` (Silero VAD OR `RMS >= 750.0`) or Zipformer `final` | Cancels `pipe_turn_task` + `tts_worker`, drains `tts_queue`, emits `{"type": "interrupted"}`, triggers Orb `interrupting` pulse |
| **2. Brief noise spike interrupts *Thinking / TTS Queue*** | Speech trigger followed by **0 words** for `1.0s` | **False-Interruption Auto-Resume:** remaining unsent sentences (`planned_sentences[spoken_index:]`) are saved in `pending_resume_sentences` and automatically spoken after `1.0s` |
| **3. Aevora is actively *Speaking Out Loud* (Browser Speakers)** | Default: `pipeline_playback: true` echo gate pauses mic uploads. Opt-in barge-in requires `interruptOnVoice: true` **and** browser track `echoCancellation: true`; current audio is fed to Silero/RMS (with a `400` RMS floor) and checked against the selected sensitivity. | **Echo-safe default:** Browser suppresses mic upload during playback and uses a **`650ms` tail guard** after natural playback completion. **Opt-in barge-in:** When the browser confirms AEC is active, mic frames continue; a bounded four-chunk pre-roll preserves speech onset. On confirmed sustained speech, Aevora cancels the active turn, emits `{"type": "interrupted"}` (stopping `AudioBufferSourceNode`s), immediately resumes mic upload, resets VAD state, and replays the buffered onset once into the selected STT path. Logs show capture settings and whether barge-in was enabled. Headphones remain the most reliable way to prevent acoustic echo. |
| **4. User clicks the Orb or `Live` button while speaking** | UI click (`handleOrbClick` / `closeAssistant`) | Immediately calls `stopLivePlayback()`, closes WebSocket cleanly, and fires the Orb **inward back-wave** (`shockDir = -1`) |
| **5. Native Live Mode (`gemini_live` / `openai_live`)** | Browser `echoCancellation: true` AEC | Upstream duplex WebSocket stays open continuously for full talk-over barge-in |

---

## 4. Latency vs. Safety Tradeoff Diagram

```
[TTS Playing] ──(AEC + opt-in gate)──▶ [Silero/RMS + 4-chunk pre-roll]
                                           │ confirmed speech
                                           ├──▶ [Stop playback + immediate mic resume]
                                           └──▶ [Replay onset once into streaming STT]

[Natural TTS end] ──(650ms echo tail)──▶ [Mic frames accepted]
```

- **Why `output_playing` gates speaker bleed by default:** Local or hosted TTS played through speakers can bleed into the microphone and create a self-listening loop. Barge-in is opt-in and is allowed only if the browser reports active echo cancellation; users can turn it on again after migration in Aevora settings.
- **Why `650ms` tail guard exists (`VoiceAssistantContext.tsx`):** Room reverberation and browser audio buffer drain take several hundred milliseconds after `AudioBufferSourceNode.onended` fires.
- **STT hallucination & self-echo suppression (`pipeline_runtime.py` & `aevora.py`):** OpenAI/Groq Whisper requests use `verbose_json` to reject silence hallucinations (`no_speech_prob >= 0.60`, `avg_logprob <= -1.0`, or `compression_ratio >= 2.4`), `sanitize_stt_transcript()` drops punctuation-only or known filler hallucinations, `has_sufficient_speech_energy()` skips near-silence utterances, and `is_self_echo_transcript()` suppresses transcripts matching Aevora's recently spoken TTS text within a `4.0s` window.

---

## 5. Tunable Voice Timing & Barge-In Sensitivity (`Settings` Tab)

| Control | Range / Options | Backend Parameter | Effect |
| :--- | :--- | :--- | :--- |
| **Turn pause tolerance** | `250ms` – `1800ms` (default `650ms`) | `turn_pause_ms` → `NeuralVadSession(silence_ms=...)` & `predict_end_of_turn(..., pause_ms=...)` | Scales both Silero/RMS end-of-turn silence and Smart Turn grace timers proportionally (`0.35x`–`2.8x`) |
| **Smart Turn Predictor** | Automatic (`predict_end_of_turn`) | Linguistic completeness + trailing `400ms` PCM16 energy decay (`falling_energy` / `sustained_energy`) | Emits `trajectory: smart_turn` (`p=0.05..0.98`) and picks fast (`0.20s`), neutral (`0.45s`), or patient (`0.95s`) turn-end delay |
| **Interruption sensitivity** | `Low` · `Balanced` · `High` | `barge_in_sensitivity` → `NeuralVadSession` | `high`: `650` RMS / `0.55` Silero / 2 frames · `balanced`: `850` RMS / `0.60` Silero / 2 frames · `low`: `1100` RMS / `0.70` Silero / 3 consecutive frames |

---

## 6. Noise Suppression, Acoustic-Semantic Turn Scoring, & Dual Wake Word Gating

- **Server-Side Noise Filter (`PcmNoiseSuppressor` in `pipeline_runtime.py`):** Applies an 85 Hz 1st-order high-pass filter (`hp_alpha = 0.967`) and an adaptive stationary noise-floor soft-gate on incoming 16 kHz PCM16 frames before VAD and STT.
- **Acoustic + Semantic Turn Completion (`TurnCompletionClassifier`):** Combines `AdaptiveEndpointing` pause rhythm with semantic completeness scoring (`score_completeness()`, `recommended_delay()`) on interim/partial transcripts to prevent mid-sentence thinking pauses from prematurely ending a turn.
- **Sustained-Speech Frontend Barge-In & Heard-Offset Truncation (`VoiceAssistantContext.tsx`, `/barge-in`):** Client-side barge-in requires a sustained 6-frame speech streak (`localBargeInStreakRef >= 6`) before interrupting local playback, and maps `durationMs` + `spokenText` word-level timing to truncate unspoken text via `/barge-in` on `interrupted`.
- **Dual Browser + Server Wake Word Gating (`wake-word.ts`, `pipeline_runtime.py`, `pipeline_ws.py`, `aevora_voice_routes.py`):**
  - Wake Word is off by default and session-only. Enabling it from the explicit Aevora toggle requests microphone permission first (`getUserMedia({ audio: true })`), stops the probe track, and only then starts the client-side recognizer (`SpeechRecognition`), which matches expanded Aevora phrases/phonetics plus custom assistant names and extracts trailing commands via `extractCommandAfterWakeWord()`, opening a 14-second active command window. Dashboard mount never opens the microphone, and provider/model refreshes do not restart the recognizer.
  - Live `wake_word_config` WebSocket messages keep server gating synchronized; if browser `SpeechRecognition` errors (`network` / `audio-capture`), audio continues streaming and backend `matches_aevora_wake_word()` enforces wake-word gating and emits `wake_triggered`.
