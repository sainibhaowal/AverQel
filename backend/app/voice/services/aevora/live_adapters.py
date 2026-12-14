"""Native full-duplex WebSocket adapters for Gemini Live, OpenAI Realtime, and Groq."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from app.auth.dependencies import AuthContext
from app.deepspace.services.stt_service import transcribe_local_offline_stt
from app.voice.services.aevora.audio_utils import _parse_pcm_sample_rate, _pcm16_rms
from app.voice.services.aevora.constants import (
    AEVORA_SYSTEM_IDENTITY,
    DEFAULT_GROQ_TTS_MODEL,
)
from app.voice.services.aevora.stt_tts import _groq_duplex_turn
from app.voice.services.aevora.tool_events import _execute_tool_batch
from app.voice.services.aevora_tools import (
    gemini_tool_declarations,
    openai_tool_declarations,
)
from app.voice.services.pipeline_runtime import (
    NeuralVadSession,
    matches_aevora_wake_word,
)

logger = logging.getLogger(__name__)


class _NativeWakeWordGate:
    """Backend wake-word gate for Native Live sessions when wake_word is enabled."""

    def __init__(self, *, enabled: bool, custom_name: str = "") -> None:
        self.enabled = enabled
        self.custom_names = [custom_name] if custom_name else []
        self.window_until = 0.0
        self._last_keepalive = 0.0
        self._vad: NeuralVadSession | None = None

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self.window_until = 0.0
            if self._vad is not None:
                self._vad.reset()

    async def filter_pcm(
        self,
        pcm_bytes: bytes,
        websocket: WebSocket,
        *,
        emit_keepalive: bool = True,
    ) -> list[bytes]:
        if not self.enabled:
            return [pcm_bytes]
        now = time.monotonic()
        if now <= self.window_until:
            self.window_until = now + 14.0
            return [pcm_bytes]
        if self._vad is None:
            self._vad = NeuralVadSession(silence_ms=480, sensitivity="balanced")
        _, completed_utterance = self._vad.accept_pcm16(pcm_bytes)
        if completed_utterance:
            try:
                transcript = await asyncio.to_thread(
                    transcribe_local_offline_stt,
                    audio_pcm=completed_utterance,
                )
            except Exception:  # noqa: BLE001
                transcript = ""
            matched, _ = matches_aevora_wake_word(transcript or "", self.custom_names)
            if matched:
                self.window_until = time.monotonic() + 14.0
                await websocket.send_json({"type": "wake_triggered"})
                return [completed_utterance]
        if emit_keepalive and now - self._last_keepalive >= 2.0:
            self._last_keepalive = now
            return [b"\x00" * 2048]
        return []


def _gemini_ws_url(base_url: str, api_key: str) -> str:
    parsed = urlparse(base_url or "https://generativelanguage.googleapis.com/v1beta")
    scheme = "wss" if parsed.scheme in {"https", "wss", ""} else "ws"
    host = parsed.netloc or "generativelanguage.googleapis.com"
    return (
        f"{scheme}://{host}/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
        f"?key={api_key}"
    )


def _normalize_gemini_live_model(model_name: str | None) -> str:
    model = (model_name or "").strip() or "gemini-4-live"
    return model if model.startswith("models/") else f"models/{model}"


def _build_gemini_live_setup(
    *,
    model_name: str,
    voice_name: str,
    include_thinking_level: bool,
    non_blocking_tools: bool = False,
    system_instruction: str = AEVORA_SYSTEM_IDENTITY,
) -> dict[str, Any]:
    generation_config: dict[str, Any] = {
        "responseModalities": ["AUDIO"],
        "speechConfig": {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}
        },
    }
    if include_thinking_level:
        generation_config["thinkingConfig"] = {
            "thinkingLevel": "LOW",
            "includeThoughts": True,
        }
    return {
        "setup": {
            "model": model_name,
            "generationConfig": generation_config,
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "tools": gemini_tool_declarations(non_blocking=non_blocking_tools),
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
    }


def _openai_ws_url(base_url: str, model: str) -> str:
    parsed = urlparse(base_url or "https://api.openai.com/v1")
    scheme = "wss" if parsed.scheme in {"https", "wss", ""} else "ws"
    host = parsed.netloc or "api.openai.com"
    path = parsed.path.rstrip("/") or "/v1"
    return f"{scheme}://{host}{path}/realtime?model={model}"


def _build_openai_realtime_session_update(
    *, voice_name: str, system_instruction: str = AEVORA_SYSTEM_IDENTITY
) -> dict[str, Any]:
    """Build the GA Realtime session shape (the beta wire format is retired)."""
    return {
        "type": "session.update",
        "session": {
            "type": "realtime",
            "instructions": system_instruction,
            "output_modalities": ["audio"],
            "audio": {
                "input": {
                    "format": {"type": "audio/pcm", "rate": 16000},
                    "transcription": {"model": "whisper-1"},
                    "turn_detection": {"type": "server_vad"},
                },
                "output": {
                    "format": {"type": "audio/pcm", "rate": 24000},
                    "voice": voice_name,
                },
            },
            "tools": openai_tool_declarations(),
            "tool_choice": "auto",
        },
    }


def _openai_ws_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"}


async def _run_groq_live_websocket(
    *,
    websocket: WebSocket,
    api_key: str,
    base_url: str,
    configured_model: str,
    requested_voice: str,
    effective_system_instruction: str,
    wake_word_enabled: bool = False,
    wake_word_name: str = "",
) -> None:
    wake_gate = _NativeWakeWordGate(
        enabled=wake_word_enabled, custom_name=wake_word_name
    )
    groq_voice = (requested_voice or "troy").strip().lower()
    if groq_voice not in {"troy", "autumn", "diana", "hannah", "austin", "daniel"}:
        groq_voice = "troy"
    groq_chat_model = (
        configured_model
        if configured_model
        and "orpheus" not in configured_model.lower()
        and "whisper" not in configured_model.lower()
        else "llama-3.3-70b-versatile"
    )
    groq_tts_model = (
        configured_model
        if configured_model and "orpheus" in configured_model.lower()
        else DEFAULT_GROQ_TTS_MODEL
    )
    await websocket.send_json(
        {
            "type": "ready",
            "mode": "duplex",
            "provider": "groq",
            "voice": groq_voice,
        }
    )
    speech_buffer = bytearray()
    speech_active = False
    last_speech_at = 0.0
    groq_history: list[dict[str, str]] = []
    active_turn_task: asyncio.Task[None] | None = None

    async def _run_turn(pcm_data: bytes | None, text_data: str | None) -> None:
        try:
            user_text, assistant_text, pcm_out, sample_rate = await _groq_duplex_turn(
                api_key=api_key,
                base_url=base_url,
                chat_model=groq_chat_model,
                tts_model=groq_tts_model,
                voice_name=groq_voice,
                system_instruction=effective_system_instruction,
                history=groq_history,
                audio_pcm=pcm_data,
                text_input=text_data,
            )
            if user_text and pcm_data is not None:
                await websocket.send_json(
                    {"type": "input_transcript", "text": user_text}
                )
            if assistant_text:
                groq_history.extend(
                    [
                        {"role": "user", "content": user_text},
                        {"role": "assistant", "content": assistant_text},
                    ]
                )
                await websocket.send_json(
                    {"type": "output_transcript", "text": assistant_text}
                )
            if pcm_out:
                chunk_size = 16384
                for offset in range(0, len(pcm_out), chunk_size):
                    await websocket.send_json(
                        {
                            "type": "audio",
                            "data": base64.b64encode(
                                pcm_out[offset : offset + chunk_size]
                            ).decode("ascii"),
                            "sampleRate": sample_rate,
                        }
                    )
            if user_text or assistant_text:
                await websocket.send_json({"type": "turn_complete"})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            await websocket.send_json(
                {"type": "error", "message": f"Groq live turn failed: {exc}"}
            )

    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=0.25)
            except TimeoutError:
                if (
                    speech_active
                    and speech_buffer
                    and (time.monotonic() - last_speech_at) >= 0.75
                ):
                    pcm_utterance = bytes(speech_buffer)
                    speech_buffer.clear()
                    speech_active = False
                    if len(pcm_utterance) >= 12_800:  # >= 0.4s at 16kHz PCM16
                        active_turn_task = asyncio.create_task(
                            _run_turn(pcm_utterance, None)
                        )
                continue

            if message.get("type") == "websocket.disconnect":
                break
            pcm_bytes = message.get("bytes")
            if pcm_bytes:
                for chunk in await wake_gate.filter_pcm(
                    pcm_bytes, websocket, emit_keepalive=False
                ):
                    rms = _pcm16_rms(chunk)
                    if rms >= 550.0:
                        if active_turn_task and not active_turn_task.done():
                            active_turn_task.cancel()
                            await websocket.send_json({"type": "interrupted"})
                        speech_active = True
                        last_speech_at = time.monotonic()
                    if speech_active:
                        speech_buffer.extend(chunk)
                continue
            text_raw = message.get("text")
            if isinstance(text_raw, str) and text_raw.strip():
                parsed = json.loads(text_raw)
                if parsed.get("type") == "wake_word_config" and isinstance(
                    parsed.get("enabled"), bool
                ):
                    wake_gate.set_enabled(parsed["enabled"])
                    continue
                if parsed.get("type") == "text" and isinstance(parsed.get("text"), str):
                    if active_turn_task and not active_turn_task.done():
                        active_turn_task.cancel()
                    active_turn_task = asyncio.create_task(
                        _run_turn(None, parsed["text"])
                    )
    finally:
        if active_turn_task and not active_turn_task.done():
            active_turn_task.cancel()


async def _run_gemini_live_websocket(
    *,
    websocket: WebSocket,
    api_key: str,
    base_url: str,
    configured_model: str,
    requested_voice: str,
    effective_system_instruction: str,
    auth: AuthContext,
    settings: Any,
    session_id: uuid.UUID,
    tool_event_send_lock: asyncio.Lock,
    ws_connect: Any = None,
    wake_word_enabled: bool = False,
    wake_word_name: str = "",
) -> Any:
    wake_gate = _NativeWakeWordGate(
        enabled=wake_word_enabled, custom_name=wake_word_name
    )
    connect_fn = ws_connect or websockets.connect
    model_name = _normalize_gemini_live_model(configured_model)
    gemini_voice = requested_voice or "Aoede"
    lowered_model = model_name.lower()
    extended_thinking = "extended-thinking" in lowered_model
    include_thinking_level = extended_thinking

    async def _connect_gemini_with_setup(with_thinking: bool) -> Any:
        ws = await connect_fn(
            _gemini_ws_url(base_url, api_key),
            max_size=8_388_608,
            open_timeout=15,
        )
        await ws.send(
            json.dumps(
                _build_gemini_live_setup(
                    model_name=model_name,
                    voice_name=gemini_voice,
                    include_thinking_level=with_thinking,
                    non_blocking_tools=extended_thinking,
                    system_instruction=effective_system_instruction,
                )
            )
        )
        setup_deadline = asyncio.get_running_loop().time() + 12.0
        while asyncio.get_running_loop().time() < setup_deadline:
            raw_msg = await asyncio.wait_for(ws.recv(), timeout=12.0)
            parsed = json.loads(raw_msg) if isinstance(raw_msg, str | bytes) else {}
            if "setupComplete" in parsed:
                return ws
            error = parsed.get("error")
            if isinstance(error, dict):
                detail = error.get("message")
                await ws.close()
                raise RuntimeError(
                    detail
                    if isinstance(detail, str) and detail
                    else "Gemini Live rejected the session setup."
                )
        await ws.close()
        raise RuntimeError("Gemini Live did not confirm the session setup.")

    try:
        gemini_ws = await _connect_gemini_with_setup(include_thinking_level)
    except websockets.exceptions.ConnectionClosedError as exc:
        setup_error = str(exc).lower()
        if (
            include_thinking_level
            and "thinking level" in setup_error
            and "not supported" in setup_error
        ):
            logger.warning(
                "Gemini Live rejected thinkingLevel for model %s; retrying setup without it.",
                model_name,
            )
            gemini_ws = await _connect_gemini_with_setup(False)
        else:
            raise

    try:
        await websocket.send_json(
            {
                "type": "ready",
                "mode": "duplex",
                "provider": "gemini_live",
                "model": model_name.removeprefix("models/"),
                "voice": gemini_voice,
            }
        )

        async def _browser_to_gemini() -> str:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    return "disconnect"
                pcm_bytes = message.get("bytes")
                if pcm_bytes:
                    for chunk in await wake_gate.filter_pcm(pcm_bytes, websocket):
                        await gemini_ws.send(
                            json.dumps(
                                {
                                    "realtimeInput": {
                                        "audio": {
                                            "mimeType": "audio/pcm;rate=16000",
                                            "data": base64.b64encode(chunk).decode(
                                                "ascii"
                                            ),
                                        }
                                    }
                                }
                            )
                        )
                    continue
                text_frame = message.get("text")
                if text_frame:
                    try:
                        cmd = json.loads(text_frame)
                    except ValueError:
                        continue
                    if cmd.get("type") == "wake_word_config" and isinstance(
                        cmd.get("enabled"), bool
                    ):
                        wake_gate.set_enabled(cmd["enabled"])
                        continue
                    if cmd.get("type") == "stop":
                        return "stop"
                    if cmd.get("type") == "text" and isinstance(cmd.get("text"), str):
                        await gemini_ws.send(
                            json.dumps(
                                {
                                    "clientContent": {
                                        "turns": [
                                            {
                                                "role": "user",
                                                "parts": [{"text": cmd["text"]}],
                                            }
                                        ],
                                        "turnComplete": True,
                                    }
                                }
                            )
                        )

        async def _gemini_to_browser() -> None:
            try:
                async for raw_msg in gemini_ws:
                    try:
                        data = json.loads(raw_msg)
                    except ValueError:
                        continue
                    tool_call = data.get("toolCall")
                    if isinstance(tool_call, dict):
                        fn_calls = tool_call.get("functionCalls")
                        if isinstance(fn_calls, list) and fn_calls:
                            calls = [
                                {
                                    "id": str(call.get("id") or ""),
                                    "name": str(call.get("name") or ""),
                                    "args": (
                                        call.get("args")
                                        if isinstance(call.get("args"), dict)
                                        else {}
                                    ),
                                }
                                for call in fn_calls
                                if isinstance(call, dict)
                            ]
                            results = await _execute_tool_batch(
                                websocket=websocket,
                                calls=calls,
                                auth=auth,
                                settings=settings,
                                session_id=session_id,
                                event_send_lock=tool_event_send_lock,
                            )
                            responses: list[dict[str, Any]] = []
                            for call, result in zip(calls, results, strict=True):
                                responses.append(
                                    {
                                        "id": call["id"],
                                        "name": call["name"],
                                        "response": {
                                            "result": result,
                                            **(
                                                {"scheduling": "INTERRUPT"}
                                                if extended_thinking
                                                else {}
                                            ),
                                        },
                                    }
                                )
                            if responses:
                                await gemini_ws.send(
                                    json.dumps(
                                        {
                                            "toolResponse": {
                                                "functionResponses": responses
                                            }
                                        }
                                    )
                                )
                    interaction_status = str(
                        data.get("interactionStatus")
                        or data.get("interaction_status")
                        or ""
                    ).upper()
                    if extended_thinking and interaction_status in {
                        "IN_PROGRESS",
                        "IDLE",
                    }:
                        await websocket.send_json(
                            {"type": "interaction_status", "status": interaction_status}
                        )

                    server_content = data.get("serverContent")
                    if not isinstance(server_content, dict):
                        if extended_thinking and interaction_status == "IDLE":
                            await websocket.send_json({"type": "turn_complete"})
                        continue
                    if server_content.get("interrupted"):
                        await websocket.send_json({"type": "interrupted"})
                    in_tx = server_content.get("inputTranscription")
                    if isinstance(in_tx, dict) and isinstance(in_tx.get("text"), str):
                        await websocket.send_json(
                            {"type": "input_transcript", "text": in_tx["text"]}
                        )
                    out_tx = server_content.get("outputTranscription")
                    if isinstance(out_tx, dict) and isinstance(out_tx.get("text"), str):
                        await websocket.send_json(
                            {"type": "output_transcript", "text": out_tx["text"]}
                        )
                    model_turn = server_content.get("modelTurn")
                    if isinstance(model_turn, dict):
                        for part in model_turn.get("parts") or []:
                            if not isinstance(part, dict):
                                continue
                            if part.get("thought") is True and isinstance(
                                part.get("text"), str
                            ):
                                if part["text"]:
                                    await websocket.send_json(
                                        {"type": "thinking", "text": part["text"]}
                                    )
                                continue
                            inline = part.get("inlineData")
                            if isinstance(inline, dict) and isinstance(
                                inline.get("data"), str
                            ):
                                rate = _parse_pcm_sample_rate(
                                    inline.get("mimeType"), 24000
                                )
                                await websocket.send_json(
                                    {
                                        "type": "audio",
                                        "sampleRate": rate,
                                        "data": inline["data"],
                                    }
                                )
                    if extended_thinking and interaction_status == "IDLE":
                        await websocket.send_json({"type": "turn_complete"})
                    elif not extended_thinking and server_content.get("turnComplete"):
                        await websocket.send_json({"type": "turn_complete"})
            except websockets.exceptions.ConnectionClosed as close_exc:
                raise RuntimeError(
                    f"Gemini Live closed ({close_exc.code}): {close_exc.reason or 'connection ended'}"
                ) from close_exc
            raise RuntimeError(
                "Gemini Live closed its upstream connection unexpectedly."
            )

        browser_task = asyncio.create_task(_browser_to_gemini())
        upstream_task = asyncio.create_task(_gemini_to_browser())
        done, pending = await asyncio.wait(
            [browser_task, upstream_task], return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            if task.cancelled():
                continue
            task_exc = task.exception()
            if task_exc and not isinstance(task_exc, WebSocketDisconnect):
                raise task_exc
        if (
            browser_task in done
            and not browser_task.cancelled()
            and browser_task.exception() is None
            and browser_task.result() == "stop"
        ):
            await websocket.close(code=1000, reason="Aevora voice session stopped")
    finally:
        await gemini_ws.close()


async def _run_openai_live_websocket(
    *,
    websocket: WebSocket,
    api_key: str,
    base_url: str,
    configured_model: str,
    requested_voice: str,
    effective_system_instruction: str,
    auth: AuthContext,
    settings: Any,
    session_id: uuid.UUID,
    tool_event_send_lock: asyncio.Lock,
    ws_connect: Any = None,
    wake_word_enabled: bool = False,
    wake_word_name: str = "",
) -> None:
    wake_gate = _NativeWakeWordGate(
        enabled=wake_word_enabled, custom_name=wake_word_name
    )
    connect_fn = ws_connect or websockets.connect
    model_name = configured_model or "gpt-realtime"
    openai_voice = (requested_voice or "shimmer").strip().lower()
    if openai_voice not in {
        "alloy",
        "ash",
        "ballad",
        "coral",
        "echo",
        "sage",
        "shimmer",
        "verse",
        "marin",
        "cedar",
    }:
        openai_voice = "shimmer"
    openai_ws = await connect_fn(
        _openai_ws_url(base_url, model_name),
        additional_headers=_openai_ws_headers(api_key),
        max_size=8_388_608,
        open_timeout=15,
    )
    try:
        created_event = json.loads(
            await asyncio.wait_for(openai_ws.recv(), timeout=12.0)
        )
        if created_event.get("type") == "error":
            err_obj = created_event.get("error")
            err_msg = err_obj.get("message") if isinstance(err_obj, dict) else None
            raise RuntimeError(err_msg or "OpenAI Realtime could not create a session.")
        if created_event.get("type") != "session.created":
            raise RuntimeError("OpenAI Realtime did not send a session.created event.")
        await openai_ws.send(
            json.dumps(
                _build_openai_realtime_session_update(
                    voice_name=openai_voice,
                    system_instruction=effective_system_instruction,
                )
            )
        )
        updated_event = json.loads(
            await asyncio.wait_for(openai_ws.recv(), timeout=12.0)
        )
        if updated_event.get("type") == "error":
            err_obj = updated_event.get("error")
            err_msg = err_obj.get("message") if isinstance(err_obj, dict) else None
            raise RuntimeError(
                err_msg or "OpenAI Realtime rejected Aevora's session settings."
            )
        if updated_event.get("type") != "session.updated":
            raise RuntimeError(
                "OpenAI Realtime did not confirm Aevora's session settings."
            )
        pending_openai_tool_calls: list[dict[str, Any]] = []
        await websocket.send_json(
            {
                "type": "ready",
                "mode": "duplex",
                "provider": "openai_live",
                "voice": openai_voice,
            }
        )

        async def _browser_to_openai() -> str:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    return "disconnect"
                pcm_bytes = message.get("bytes")
                if pcm_bytes:
                    for chunk in await wake_gate.filter_pcm(pcm_bytes, websocket):
                        await openai_ws.send(
                            json.dumps(
                                {
                                    "type": "input_audio_buffer.append",
                                    "audio": base64.b64encode(chunk).decode("ascii"),
                                }
                            )
                        )
                    continue
                text_frame = message.get("text")
                if text_frame:
                    try:
                        cmd = json.loads(text_frame)
                    except ValueError:
                        continue
                    if cmd.get("type") == "wake_word_config" and isinstance(
                        cmd.get("enabled"), bool
                    ):
                        wake_gate.set_enabled(cmd["enabled"])
                        continue
                    if cmd.get("type") == "stop":
                        return "stop"
                    if cmd.get("type") == "text" and isinstance(cmd.get("text"), str):
                        await openai_ws.send(
                            json.dumps(
                                {
                                    "type": "conversation.item.create",
                                    "item": {
                                        "type": "message",
                                        "role": "user",
                                        "content": [
                                            {"type": "input_text", "text": cmd["text"]}
                                        ],
                                    },
                                }
                            )
                        )
                        await openai_ws.send(json.dumps({"type": "response.create"}))

        async def _openai_to_browser() -> None:
            async for raw_msg in openai_ws:
                try:
                    data = json.loads(raw_msg)
                except ValueError:
                    continue
                evt = data.get("type")
                if evt == "input_audio_buffer.speech_started":
                    await websocket.send_json({"type": "interrupted"})
                elif evt in {
                    "response.output_audio.delta",
                    "response.audio.delta",
                } and isinstance(data.get("delta"), str):
                    await websocket.send_json(
                        {"type": "audio", "sampleRate": 24000, "data": data["delta"]}
                    )
                elif evt in {"response.output_audio.done", "response.audio.done"}:
                    await websocket.send_json({"type": "turn_complete"})
                elif evt == "conversation.item.input_audio_transcription.completed":
                    tx = data.get("transcript")
                    if isinstance(tx, str) and tx.strip():
                        await websocket.send_json(
                            {"type": "input_transcript", "text": tx.strip()}
                        )
                elif evt in {
                    "response.output_audio_transcript.delta",
                    "response.audio_transcript.delta",
                } and isinstance(data.get("delta"), str):
                    await websocket.send_json(
                        {"type": "output_transcript", "text": data["delta"]}
                    )
                elif evt == "response.function_call_arguments.done":
                    call_id = str(data.get("call_id") or "")
                    call_name = str(data.get("name") or "")
                    raw_args = data.get("arguments")
                    parsed_args: dict[str, Any] = {}
                    if isinstance(raw_args, str) and raw_args.strip():
                        try:
                            loaded = json.loads(raw_args)
                            if isinstance(loaded, dict):
                                parsed_args = loaded
                        except ValueError:
                            parsed_args = {}
                    pending_openai_tool_calls.append(
                        {
                            "id": call_id,
                            "name": call_name,
                            "args": parsed_args,
                        }
                    )
                elif evt == "response.done":
                    response = data.get("response")
                    response_status = (
                        response.get("status") if isinstance(response, dict) else None
                    )
                    calls = pending_openai_tool_calls[:]
                    pending_openai_tool_calls.clear()
                    if response_status != "completed" or not calls:
                        continue
                    results = await _execute_tool_batch(
                        websocket=websocket,
                        calls=calls,
                        auth=auth,
                        settings=settings,
                        session_id=session_id,
                        event_send_lock=tool_event_send_lock,
                    )
                    for call, result in zip(calls, results, strict=True):
                        await openai_ws.send(
                            json.dumps(
                                {
                                    "type": "conversation.item.create",
                                    "item": {
                                        "type": "function_call_output",
                                        "call_id": call["id"],
                                        "output": json.dumps(result),
                                    },
                                }
                            )
                        )
                    await openai_ws.send(json.dumps({"type": "response.create"}))
                elif evt == "error":
                    err = data.get("error") or {}
                    msg = (
                        err.get("message")
                        if isinstance(err, dict) and isinstance(err.get("message"), str)
                        else "OpenAI Realtime error."
                    )
                    await websocket.send_json({"type": "error", "message": msg})
            raise RuntimeError(
                "OpenAI Realtime closed its upstream connection unexpectedly."
            )

        browser_task = asyncio.create_task(_browser_to_openai())
        upstream_task = asyncio.create_task(_openai_to_browser())
        done, pending = await asyncio.wait(
            [browser_task, upstream_task], return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            if task.cancelled():
                continue
            task_exc = task.exception()
            if task_exc and not isinstance(task_exc, WebSocketDisconnect):
                raise task_exc
        if (
            browser_task in done
            and not browser_task.cancelled()
            and browser_task.exception() is None
            and browser_task.result() == "stop"
        ):
            await websocket.close(code=1000, reason="Aevora voice session stopped")
    finally:
        await openai_ws.close()
