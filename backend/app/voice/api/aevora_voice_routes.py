"""Aevora live voice ticket, local model catalogs, synthesis, and WebSocket routes."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import secrets
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Response, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.errors import ApiError
from app.deepspace.api.chats import _require_websocket_permissions
from app.deepspace.services.stt_service import (
    BUILTIN_LOCAL_STT_PROVIDER_ID,
    list_local_stt_models,
)
from app.deepspace.services.tts_service import (
    BUILTIN_LOCAL_TTS_PROVIDER_ID,
    list_local_tts_models,
    pcm16_to_wav_bytes,
    synthesize_local_tts,
)
from app.platform.database.session import get_db
from app.providers.services.voice_api_provider import (
    CARTESIA_API_VERSION,
    VOICE_PROVIDER_DEFAULT_URLS,
)
from app.voice.schemas.aevora import VoiceSynthesizeRequest
from app.voice.services.aevora.audio_utils import _parse_pcm_sample_rate, _pcm16_to_wav
from app.voice.services.aevora.constants import (
    DEFAULT_CARTESIA_VOICE_ID,
    DEFAULT_DEEPGRAM_VOICE_MODEL,
    DEFAULT_ELEVENLABS_VOICE_ID,
    DEFAULT_GROQ_TTS_MODEL,
    VOICE_LIVE_TICKET_PREFIX,
    VOICE_LIVE_TICKET_TTL_SECONDS,
    build_aevora_system_identity,
)
from app.voice.services.aevora.live_adapters import (
    _run_gemini_live_websocket,
    _run_groq_live_websocket,
    _run_openai_live_websocket,
)
from app.voice.services.aevora.pipeline_ws import _run_pipeline_websocket
from app.voice.services.aevora.provider_selection import (
    _PipelineStageError,
    _safe_pipeline_error_detail,
    _send_voice_error_and_close,
)
from app.voice.services.aevora.webrtc_transport import (
    WebRtcOfferRequest,
    get_webrtc_registry,
    is_webrtc_available,
    negotiate_webrtc_offer,
)

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get(
    "/webrtc/capabilities",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_webrtc_capabilities() -> dict[str, Any]:
    """Report whether native WebRTC audio transport is available, or WebSocket PCM fallback."""
    available = is_webrtc_available()
    return {
        "webrtc_available": available,
        "transport": "webrtc" if available else "websocket_pcm",
    }


@router.post(
    "/webrtc/offer",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def create_webrtc_offer(
    payload: WebRtcOfferRequest,
    _: AuthContext = Depends(get_auth_context),
) -> dict[str, str]:
    """Negotiate a native WebRTC audio + DataChannel peer connection for Aevora."""
    if not is_webrtc_available():
        raise ApiError(
            code="VOICE_PROVIDER_UNSUPPORTED",
            message="Native WebRTC is unavailable in this runtime; use WebSocket PCM fallback.",
            status_code=501,
        )
    return await negotiate_webrtc_offer(sdp=payload.sdp, sdp_type=payload.type)


@router.delete(
    "/webrtc/{peer_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def close_webrtc_peer(
    peer_id: str,
    _: AuthContext = Depends(get_auth_context),
) -> dict[str, bool]:
    await get_webrtc_registry().remove(peer_id)
    return {"closed": True}


@router.post("/ticket")
def create_voice_live_ticket(
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, int | str]:
    """Issue a short-lived single-use ticket for browser live voice WebSocket auth."""
    from app.voice.api import aevora as aevora_api

    _require_websocket_permissions(auth)
    ticket = secrets.token_urlsafe(32)
    aevora_api.get_redis_client().setex(
        f"{VOICE_LIVE_TICKET_PREFIX}{ticket}",
        VOICE_LIVE_TICKET_TTL_SECONDS,
        json.dumps(
            {
                "user_id": str(auth.user_id),
                "tenant_id": str(auth.tenant_id),
                "roles": sorted(auth.roles),
                "permissions": sorted(auth.permissions),
                "token_id": auth.token_id,
            },
            separators=(",", ":"),
        ),
    )
    return {"ticket": ticket, "expires_in_seconds": VOICE_LIVE_TICKET_TTL_SECONDS}


@router.get(
    "/local-stt",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_builtin_local_stt_catalog() -> dict[str, Any]:
    """List installed streaming CPU ONNX STT models under backend/models/stt."""
    specs = list_local_stt_models()
    return {
        "provider_id": BUILTIN_LOCAL_STT_PROVIDER_ID,
        "provider_type": "local_stt",
        "display_name": "Built-in CPU STT (Streaming ONNX)",
        "models": [
            {
                "model_name": spec.model_id,
                "display_name": spec.display_name,
            }
            for spec in specs
        ],
    }


@router.get(
    "/local-tts",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_builtin_local_tts_catalog() -> dict[str, Any]:
    """List installed CPU ONNX TTS models (Kokoro, Piper, Supertonic) under backend/models/tts."""
    specs = list_local_tts_models()
    return {
        "provider_id": BUILTIN_LOCAL_TTS_PROVIDER_ID,
        "provider_type": "local_tts",
        "display_name": "Built-in CPU TTS (Local ONNX)",
        "models": [
            {
                "model_name": spec.model_id,
                "display_name": spec.display_name,
                "engine": spec.engine,
                "voices": list(spec.voices),
            }
            for spec in specs
        ],
    }


@router.post(
    "/synthesize",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def synthesize_voice_reply(
    payload: VoiceSynthesizeRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    """Synthesize a DeepSpace reply into audio using a Voice API or built-in CPU TTS."""
    from app.voice.api import aevora as aevora_api

    if payload.provider_id == BUILTIN_LOCAL_TTS_PROVIDER_ID:
        pcm_out, sample_rate = synthesize_local_tts(
            text=payload.text.strip(),
            model_id=payload.model,
            voice_name=payload.voice_name,
        )
        wav_bytes = pcm16_to_wav_bytes(pcm_out, sample_rate)
        return Response(content=wav_bytes, media_type="audio/wav")

    try:
        provider_id = (
            uuid.UUID(str(payload.provider_id))
            if payload.provider_id is not None
            else None
        )
    except ValueError as exc:
        raise ApiError(
            code="VOICE_PROVIDER_INVALID",
            message="The selected voice provider is invalid.",
            status_code=422,
        ) from exc

    provider = aevora_api._select_voice_provider(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_id=provider_id,
    )
    api_key = aevora_api.ProviderSecretService(db).get_secret_value(
        tenant_id=auth.tenant_id,
        provider_config_id=provider.id,
        secret_type="api_key",
    )
    if not api_key and provider.provider_type not in {"lmstudio", "ollama"}:
        raise ApiError(
            code="VOICE_PROVIDER_AUTH_MISSING",
            message="The selected Voice API provider is missing an API key.",
            status_code=400,
        )

    base_url = (
        provider.api_base_url
        or VOICE_PROVIDER_DEFAULT_URLS.get(provider.provider_type, "")
    ).rstrip("/")
    configured_model = (payload.model or "").strip() or str(
        dict(provider.metadata_json or {}).get("default_voice_model") or ""
    ).strip()
    text = payload.text.strip()

    try:
        with httpx.Client(timeout=min(max(provider.timeout_seconds, 10), 45)) as client:
            if provider.provider_type == "cartesia":
                metadata = dict(provider.metadata_json or {})
                candidate_voice = str(payload.voice_name or "").strip()
                try:
                    if candidate_voice:
                        uuid.UUID(candidate_voice)
                    else:
                        candidate_voice = ""
                except ValueError:
                    candidate_voice = ""
                cartesia_voice_id = (
                    candidate_voice
                    or str(metadata.get("default_voice_id") or "").strip()
                    or DEFAULT_CARTESIA_VOICE_ID
                )
                resp = client.post(
                    f"{base_url}/tts/bytes",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Cartesia-Version": CARTESIA_API_VERSION,
                        "Content-Type": "application/json",
                    },
                    json={
                        "model_id": configured_model or "sonic-3",
                        "transcript": text,
                        "voice": {"mode": "id", "id": cartesia_voice_id},
                        "output_format": {
                            "container": "wav",
                            "encoding": "pcm_s16le",
                            "sample_rate": 24000,
                        },
                    },
                )
                resp.raise_for_status()
                return Response(content=resp.content, media_type="audio/wav")

            if provider.provider_type in {"lmstudio", "ollama"}:
                local_base = base_url.rstrip("/")
                speech_url = (
                    f"{local_base}/audio/speech"
                    if local_base.endswith("/v1")
                    else f"{local_base}/v1/audio/speech"
                )
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                resp = client.post(
                    speech_url,
                    headers=headers,
                    json={
                        "model": configured_model
                        or provider.default_chat_model
                        or "tts-1",
                        "voice": (payload.voice_name or "alloy").strip() or "alloy",
                        "input": text,
                        "response_format": "mp3",
                    },
                )
                resp.raise_for_status()
                media_type = (
                    resp.headers.get("content-type", "audio/mpeg").split(";")[0].strip()
                )
                return Response(
                    content=resp.content, media_type=media_type or "audio/mpeg"
                )

            if provider.provider_type == "elevenlabs":
                metadata = dict(provider.metadata_json or {})
                raw_voice = str(payload.voice_name or "").strip()
                if raw_voice in {
                    "Aoede",
                    "Kore",
                    "Leda",
                    "Zephyr",
                    "Puck",
                    "Charon",
                    "Fenrir",
                    "Orus",
                    "alloy",
                    "ash",
                    "ballad",
                    "coral",
                    "echo",
                    "fable",
                    "nova",
                    "onyx",
                    "sage",
                    "shimmer",
                    "verse",
                    "marin",
                    "cedar",
                }:
                    raw_voice = ""
                eleven_voice_id = (
                    raw_voice
                    or str(metadata.get("default_voice_id") or "").strip()
                    or DEFAULT_ELEVENLABS_VOICE_ID
                )
                eleven_base = base_url.rstrip("/")
                tts_url = (
                    f"{eleven_base}/text-to-speech/{eleven_voice_id}"
                    if eleven_base.endswith("/v1")
                    else f"{eleven_base}/v1/text-to-speech/{eleven_voice_id}"
                )
                resp = client.post(
                    tts_url,
                    headers={
                        "xi-api-key": api_key or "",
                        "Accept": "audio/mpeg",
                        "Content-Type": "application/json",
                    },
                    json={
                        "text": text,
                        "model_id": configured_model or "eleven_multilingual_v2",
                    },
                )
                resp.raise_for_status()
                return Response(content=resp.content, media_type="audio/mpeg")

            if provider.provider_type == "deepgram":
                metadata = dict(provider.metadata_json or {})
                candidate_voice = str(payload.voice_name or "").strip()
                deepgram_model = (
                    candidate_voice
                    if candidate_voice.startswith("aura-")
                    else (
                        configured_model
                        if configured_model.startswith("aura-")
                        else str(metadata.get("default_voice_id") or "").strip()
                        or DEFAULT_DEEPGRAM_VOICE_MODEL
                    )
                )
                dg_base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["deepgram"]).rstrip(
                    "/"
                )
                speak_url = (
                    f"{dg_base}/speak"
                    if dg_base.endswith("/v1")
                    else f"{dg_base}/v1/speak"
                )
                resp = client.post(
                    speak_url,
                    params={"model": deepgram_model},
                    headers={
                        "Authorization": f"Token {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"text": text},
                )
                resp.raise_for_status()
                media_type = (
                    resp.headers.get("content-type", "audio/mpeg").split(";")[0].strip()
                )
                return Response(
                    content=resp.content, media_type=media_type or "audio/mpeg"
                )

            if provider.provider_type == "groq":
                groq_base = (base_url or "https://api.groq.com/openai/v1").rstrip("/")
                speech_url = (
                    f"{groq_base}/audio/speech"
                    if groq_base.endswith("/v1")
                    else f"{groq_base}/openai/v1/audio/speech"
                )
                groq_voice = (payload.voice_name or "troy").strip().lower()
                if groq_voice not in {
                    "troy",
                    "autumn",
                    "diana",
                    "hannah",
                    "austin",
                    "daniel",
                }:
                    groq_voice = "troy"
                resp = client.post(
                    speech_url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": configured_model or DEFAULT_GROQ_TTS_MODEL,
                        "voice": groq_voice,
                        "input": text[:4000],
                        "response_format": "wav",
                    },
                )
                resp.raise_for_status()
                return Response(content=resp.content, media_type="audio/wav")

            if provider.provider_type == "openai_live":
                tts_model = (
                    configured_model
                    if configured_model in {"tts-1", "tts-1-hd", "gpt-4o-mini-tts"}
                    else "gpt-4o-mini-tts"
                )
                openai_voice = (payload.voice_name or "shimmer").strip().lower()
                if openai_voice not in {
                    "alloy",
                    "ash",
                    "ballad",
                    "coral",
                    "echo",
                    "fable",
                    "nova",
                    "onyx",
                    "sage",
                    "shimmer",
                    "verse",
                    "marin",
                    "cedar",
                }:
                    openai_voice = "shimmer"
                resp = client.post(
                    f"{base_url}/audio/speech",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": tts_model,
                        "voice": openai_voice,
                        "input": text,
                        "response_format": "mp3",
                    },
                )
                resp.raise_for_status()
                return Response(content=resp.content, media_type="audio/mpeg")

            if provider.provider_type == "gemini_live":
                tts_model = "gemini-2.5-flash-preview-tts"
                gemini_voice = (payload.voice_name or "Aoede").strip() or "Aoede"
                resp = client.post(
                    f"{base_url}/models/{tts_model}:generateContent",
                    params={"key": api_key},
                    json={
                        "contents": [{"parts": [{"text": text}]}],
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "speechConfig": {
                                "voiceConfig": {
                                    "prebuiltVoiceConfig": {"voiceName": gemini_voice}
                                }
                            },
                        },
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                parts = (
                    data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                )
                inline = next(
                    (
                        part.get("inlineData")
                        for part in parts
                        if isinstance(part, dict) and part.get("inlineData")
                    ),
                    None,
                )
                if not inline or not inline.get("data"):
                    raise ApiError(
                        code="VOICE_SYNTHESIS_EMPTY",
                        message="Gemini returned no audio payload.",
                        status_code=502,
                    )
                audio_bytes = base64.b64decode(inline["data"])
                mime = str(inline.get("mimeType") or "audio/L16;rate=24000")
                if "l16" in mime.lower() or "pcm" in mime.lower():
                    rate = _parse_pcm_sample_rate(mime, 24000)
                    return Response(
                        content=_pcm16_to_wav(audio_bytes, rate), media_type="audio/wav"
                    )
                return Response(content=audio_bytes, media_type=mime)

    except ApiError:
        raise
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Voice synthesis HTTP error (%s): %s",
            provider.provider_type,
            exc.response.status_code,
        )
        raise ApiError(
            code="VOICE_SYNTHESIS_FAILED",
            message=f"Voice API returned HTTP {exc.response.status_code}.",
            status_code=502,
        ) from exc
    except httpx.HTTPError as exc:
        logger.warning(
            "Voice synthesis network error (%s): %s",
            provider.provider_type,
            type(exc).__name__,
        )
        raise ApiError(
            code="VOICE_SYNTHESIS_UNREACHABLE",
            message="Could not reach the configured Voice API provider.",
            status_code=502,
        ) from exc

    raise ApiError(
        code="VOICE_PROVIDER_UNSUPPORTED",
        message=f"Unsupported voice provider type: {provider.provider_type}",
        status_code=400,
    )


@router.websocket("/live")
async def voice_live_websocket(websocket: WebSocket) -> None:
    """Relay native full-duplex voice or a configured STT-LLM-TTS pipeline."""
    from app.voice.api import aevora as aevora_api

    await websocket.accept()
    settings = aevora_api.get_settings()
    redis_client = aevora_api.aioredis.from_url(  # type: ignore[no-untyped-call]
        settings.redis_url, decode_responses=True
    )
    voice_mode = "native"

    try:
        ticket = str(websocket.query_params.get("ticket") or "").strip()
        auth = await aevora_api._authenticate_voice_live_ticket(ticket, redis_client)
        aevora_api._require_websocket_permissions(auth)

        raw_provider_id = str(websocket.query_params.get("provider_id") or "").strip()
        provider_uuid = uuid.UUID(raw_provider_id) if raw_provider_id else None
        requested_voice = str(websocket.query_params.get("voice_name") or "").strip()
        requested_assistant_name = str(
            websocket.query_params.get("assistant_name") or ""
        ).strip()
        requested_model = str(websocket.query_params.get("model") or "").strip()
        voice_mode = str(websocket.query_params.get("mode") or "native").strip().lower()
        stt_provider_id = str(
            websocket.query_params.get("stt_provider_id") or ""
        ).strip()
        stt_model = str(websocket.query_params.get("stt_model") or "").strip()
        llm_provider_id = str(
            websocket.query_params.get("llm_provider_id") or ""
        ).strip()
        llm_model = str(websocket.query_params.get("llm_model") or "").strip()
        tts_provider_id = str(
            websocket.query_params.get("tts_provider_id") or ""
        ).strip()
        tts_model = str(websocket.query_params.get("tts_model") or "").strip()
        backup_stt_provider_id = str(
            websocket.query_params.get("backup_stt_provider_id") or ""
        ).strip()
        backup_stt_model = str(
            websocket.query_params.get("backup_stt_model") or ""
        ).strip()
        backup_llm_provider_id = str(
            websocket.query_params.get("backup_llm_provider_id") or ""
        ).strip()
        backup_llm_model = str(
            websocket.query_params.get("backup_llm_model") or ""
        ).strip()
        backup_tts_provider_id = str(
            websocket.query_params.get("backup_tts_provider_id") or ""
        ).strip()
        backup_tts_model = str(
            websocket.query_params.get("backup_tts_model") or ""
        ).strip()
        try:
            turn_pause_ms = max(
                250,
                min(1800, int(websocket.query_params.get("turn_pause_ms") or "650")),
            )
        except ValueError:
            turn_pause_ms = 650
        raw_barge_in = (
            str(websocket.query_params.get("barge_in_sensitivity") or "balanced")
            .strip()
            .lower()
        )
        barge_in_sensitivity = (
            raw_barge_in if raw_barge_in in {"high", "balanced", "low"} else "balanced"
        )
        raw_session_id = str(websocket.query_params.get("session_id") or "").strip()
        wake_word_enabled = (
            str(websocket.query_params.get("wake_word") or "").strip().lower() == "true"
        )
        wake_word_name = str(websocket.query_params.get("wake_name") or "").strip()[:64]
        try:
            session_id = uuid.UUID(raw_session_id) if raw_session_id else uuid.uuid4()
        except ValueError:
            session_id = uuid.uuid4()

        session_context_prompt = ""
        active_persona_prompt = ""
        pipeline_bundle: dict[str, Any] | None = None
        with aevora_api.SessionLocal() as db:
            session_store = aevora_api.AevoraSessionStore(
                db, settings, tenant_id=auth.tenant_id, user_id=auth.user_id
            )
            session_context_prompt = await session_store.build_voice_context_prompt(
                session_id
            )
            from app.workspace.services.service import format_active_persona_instruction

            active_persona_prompt = format_active_persona_instruction(
                db, auth.tenant_id, auth.user_id, mode="aevora"
            )

            if voice_mode == "pipeline":
                repo = aevora_api.ProviderConfigsRepository(db)
                secrets_svc = aevora_api.ProviderSecretService(db)

                def _resolve_stage(
                    pid: str,
                    builtin_id: str | None = None,
                    builtin_type: str | None = None,
                    *,
                    stage: str,
                    required: bool = False,
                ) -> tuple[Any | None, str | None]:
                    if not pid:
                        if required:
                            raise ApiError(
                                code="VOICE_PROVIDER_UNCONFIGURED",
                                message=f"Select a provider for the Pipeline {stage} stage.",
                                status_code=400,
                            )
                        return None, None
                    if builtin_id and pid == builtin_id:
                        return (
                            SimpleNamespace(
                                id=builtin_id,
                                provider_type=builtin_type or "",
                                api_base_url="",
                                metadata_json={},
                            ),
                            None,
                        )
                    try:
                        provider_config_id = uuid.UUID(pid)
                    except ValueError as exc:
                        if not required:
                            return None, None
                        raise ApiError(
                            code="VOICE_PROVIDER_NOT_FOUND",
                            message=f"The selected Pipeline {stage} provider is invalid. Select it again in Aevora settings.",
                            status_code=400,
                        ) from exc
                    cfg = repo.get_accessible_by_id(
                        tenant_id=auth.tenant_id,
                        provider_config_id=provider_config_id,
                        owner_user_id=auth.user_id,
                    )
                    if not cfg or not getattr(cfg, "enabled", True):
                        if required:
                            raise ApiError(
                                code="VOICE_PROVIDER_NOT_FOUND",
                                message=f"The selected Pipeline {stage} provider is unavailable or disabled. Re-select an enabled provider in Aevora settings.",
                                status_code=400,
                            )
                        return None, None
                    key = secrets_svc.get_secret_value(
                        tenant_id=auth.tenant_id,
                        provider_config_id=cfg.id,
                        secret_type="api_key",
                    )
                    if (
                        required
                        and getattr(cfg, "auth_mode", "api_key") == "api_key"
                        and not key
                    ):
                        raise ApiError(
                            code="VOICE_PROVIDER_AUTH_MISSING",
                            message=f"The selected Pipeline {stage} provider has no API key. Add or reconnect its credential in Settings → Providers, then try again.",
                            status_code=400,
                        )
                    return cfg, key

                stt_cfg, stt_key = _resolve_stage(
                    stt_provider_id,
                    BUILTIN_LOCAL_STT_PROVIDER_ID,
                    "local_stt",
                    stage="STT",
                    required=True,
                )
                llm_cfg, llm_key = _resolve_stage(
                    llm_provider_id, stage="LLM", required=True
                )
                tts_cfg, tts_key = _resolve_stage(
                    tts_provider_id,
                    BUILTIN_LOCAL_TTS_PROVIDER_ID,
                    "local_tts",
                    stage="TTS",
                    required=True,
                )
                backup_stt_cfg, backup_stt_key = _resolve_stage(
                    backup_stt_provider_id,
                    BUILTIN_LOCAL_STT_PROVIDER_ID,
                    "local_stt",
                    stage="backup STT",
                )
                backup_llm_cfg, backup_llm_key = _resolve_stage(
                    backup_llm_provider_id, stage="backup LLM"
                )
                backup_tts_cfg, backup_tts_key = _resolve_stage(
                    backup_tts_provider_id,
                    BUILTIN_LOCAL_TTS_PROVIDER_ID,
                    "local_tts",
                    stage="backup TTS",
                )
                if not stt_cfg or not llm_cfg or not tts_cfg:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "message": "Select STT, LLM Brain, and TTS providers for Pipeline mode.",
                        }
                    )
                    await websocket.close(code=1008)
                    return
                pipeline_bundle = {
                    "stt_cfg": stt_cfg,
                    "stt_key": stt_key,
                    "llm_cfg": llm_cfg,
                    "llm_key": llm_key,
                    "tts_cfg": tts_cfg,
                    "tts_key": tts_key,
                    "backup_stt_cfg": backup_stt_cfg,
                    "backup_stt_key": backup_stt_key,
                    "backup_llm_cfg": backup_llm_cfg,
                    "backup_llm_key": backup_llm_key,
                    "backup_tts_cfg": backup_tts_cfg,
                    "backup_tts_key": backup_tts_key,
                }
                provider = tts_cfg
                api_key = pipeline_bundle["tts_key"]
                provider_type = "pipeline"
                base_url = ""
                configured_model = ""
            else:
                provider = aevora_api._select_voice_provider(
                    db,
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    provider_id=provider_uuid,
                )
                api_key = aevora_api.ProviderSecretService(db).get_secret_value(
                    tenant_id=auth.tenant_id,
                    provider_config_id=provider.id,
                    secret_type="api_key",
                )
                provider_type = provider.provider_type
                base_url = (
                    provider.api_base_url
                    or VOICE_PROVIDER_DEFAULT_URLS.get(provider_type, "")
                ).rstrip("/")
                configured_model = (
                    requested_model
                    or str(
                        dict(provider.metadata_json or {}).get("default_voice_model")
                        or ""
                    ).strip()
                )
        effective_system_instruction = (
            f"{build_aevora_system_identity(requested_assistant_name)}"
            f"{active_persona_prompt}{session_context_prompt}"
        )

        if pipeline_bundle is not None:
            await _run_pipeline_websocket(
                websocket=websocket,
                pipeline_bundle=pipeline_bundle,
                stt_model=stt_model,
                llm_model=llm_model,
                tts_model=tts_model,
                backup_stt_model=backup_stt_model,
                backup_llm_model=backup_llm_model,
                backup_tts_model=backup_tts_model,
                requested_voice=requested_voice,
                turn_pause_ms=turn_pause_ms,
                barge_in_sensitivity=barge_in_sensitivity,
                wake_word_enabled=wake_word_enabled,
                wake_word_name=wake_word_name,
                effective_system_instruction=effective_system_instruction,
                auth=auth,
                settings=settings,
                session_id=session_id,
                get_online_recognizer_fn=aevora_api.get_online_recognizer,
                get_offline_nemo_recognizer_fn=aevora_api.get_offline_nemo_recognizer,
                get_local_tts_engine_fn=aevora_api.get_local_tts_engine,
                stream_local_tts_fn=aevora_api.stream_local_tts,
                transcribe_fn=aevora_api._transcribe_pipeline_audio,
                stream_llm_fn=aevora_api._stream_pipeline_reply_sentences,
                stream_tts_fn=aevora_api._stream_hosted_tts_audio,
                hosted_stt_session_cls=aevora_api.HostedStreamingSttSession,
            )
            return

        if not api_key and provider.provider_type not in {"lmstudio", "ollama"}:
            await websocket.send_json(
                {
                    "type": "error",
                    "message": "Selected Voice API provider is missing an API key.",
                }
            )
            await websocket.close(code=1008)
            return

        if provider_type not in {"gemini_live", "openai_live", "groq"}:
            await websocket.send_json(
                {
                    "type": "error",
                    "message": f"{provider_type} does not expose a bidirectional live WebSocket.",
                }
            )
            await websocket.close(code=1008)
            return

        tool_event_send_lock = asyncio.Lock()

        if provider_type == "groq":
            await _run_groq_live_websocket(
                websocket=websocket,
                api_key=api_key,
                base_url=base_url,
                configured_model=configured_model,
                requested_voice=requested_voice,
                effective_system_instruction=effective_system_instruction,
                wake_word_enabled=wake_word_enabled,
                wake_word_name=wake_word_name,
            )
            return

        if provider_type == "gemini_live":
            await _run_gemini_live_websocket(
                websocket=websocket,
                api_key=api_key,
                base_url=base_url,
                configured_model=configured_model,
                requested_voice=requested_voice,
                effective_system_instruction=effective_system_instruction,
                auth=auth,
                settings=settings,
                session_id=session_id,
                tool_event_send_lock=tool_event_send_lock,
                ws_connect=aevora_api.websockets.connect,
                wake_word_enabled=wake_word_enabled,
                wake_word_name=wake_word_name,
            )
            return

        if provider_type == "openai_live":
            await _run_openai_live_websocket(
                websocket=websocket,
                api_key=api_key,
                base_url=base_url,
                configured_model=configured_model,
                requested_voice=requested_voice,
                effective_system_instruction=effective_system_instruction,
                auth=auth,
                settings=settings,
                session_id=session_id,
                tool_event_send_lock=tool_event_send_lock,
                ws_connect=aevora_api.websockets.connect,
                wake_word_enabled=wake_word_enabled,
                wake_word_name=wake_word_name,
            )

    except WebSocketDisconnect:
        pass
    except ApiError as exc:
        await _send_voice_error_and_close(
            websocket,
            message=exc.message,
            code=1008,
            reason="Aevora voice request rejected",
            stage="configuration" if voice_mode == "pipeline" else None,
        )
    except _PipelineStageError as exc:
        logger.warning(
            "Aevora Pipeline %s processing failed for provider %s: %s",
            exc.stage,
            exc.provider,
            str(exc),
        )
        await _send_voice_error_and_close(
            websocket,
            message=f"Pipeline {exc.stage.upper()} failed: {str(exc)}",
            code=1011,
            reason="Aevora voice stream failed",
            stage=exc.stage,
        )
    except Exception as exc:  # noqa: BLE001
        error_detail = (
            _safe_pipeline_error_detail(exc) if voice_mode == "pipeline" else str(exc)
        )
        if voice_mode == "pipeline":
            logger.warning("Live voice Pipeline connection failed: %s", error_detail)
        else:
            logger.warning("Live voice WebSocket error: %s", exc, exc_info=True)
        await _send_voice_error_and_close(
            websocket,
            message=(
                f"Pipeline connection failed: {error_detail}"
                if voice_mode == "pipeline"
                else (str(exc) or "Live voice error.")
            ),
            code=1011,
            reason="Aevora voice stream failed",
            stage="connection" if voice_mode == "pipeline" else None,
        )
    finally:
        await redis_client.aclose()
