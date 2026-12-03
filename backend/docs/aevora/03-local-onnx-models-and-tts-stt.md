# 03 · Built-in CPU ONNX Models (`STT`, `TTS`, `VAD`) & Latency Telemetry

Aevora bundles **100% offline CPU inference** using `sherpa-onnx==2.0.3` (C++ ONNX Runtime) with zero external GPU or API key dependencies. Models live under `backend/models/` (`/app/models/` inside Docker).

---

## 1. Local Model Inventory (`backend/models/`)

```
backend/models/
├── vad/
│   └── silero_vad.int8.onnx                                           # 208 KB · Neural VAD
├── stt/
│   ├── sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06/           # Word-by-word English streaming
│   └── sherpa-onnx-nemo-fast-conformer-transducer-en-de-es-fr-14288-int8/ # EN · DE · ES · FR multilingual
└── tts/
    ├── kokoro-int8-en-v0_19/                                          # Most natural CPU voice (24 kHz, 11 voices)
    │   ├── model.int8.onnx, voices.bin, tokens.txt, lexicon.txt
    ├── vits-piper-en_US-lessac-medium/                                # Ultra-low-latency CPU voice (22.05 kHz)
    │   └── en_US-lessac-medium.onnx, tokens.txt, lexicon.txt
    └── sherpa-onnx-supertonic-tts-int8-2026-03-06/                    # Flow-matching CPU TTS (44.1 kHz, 4 voices)
        └── duration_predictor/text_encoder/vector_estimator/vocoder.int8.onnx, voice.bin, tts.json, unicode_indexer.bin
```

Download / refresh script: `bash backend/scripts/download-local-tts-models.sh backend/models`

---

## 2. Built-in Speech-to-Text (`stt_service.py`)

| Model ID | Engine (`sherpa-onnx`) | Languages | Streaming Mode | Endpointing |
| :--- | :--- | :--- | :--- | :--- |
| `sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06` | `OnlineRecognizer.from_transducer` | English (`en`) | **True chunk-by-chunk** (`live_interim`) | Built-in Zipformer endpoint + `turn_grace_delay` |
| `sherpa-onnx-nemo-fast-conformer-transducer-en-de-es-fr-14288-int8` | `OfflineRecognizer.from_transducer` (`model_type="nemo_transducer"`) | English, German, Spanish, French | Silero VAD (`0.65s` silence) → `transcribe_local_offline_stt()` | `NeuralVadSession` |

---

## 3. Built-in CPU Text-to-Speech (`tts_service.py`)

```mermaid
flowchart LR
    Txt["Sentence Text"] --> Eng{"Resolved Engine"}
    Eng -->|kokoro-int8-en-v0_19| K["OfflineTtsKokoroModelConfig<br/>(model.int8.onnx + lexicon.txt + voices.bin)"]
    Eng -->|vits-piper-en_US-lessac-medium| P["OfflineTtsVitsModelConfig<br/>(en_US-lessac-medium.onnx + lexicon.txt)"]
    Eng -->|supertonic-tts-int8| S["OfflineTtsSupertonicModelConfig<br/>(4x int8.onnx + unicode_indexer.bin + voice.bin)"]
    K --> CB["OfflineTts.generate(..., callback=_cb)"]
    P --> CB
    S --> CB
    CB -->|Float32 -> Int16 PCM| Q["asyncio.Queue -> WebSocket audio frames"]
```

- **Important `sherpa-onnx` Lexicon Note:** Prebuilt `sherpa-onnx` PyPI wheels compile without `espeak-ng` embedded; passing `lexicon-en-us.txt` as `lexicon.txt` enables Kokoro and Piper tokenization on CPU cleanly.
- **Speaker Persona Catalog (`BUILTIN_LOCAL_TTS_PROVIDER_ID = "builtin-local-tts"`):**
  - **Kokoro:** `1` (`Bella`), `3` (`Sarah`), `4` (`Sky`), `2` (`Nicole`), `0` (`Alloy/AF`), `5` (`Adam`), `6` (`Michael`), `7` (`Emma`), `8` (`Isabella`), `9` (`George`), `10` (`Lewis`).
  - **Piper:** `0` (`Lessac`).
  - **Supertonic:** `0–3` (`Supertonic Default` .. `Voice 4`).

---

## 4. Discovery APIs & Per-Turn Latency Telemetry

### 4.1 Endpoints (`backend/app/voice/api/aevora.py`)
- `GET /api/v1/voice/aevora/local-stt` → lists discovered CPU STT models under `builtin-local-stt`.
- `GET /api/v1/voice/aevora/local-tts` → lists discovered CPU TTS models + speaker voices under `builtin-local-tts`.
- `POST /api/v1/voice/aevora/synthesize` → handles `provider_id="builtin-local-tts"` natively (`audio/wav`).

### 4.2 Per-Turn Telemetry Payload (`turn_complete`)
Every Pipeline turn reports exact millisecond breakdowns back to the frontend:

```json
{
  "type": "turn_complete",
  "metrics": {
    "sttMs": 118,
    "llmFirstMs": 265,
    "ttsFirstMs": 410,
    "totalMs": 940
  }
}
```

- **`sttMs`**: STT transcription duration (omitted when pre-transcribed via `Streaming Zipformer` or typed text).
- **`llmFirstMs`**: Time from LLM start until Sentence 1 is queued for TTS (near `0ms` when Preemptive LLM matches).
- **`ttsFirstMs`**: Time from turn start until the first PCM16 audio slice is sent over WebSocket.
- **`totalMs`**: End-to-end server turn completion time.
