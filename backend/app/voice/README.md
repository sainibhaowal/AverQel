# voice - Aevora live voice pipeline, sessions, workspace, and browser routes

## Purpose
Backend for Aevora, AverQel's real-time voice assistant: live WebSocket audio streaming,
frame-based STT/LLM/TTS pipeline, WebRTC transport helpers, voice session persistence,
autonomous tool execution, and tenant/user-scoped workspace file and browser routes.

## Layout
```
voice/
├── __init__.py
├── api/
│   ├── __init__.py
│   ├── aevora.py                   Parent router (prefix /voice/aevora) mounting sub-routers
│   ├── aevora_browser_routes.py    Browser routes mounted under /voice/aevora
│   ├── aevora_sessions_routes.py   Identity and session CRUD routes
│   ├── aevora_voice_routes.py      Voice config, ticket, and WS /live streaming endpoint
│   └── aevora_workspace_routes.py  Workspace file/folder CRUD routes
├── schemas/
│   ├── __init__.py
│   └── aevora.py                   Pydantic request/response schemas for Aevora
└── services/
    ├── __init__.py
    ├── aevora_sessions.py          PostgreSQL-backed session, message, and memory persistence
    ├── aevora_tools.py             Autonomous read, web, document, and MCP tool execution
    ├── aevora_workspace.py         Tenant- and user-scoped workspace files and session storage
    ├── hosted_streaming_stt.py     WebSocket streaming STT sessions (Deepgram & Cartesia)
    ├── pipeline_runtime.py         LiveKit-Agents-inspired voice pipeline runtime
    └── aevora/                     4 sub-domain folders (12 modules; see aevora/README.md):
        ├── core/                   constants, frames
        ├── pipeline/               frame_pipeline, pipeline_ws, processors, tool_events
        ├── providers/              live_adapters, llm_stream, provider_selection, stt_tts
        └── transport/              audio_utils, webrtc_transport
```

## Public API / entry points
Registered in `app/main.py`: `from app.voice.api import aevora as voice_aevora` and
`app.include_router(voice_aevora.router, prefix=settings.api_prefix)`.

Router prefix `/voice/aevora` (`tags=["voice-aevora"]`):
- Browser sub-router (`aevora_browser_routes.py`): 2 GET, 1 POST, 1 DELETE routes
- Sessions sub-router (`aevora_sessions_routes.py`): `GET /identity`, `GET/POST /sessions`, `PATCH/DELETE /sessions/{...}`
- Voice sub-router (`aevora_voice_routes.py`): ticket `POST /ticket`, voice/provider endpoints, `WS /live`
- Workspace sub-router (`aevora_workspace_routes.py`): `GET /files`, `POST /folders`, `POST /files/rename|copy|edit`, upload/download/delete routes

## Data models
No `models/` directory inside `voice/`; `aevora_sessions.py` persists sessions, messages, and
memories in PostgreSQL (see `app/deepspace/memory` / `app/infra/database/model_registry.py`).

## Background jobs / workers
None.

## Dependencies
- Imports: `app.auth.dependencies` (`require_permissions`, auth context), `app.core`
  (`rich_markdown_prompt`, config/errors), `app.workspace.agent_tools`,
  `app.workspace.services.service.format_active_persona_instruction`, and provider/document/MCP services.
- Imported by: `app/main.py` (router registration) and DeepSpace/voice integration tests.
- External: `fastapi` (WebSocket), Deepgram & Cartesia streaming STT, LiveKit/WebRTC adapters.

## Security & tenancy notes
- Session and workspace routes enforce `require_permissions("queries:run")`.
- Live WebSocket streaming uses a minted ticket endpoint (`POST /ticket`).
- `aevora_workspace.py` scopes files and session storage to tenant and user.
- `aevora_sessions.py` scrubs persisted URLs via `_scrub_persisted_urls`.

## Tests
- `backend/tests/unit/test_aevora_alignment.py`
- `backend/tests/unit/test_aevora_native_frame_pipeline_and_webrtc.py`
- `backend/tests/unit/test_aevora_pipeline_simulation.py`
- `backend/tests/unit/test_aevora_sessions.py`
- `backend/tests/unit/test_aevora_tool_batches.py`
- `backend/tests/unit/test_aevora_workspace_widget_save.py`
- `backend/tests/unit/test_capabilities_voice.py`
- `backend/tests/unit/test_deepspace_stt.py`
- `backend/tests/unit/test_voice_providers_catalog.py`

## Related docs
- [docs/aevora/README.md](../../docs/aevora/README.md)
- [docs/aevora/01-pipeline-architecture.md](../../docs/aevora/01-pipeline-architecture.md)
- [docs/aevora/02-vad-turn-detection-and-interruption.md](../../docs/aevora/02-vad-turn-detection-and-interruption.md)
- [docs/aevora/03-local-onnx-models-and-tts-stt.md](../../docs/aevora/03-local-onnx-models-and-tts-stt.md)
- [docs/capabilities/11-voice-and-realtime-audio.md](../../docs/capabilities/11-voice-and-realtime-audio.md)
