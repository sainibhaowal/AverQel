# voice/services/aevora - Aevora modular frame pipeline

Index for all 12 modules under `backend/app/voice/services/aevora/`, grouped into 4 sub-domain
folders:

| Subfolder | Modules | Responsibility |
| --- | --- | --- |
| `core/` | `constants.py`, `frames.py` | Shared Aevora constants and pipeline frame definitions |
| `pipeline/` | `frame_pipeline.py`, `pipeline_ws.py`, `processors.py`, `tool_events.py` | Frame execution pipeline, processors, WebSocket loop, and tool event emitters |
| `providers/` | `live_adapters.py`, `llm_stream.py`, `provider_selection.py`, `stt_tts.py` | Live provider adapters, LLM streaming, provider selection, and STT/TTS bridges |
| `transport/` | `audio_utils.py`, `webrtc_transport.py` | Audio encoding/resampling utilities and WebRTC transport |

See [voice/README.md](../../README.md) for API routes, security notes, tests, and Aevora docs.
