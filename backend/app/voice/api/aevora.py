"""Authenticated Aevora Voice Assistant router aggregator & compatibility facade."""

from __future__ import annotations

import httpx  # noqa: F401
import redis.asyncio as aioredis  # noqa: F401
import websockets  # noqa: F401
from fastapi import APIRouter

from app.core.config import get_settings  # noqa: F401
from app.deepspace.api.chats import _require_websocket_permissions  # noqa: F401
from app.deepspace.services.voice.stt_service import (  # noqa: F401
    BUILTIN_LOCAL_STT_PROVIDER_ID,
    StreamingSttSession,
    get_offline_nemo_recognizer,
    get_online_recognizer,
    list_local_stt_models,
    transcribe_local_offline_stt,
)
from app.deepspace.services.voice.tts_service import (  # noqa: F401
    BUILTIN_LOCAL_TTS_PROVIDER_ID,
    get_local_tts_engine,
    list_local_tts_models,
    pcm16_to_wav_bytes,
    stream_local_tts,
    synthesize_local_tts,
)
from app.infra.database.session import SessionLocal, get_db  # noqa: F401
from app.providers.repositories.configs import ProviderConfigsRepository  # noqa: F401
from app.providers.services.adapters.voice_api_provider import (  # noqa: F401
    CARTESIA_API_VERSION,
    VOICE_PROVIDER_DEFAULT_URLS,
    VOICE_PROVIDER_TYPES,
)
from app.providers.services.security.secret_service import ProviderSecretService  # noqa: F401
from app.system.services.cache_service import get_redis_client  # noqa: F401
from app.voice.api.aevora_browser_routes import (
    list_browser_approvals,  # noqa: F401
    list_browser_sites,  # noqa: F401
    resolve_browser_approval,  # noqa: F401
    revoke_browser_site,  # noqa: F401
)
from app.voice.api.aevora_browser_routes import (
    router as _browser_router,
)
from app.voice.api.aevora_sessions_routes import (
    create_aevora_session,  # noqa: F401
    delete_aevora_session,  # noqa: F401
    get_voice_identity,  # noqa: F401
    list_aevora_sessions,  # noqa: F401
    update_aevora_session,  # noqa: F401
)
from app.voice.api.aevora_sessions_routes import (
    router as _sessions_router,
)
from app.voice.api.aevora_voice_routes import (
    create_voice_live_ticket,  # noqa: F401
    list_builtin_local_stt_catalog,  # noqa: F401
    list_builtin_local_tts_catalog,  # noqa: F401
    synthesize_voice_reply,  # noqa: F401
    voice_live_websocket,  # noqa: F401
)
from app.voice.api.aevora_voice_routes import (
    router as _voice_router,
)
from app.voice.api.aevora_workspace_routes import (
    copy_aevora_path,  # noqa: F401
    create_aevora_folder,  # noqa: F401
    delete_aevora_file,  # noqa: F401
    edit_aevora_file,  # noqa: F401
    list_aevora_files,  # noqa: F401
    preview_aevora_file,  # noqa: F401
    read_aevora_file,  # noqa: F401
    read_aevora_file_raw,  # noqa: F401
    rename_aevora_path,  # noqa: F401
    save_aevora_file,  # noqa: F401
    upload_aevora_file,  # noqa: F401
)
from app.voice.api.aevora_workspace_routes import (
    router as _workspace_router,
)
from app.voice.schemas.aevora import (  # noqa: F401
    AevoraBrowserApprovalDecisionRequest,
    AevoraFileEditRequest,
    AevoraFileWriteRequest,
    AevoraFolderCreateRequest,
    AevoraPathMoveRequest,
    AevoraSessionCreateRequest,
    AevoraSessionUpdateRequest,
    VoiceIdentityResponse,
    VoiceSynthesizeRequest,
)
from app.voice.services.aevora.core.constants import (  # noqa: F401
    AEVORA_NAME,
    AEVORA_SYSTEM_IDENTITY,
    DEFAULT_CARTESIA_VOICE_ID,
    DEFAULT_DEEPGRAM_VOICE_MODEL,
    DEFAULT_ELEVENLABS_VOICE_ID,
    DEFAULT_GROQ_TTS_MODEL,
    VOICE_LIVE_TICKET_PREFIX,
    VOICE_LIVE_TICKET_TTL_SECONDS,
    build_aevora_system_identity,
)
from app.voice.services.aevora.pipeline.tool_events import (  # noqa: F401
    _MAX_PARALLEL_AEVORA_READ_TOOLS,
    _aevora_tool_display_result,
    _aevora_tool_error_summary,
    _aevora_tool_request_summary,
    _execute_tool_batch,
    _execute_tool_with_events,
    _safe_aevora_display_url,
    _send_tool_event,
)
from app.voice.services.aevora.providers.live_adapters import (  # noqa: F401
    _build_gemini_live_setup,
    _build_openai_realtime_session_update,
    _gemini_ws_url,
    _normalize_gemini_live_model,
    _openai_ws_headers,
    _openai_ws_url,
)
from app.voice.services.aevora.providers.llm_stream import (  # noqa: F401
    _generate_pipeline_reply,
    _stream_pipeline_reply_sentences,
)
from app.voice.services.aevora.providers.provider_selection import (  # noqa: F401
    _authenticate_voice_live_ticket,
    _PipelineStageError,
    _safe_pipeline_error_detail,
    _select_voice_provider,
    _send_voice_error_and_close,
)
from app.voice.services.aevora.providers.stt_tts import (  # noqa: F401
    _groq_duplex_turn,
    _stream_hosted_tts_audio,
    _synthesize_pipeline_audio,
    _transcribe_pipeline_audio,
)
from app.voice.services.aevora.transport.audio_utils import (  # noqa: F401
    _parse_pcm_sample_rate,
    _pcm16_rms,
    _pcm16_to_wav,
    _PipelineVadBuffer,
    _wav_bytes_to_pcm16,
)
from app.voice.services.aevora_sessions import AevoraSessionStore  # noqa: F401
from app.voice.services.aevora_tools import execute_aevora_tool  # noqa: F401
from app.voice.services.hosted_streaming_stt import (
    HostedStreamingSttSession,
)  # noqa: F401

router = APIRouter(prefix="/voice/aevora", tags=["voice-aevora"])
router.include_router(_browser_router)
router.include_router(_sessions_router)
router.include_router(_workspace_router)
router.include_router(_voice_router)

# These names intentionally remain available for compatibility with callers
# and tests that patch the historical single-module Aevora route.
__all__ = [
    "AEVORA_NAME",
    "AEVORA_SYSTEM_IDENTITY",
    "AevoraBrowserApprovalDecisionRequest",
    "AevoraFileEditRequest",
    "AevoraFileWriteRequest",
    "AevoraFolderCreateRequest",
    "AevoraPathMoveRequest",
    "AevoraSessionCreateRequest",
    "AevoraSessionStore",
    "AevoraSessionUpdateRequest",
    "BUILTIN_LOCAL_STT_PROVIDER_ID",
    "BUILTIN_LOCAL_TTS_PROVIDER_ID",
    "CARTESIA_API_VERSION",
    "DEFAULT_CARTESIA_VOICE_ID",
    "DEFAULT_DEEPGRAM_VOICE_MODEL",
    "DEFAULT_ELEVENLABS_VOICE_ID",
    "DEFAULT_GROQ_TTS_MODEL",
    "HostedStreamingSttSession",
    "ProviderConfigsRepository",
    "ProviderSecretService",
    "SessionLocal",
    "VOICE_LIVE_TICKET_PREFIX",
    "VOICE_LIVE_TICKET_TTL_SECONDS",
    "VOICE_PROVIDER_DEFAULT_URLS",
    "VOICE_PROVIDER_TYPES",
    "VoiceIdentityResponse",
    "VoiceSynthesizeRequest",
    "_MAX_PARALLEL_AEVORA_READ_TOOLS",
    "_PipelineVadBuffer",
    "_PipelineStageError",
    "_authenticate_voice_live_ticket",
    "_aevora_tool_display_result",
    "_aevora_tool_error_summary",
    "_aevora_tool_request_summary",
    "_build_gemini_live_setup",
    "_build_openai_realtime_session_update",
    "_execute_tool_batch",
    "_execute_tool_with_events",
    "_gemini_ws_url",
    "_normalize_gemini_live_model",
    "_openai_ws_headers",
    "_openai_ws_url",
    "_parse_pcm_sample_rate",
    "_pcm16_rms",
    "_pcm16_to_wav",
    "_require_websocket_permissions",
    "_safe_aevora_display_url",
    "_safe_pipeline_error_detail",
    "_select_voice_provider",
    "_send_tool_event",
    "_send_voice_error_and_close",
    "_stream_hosted_tts_audio",
    "_stream_pipeline_reply_sentences",
    "_synthesize_pipeline_audio",
    "_transcribe_pipeline_audio",
    "_wav_bytes_to_pcm16",
    "aioredis",
    "build_aevora_system_identity",
    "copy_aevora_path",
    "create_aevora_folder",
    "create_aevora_session",
    "create_voice_live_ticket",
    "delete_aevora_file",
    "delete_aevora_session",
    "edit_aevora_file",
    "execute_aevora_tool",
    "get_db",
    "get_local_tts_engine",
    "get_offline_nemo_recognizer",
    "get_online_recognizer",
    "get_redis_client",
    "get_settings",
    "get_voice_identity",
    "httpx",
    "list_aevora_files",
    "list_aevora_sessions",
    "list_browser_approvals",
    "list_browser_sites",
    "list_builtin_local_stt_catalog",
    "list_builtin_local_tts_catalog",
    "list_local_stt_models",
    "list_local_tts_models",
    "pcm16_to_wav_bytes",
    "preview_aevora_file",
    "read_aevora_file",
    "read_aevora_file_raw",
    "rename_aevora_path",
    "resolve_browser_approval",
    "revoke_browser_site",
    "router",
    "save_aevora_file",
    "stream_local_tts",
    "synthesize_local_tts",
    "synthesize_voice_reply",
    "update_aevora_session",
    "upload_aevora_file",
    "websockets",
    "voice_live_websocket",
]
