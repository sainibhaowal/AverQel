"""Pipeline WebSocket session runner (VAD -> STT -> LLM + Tools -> TTS) for Aevora."""

from __future__ import annotations

import asyncio
import base64
import inspect
import re
import time
import uuid
from typing import Any

from fastapi import WebSocket

from app.auth.dependencies import AuthContext
from app.deepspace.services.voice.stt_service import (
    StreamingSttSession,
    get_offline_nemo_recognizer,
    get_online_recognizer,
)
from app.deepspace.services.voice.tts_service import get_local_tts_engine, stream_local_tts
from app.voice.services.aevora.providers.llm_stream import _stream_pipeline_reply_sentences
from app.voice.services.aevora.providers.provider_selection import (
    _PipelineStageError,
    _safe_pipeline_error_detail,
    _send_voice_error_and_close,
)
from app.voice.services.aevora.providers.stt_tts import (
    _stream_hosted_tts_audio,
    _transcribe_pipeline_audio,
)
from app.voice.services.aevora.transport.audio_utils import _PipelineVadBuffer
from app.voice.services.aevora.transport.webrtc_transport import is_webrtc_available
from app.voice.services.hosted_streaming_stt import (
    HOSTED_STREAMING_STT_PROVIDERS,
    HostedStreamingSttSession,
)
from app.voice.services.pipeline_runtime import (
    PIPELINE_NARRATION_INSTRUCTION,
    NeuralVadSession,
    clean_text_for_tts,
    has_sufficient_speech_energy,
    is_self_echo_transcript,
    matches_aevora_wake_word,
    normalize_transcript_key,
    predict_end_of_turn,
    sanitize_stt_transcript,
)


async def _run_pipeline_websocket(
    *,
    websocket: WebSocket,
    pipeline_bundle: dict[str, Any],
    stt_model: str,
    llm_model: str,
    tts_model: str,
    backup_stt_model: str,
    backup_llm_model: str,
    backup_tts_model: str,
    requested_voice: str,
    turn_pause_ms: int,
    barge_in_sensitivity: str,
    effective_system_instruction: str,
    auth: AuthContext,
    settings: Any,
    session_id: uuid.UUID,
    wake_word_enabled: bool = False,
    wake_word_name: str = "",
    get_online_recognizer_fn: Any = None,
    get_offline_nemo_recognizer_fn: Any = None,
    get_local_tts_engine_fn: Any = None,
    stream_local_tts_fn: Any = None,
    transcribe_fn: Any = None,
    stream_llm_fn: Any = None,
    stream_tts_fn: Any = None,
    hosted_stt_session_cls: Any = None,
) -> None:
    import json

    online_recognizer_loader = get_online_recognizer_fn or get_online_recognizer
    offline_nemo_loader = get_offline_nemo_recognizer_fn or get_offline_nemo_recognizer
    local_tts_loader = get_local_tts_engine_fn or get_local_tts_engine
    local_tts_streamer = stream_local_tts_fn or stream_local_tts
    transcribe_audio = transcribe_fn or _transcribe_pipeline_audio
    stream_llm_sentences = stream_llm_fn or _stream_pipeline_reply_sentences
    stream_hosted_tts = stream_tts_fn or _stream_hosted_tts_audio
    hosted_stt_cls = hosted_stt_session_cls or HostedStreamingSttSession
    pipeline_system_instruction = f"{effective_system_instruction}{PIPELINE_NARRATION_INSTRUCTION}"

    stt_cfg = pipeline_bundle["stt_cfg"]
    llm_cfg = pipeline_bundle["llm_cfg"]
    tts_cfg = pipeline_bundle["tts_cfg"]
    backup_stt_cfg = pipeline_bundle.get("backup_stt_cfg")
    backup_llm_cfg = pipeline_bundle.get("backup_llm_cfg")
    backup_tts_cfg = pipeline_bundle.get("backup_tts_cfg")
    await websocket.send_json(
        {
            "type": "ready",
            "mode": "duplex",
            "provider": "pipeline",
            "voice": requested_voice or tts_model or "default",
            "providers": {
                "stt": {
                    "provider": stt_cfg.provider_type,
                    "model": stt_model or "default",
                    "backup": backup_stt_cfg.provider_type if backup_stt_cfg else None,
                },
                "llm": {
                    "provider": llm_cfg.provider_type,
                    "model": llm_model
                    or str(getattr(llm_cfg, "default_chat_model", "") or "default"),
                    "backup": backup_llm_cfg.provider_type if backup_llm_cfg else None,
                },
                "tts": {
                    "provider": tts_cfg.provider_type,
                    "model": tts_model or "default",
                    "backup": backup_tts_cfg.provider_type if backup_tts_cfg else None,
                },
            },
            "tuning": {
                "turnPauseMs": turn_pause_ms,
                "bargeInSensitivity": barge_in_sensitivity,
            },
            "webrtcAvailable": is_webrtc_available(),
        }
    )
    pipe_vad = _PipelineVadBuffer()
    neural_vad = NeuralVadSession(
        silence_ms=turn_pause_ms,
        barge_in_sensitivity=barge_in_sensitivity,
    )
    is_local_streaming_stt = (
        stt_cfg.provider_type == "local_stt"
        and "nemo" not in stt_model.lower()
        and "fast-conformer" not in stt_model.lower()
    )
    local_stt_session: StreamingSttSession | None = None
    if is_local_streaming_stt:
        try:
            online_recognizer = await asyncio.to_thread(
                online_recognizer_loader,
                model_id=stt_model or None,
            )
        except Exception as exc:  # noqa: BLE001
            safe_detail = _safe_pipeline_error_detail(exc)
            await _send_voice_error_and_close(
                websocket,
                message=f"Pipeline STT could not initialize: {safe_detail}",
                code=4503,
                reason="Pipeline STT initialization failed",
                stage="stt",
            )
            return
        local_stt_session = StreamingSttSession(online_recognizer)
    hosted_stt_session: HostedStreamingSttSession | None = None
    if stt_cfg.provider_type in HOSTED_STREAMING_STT_PROVIDERS:
        candidate_hosted_stt = hosted_stt_cls(
            provider_type=stt_cfg.provider_type,
            api_key=pipeline_bundle["stt_key"],
            base_url=stt_cfg.api_base_url or "",
            stt_model=stt_model or None,
            pause_ms=turn_pause_ms,
        )
        if await candidate_hosted_stt.connect():
            hosted_stt_session = candidate_hosted_stt
    pcm_tail_buf = bytearray()
    pipe_history: list[dict[str, str]] = []
    pipe_turn_task: asyncio.Task[None] | None = None
    preemptive_key = ""
    preemptive_task: asyncio.Task[list[str]] | None = None
    pending_resume_sentences: list[str] = []
    pending_resume_deadline: float | None = None
    pending_user_texts: list[str] = []
    commit_deadline: float | None = None
    last_interim_text = ""
    interim_commit_deadline: float | None = None
    turn_counter = 0
    pipeline_audio_frame_count = 0
    hosted_stt_fallback_logged = False
    wake_word_active = wake_word_enabled
    wake_window_until = 0.0
    wake_custom_names = [wake_word_name] if wake_word_name else []
    last_assistant_spoken_text = ""
    last_assistant_spoken_at = 0.0

    async def _emit_trajectory(
        turn_id: int,
        stage: str,
        event: str,
        *,
        provider_name: str | None = None,
        model_name: str | None = None,
        duration_ms: int | None = None,
        detail: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "type": "trajectory",
            "turnId": turn_id,
            "stage": stage,
            "event": event,
            "ts": round(time.time(), 3),
        }
        if provider_name:
            payload["provider"] = provider_name
        if model_name:
            payload["model"] = model_name
        if duration_ms is not None:
            payload["durationMs"] = duration_ms
        if detail:
            payload["detail"] = detail
        await websocket.send_json(payload)

    stt_engine = (
        "local streaming"
        if local_stt_session is not None
        else (
            "hosted streaming"
            if hosted_stt_session is not None
            else "VAD + utterance transcription"
        )
    )
    await _emit_trajectory(
        0,
        "stt",
        "ready",
        provider_name=stt_cfg.provider_type,
        model_name=stt_model or "default",
        detail=f"Input path: {stt_engine}.",
    )
    if stt_cfg.provider_type in HOSTED_STREAMING_STT_PROVIDERS and hosted_stt_session is None:
        await _emit_trajectory(
            0,
            "stt",
            "fallback",
            provider_name=stt_cfg.provider_type,
            model_name=stt_model or "default",
            detail=(
                "Streaming STT could not connect; using VAD and utterance transcription. "
                + _safe_pipeline_error_detail(
                    RuntimeError(
                        getattr(candidate_hosted_stt, "failure_reason", None)
                        or "No connection detail was provided."
                    )
                )
            ),
        )
        hosted_stt_fallback_logged = True

    async def _prewarm_local_models() -> None:
        try:
            if stt_cfg.provider_type == "local_stt" and not is_local_streaming_stt:
                await asyncio.to_thread(offline_nemo_loader, stt_model or None)
            if tts_cfg.provider_type == "local_tts":
                await asyncio.to_thread(local_tts_loader, tts_model or None)
        except Exception as exc:  # noqa: BLE001
            await _emit_trajectory(
                0,
                "models",
                "prewarm_warning",
                detail=_safe_pipeline_error_detail(exc),
            )

    prewarm_task = asyncio.create_task(_prewarm_local_models())

    def _cancel_preemptive() -> None:
        nonlocal preemptive_key, preemptive_task
        if preemptive_task and not preemptive_task.done():
            preemptive_task.cancel()
        preemptive_key = ""
        preemptive_task = None

    async def _run_preemptive(text_prompt: str) -> list[str]:
        return [
            s
            async for s in stream_llm_sentences(
                settings=settings,
                provider=llm_cfg,
                api_key=pipeline_bundle["llm_key"],
                llm_model=llm_model or None,
                system_instruction=effective_system_instruction,
                history=pipe_history,
                user_text=text_prompt,
            )
        ]

    async def _run_pipeline_turn(
        pcm_data: bytes | None,
        text_data: str | None,
        *,
        resume_sentences: list[str] | None = None,
    ) -> None:
        nonlocal pending_resume_sentences, pending_resume_deadline, turn_counter
        nonlocal last_assistant_spoken_text, last_assistant_spoken_at, wake_window_until
        turn_counter += 1
        turn_id = turn_counter
        turn_t0 = time.monotonic()
        stt_ms: int | None = None
        llm_first_ms: int | None = None
        tts_first_ms: int | None = None
        retries = 0
        failovers = 0
        used_stt = f"{stt_cfg.provider_type}:{stt_model or 'default'}"
        used_llm = (
            f"{llm_cfg.provider_type}:"
            f"{llm_model or str(getattr(llm_cfg, 'default_chat_model', None) or 'default')}"
        )
        used_tts = f"{tts_cfg.provider_type}:{tts_model or 'default'}"
        active_stage = "stt" if pcm_data else "llm"
        tts_queue: asyncio.Queue[str | None] = asyncio.Queue()
        planned_sentences: list[str] = []
        raw_markdown_parts: list[str] = []
        saw_raw_delta = False
        spoken_index = 0
        tts_worker: asyncio.Task[None] | None = None

        async def _send_pcm_chunks(pcm_bytes: bytes, sr: int) -> None:
            nonlocal tts_first_ms
            if not pcm_bytes:
                return
            if tts_first_ms is None:
                tts_first_ms = int((time.monotonic() - turn_t0) * 1000)
                await _emit_trajectory(
                    turn_id,
                    "tts",
                    "first_audio",
                    provider_name=used_tts.split(":")[0],
                    model_name=used_tts.split(":", 1)[1],
                    duration_ms=tts_first_ms,
                )
            chunk_size = 16384
            for offset in range(0, len(pcm_bytes), chunk_size):
                chunk_slice = pcm_bytes[offset : offset + chunk_size]
                duration_ms = max(1, round(len(chunk_slice) / 2 / max(1, sr) * 1000))
                await websocket.send_json(
                    {
                        "type": "audio",
                        "data": base64.b64encode(chunk_slice).decode("ascii"),
                        "sampleRate": sr,
                        "durationMs": duration_ms,
                        **(
                            {"spokenText": current_tts_spoken_text}
                            if current_tts_spoken_text
                            else {}
                        ),
                    }
                )

        async def _speak_with_target(
            target_cfg: Any,
            target_key: str | None,
            target_model: str | None,
            spoken_text: str,
        ) -> None:
            if target_cfg.provider_type == "local_tts":
                loop = asyncio.get_running_loop()
                audio_q: asyncio.Queue[tuple[bytes, int] | None] = asyncio.Queue()

                def _on_chunk(
                    chunk_bytes: bytes,
                    sr: int,
                    target_q: asyncio.Queue[tuple[bytes, int] | None] = audio_q,
                ) -> None:
                    loop.call_soon_threadsafe(target_q.put_nowait, (chunk_bytes, sr))

                def _run_stream(
                    target_text: str = spoken_text,
                    target_q: asyncio.Queue[tuple[bytes, int] | None] = audio_q,
                    cb: Any = _on_chunk,
                ) -> None:
                    try:
                        local_tts_streamer(
                            text=target_text,
                            on_chunk=cb,
                            model_id=target_model or None,
                            voice_name=requested_voice or None,
                        )
                    finally:
                        loop.call_soon_threadsafe(target_q.put_nowait, None)

                gen_task = asyncio.create_task(asyncio.to_thread(_run_stream))
                while True:
                    item = await audio_q.get()
                    if item is None:
                        break
                    await _send_pcm_chunks(item[0], item[1])
                await gen_task
            else:
                await stream_hosted_tts(
                    provider_type=target_cfg.provider_type,
                    api_key=target_key,
                    base_url=target_cfg.api_base_url or "",
                    tts_model=target_model or None,
                    voice_name=requested_voice or None,
                    metadata=dict(getattr(target_cfg, "metadata_json", None) or {}),
                    text=spoken_text,
                    on_pcm_chunk=_send_pcm_chunks,
                )

        current_tts_spoken_text = ""

        async def _tts_consumer() -> None:
            nonlocal spoken_index, retries, failovers, used_tts
            nonlocal last_assistant_spoken_text, last_assistant_spoken_at, current_tts_spoken_text
            while True:
                sentence = await tts_queue.get()
                if sentence is None:
                    break
                spoken_text = clean_text_for_tts(sentence)
                if not spoken_text:
                    spoken_index += 1
                    continue
                current_tts_spoken_text = spoken_text
                await _emit_trajectory(
                    turn_id,
                    "tts",
                    "started",
                    provider_name=used_tts.split(":")[0],
                    model_name=used_tts.split(":", 1)[1],
                )
                try:
                    await _speak_with_target(
                        tts_cfg,
                        pipeline_bundle["tts_key"],
                        tts_model or None,
                        spoken_text,
                    )
                except Exception as primary_exc:  # noqa: BLE001
                    if backup_tts_cfg is not None:
                        failovers += 1
                        used_tts = f"{backup_tts_cfg.provider_type}:{backup_tts_model or 'default'}"
                        await _emit_trajectory(
                            turn_id,
                            "tts",
                            "failover",
                            provider_name=backup_tts_cfg.provider_type,
                            model_name=backup_tts_model or "default",
                            detail=_safe_pipeline_error_detail(primary_exc),
                        )
                        await _speak_with_target(
                            backup_tts_cfg,
                            pipeline_bundle.get("backup_tts_key"),
                            backup_tts_model or None,
                            spoken_text,
                        )
                    else:
                        retries += 1
                        await _emit_trajectory(
                            turn_id,
                            "tts",
                            "retry",
                            provider_name=tts_cfg.provider_type,
                            model_name=tts_model or "default",
                            detail=_safe_pipeline_error_detail(primary_exc),
                        )
                        await _speak_with_target(
                            tts_cfg,
                            pipeline_bundle["tts_key"],
                            tts_model or None,
                            spoken_text,
                        )
                spoken_index += 1
                last_assistant_spoken_text = (
                    f"{last_assistant_spoken_text} {spoken_text}".strip()
                )[-1200:]
                last_assistant_spoken_at = time.monotonic()

        try:
            await websocket.send_json({"type": "interaction_status", "status": "IN_PROGRESS"})
            if resume_sentences:
                tts_worker = asyncio.create_task(_tts_consumer())
                planned_sentences = list(resume_sentences)
                for sentence in planned_sentences:
                    await tts_queue.put(sentence)
                await tts_queue.put(None)
                await tts_worker
                await websocket.send_json({"type": "turn_complete"})
                return

            user_text = (text_data or "").strip()
            if not user_text and pcm_data:
                if not has_sufficient_speech_energy(pcm_data):
                    await _emit_trajectory(
                        turn_id,
                        "stt",
                        "empty_result",
                        provider_name=used_stt.split(":")[0],
                        model_name=used_stt.split(":", 1)[1],
                        detail="Skipped STT because audio energy was below speech floor.",
                    )
                    await websocket.send_json({"type": "turn_complete"})
                    return
                active_stage = "stt"
                stt_t0 = time.monotonic()
                try:
                    user_text = await transcribe_audio(
                        provider_type=stt_cfg.provider_type,
                        api_key=pipeline_bundle["stt_key"],
                        base_url=stt_cfg.api_base_url or "",
                        stt_model=stt_model or None,
                        audio_pcm=pcm_data,
                    )
                except Exception as stt_exc:  # noqa: BLE001
                    if backup_stt_cfg is not None:
                        failovers += 1
                        used_stt = f"{backup_stt_cfg.provider_type}:{backup_stt_model or 'default'}"
                        await _emit_trajectory(
                            turn_id,
                            "stt",
                            "failover",
                            provider_name=backup_stt_cfg.provider_type,
                            model_name=backup_stt_model or "default",
                            detail=_safe_pipeline_error_detail(stt_exc),
                        )
                        user_text = await transcribe_audio(
                            provider_type=backup_stt_cfg.provider_type,
                            api_key=pipeline_bundle.get("backup_stt_key"),
                            base_url=backup_stt_cfg.api_base_url or "",
                            stt_model=backup_stt_model or None,
                            audio_pcm=pcm_data,
                        )
                    else:
                        retries += 1
                        await _emit_trajectory(
                            turn_id,
                            "stt",
                            "retry",
                            provider_name=stt_cfg.provider_type,
                            model_name=stt_model or "default",
                            detail=_safe_pipeline_error_detail(stt_exc),
                        )
                        user_text = await transcribe_audio(
                            provider_type=stt_cfg.provider_type,
                            api_key=pipeline_bundle["stt_key"],
                            base_url=stt_cfg.api_base_url or "",
                            stt_model=stt_model or None,
                            audio_pcm=pcm_data,
                        )
                stt_ms = int((time.monotonic() - stt_t0) * 1000)
                if not user_text:
                    await _emit_trajectory(
                        turn_id,
                        "stt",
                        "empty_result",
                        provider_name=used_stt.split(":")[0],
                        model_name=used_stt.split(":", 1)[1],
                        duration_ms=stt_ms,
                        detail="The selected STT provider returned no transcript for this utterance.",
                    )
                await _emit_trajectory(
                    turn_id,
                    "stt",
                    "done",
                    provider_name=used_stt.split(":")[0],
                    model_name=used_stt.split(":", 1)[1],
                    duration_ms=stt_ms,
                )
            if not user_text:
                await websocket.send_json({"type": "turn_complete"})
                return
            if pcm_data is not None:
                user_text = sanitize_stt_transcript(user_text)
                if not user_text:
                    await websocket.send_json({"type": "turn_complete"})
                    return
                if is_self_echo_transcript(
                    user_text,
                    last_assistant_spoken_text,
                    elapsed_s=time.monotonic() - last_assistant_spoken_at,
                ):
                    await _emit_trajectory(
                        turn_id,
                        "stt",
                        "echo_suppressed",
                        provider_name=used_stt.split(":")[0],
                        model_name=used_stt.split(":", 1)[1],
                        detail="Suppressed transcript matching recent TTS output.",
                    )
                    await websocket.send_json({"type": "turn_complete"})
                    return
                if wake_word_active:
                    now_mono = time.monotonic()
                    matched_wake, trailing_cmd = matches_aevora_wake_word(
                        user_text, wake_custom_names
                    )
                    if matched_wake:
                        wake_window_until = now_mono + 14.0
                        await websocket.send_json({"type": "wake_triggered"})
                        if trailing_cmd:
                            user_text = trailing_cmd
                    elif now_mono > wake_window_until:
                        await _emit_trajectory(
                            turn_id,
                            "stt",
                            "wake_word_ignored",
                            provider_name=used_stt.split(":")[0],
                            model_name=used_stt.split(":", 1)[1],
                            detail="Ignored background speech without wake word.",
                        )
                        await websocket.send_json({"type": "turn_complete"})
                        return
                    else:
                        wake_window_until = now_mono + 14.0
                await websocket.send_json({"type": "input_transcript", "text": user_text})

            tts_worker = asyncio.create_task(_tts_consumer())
            matched_preemptive: list[str] | None = None
            _needs_live_tools = bool(
                re.search(
                    r"\b(inbox|email|emails|mail|calendar|meeting|meetings|event|events|todo|todos|"
                    r"task|tasks|briefing|schedule|automation|automations|memory|remember|pin|pins|"
                    r"persona|playbook|mcp|github|slack|document|documents|file|files|search|"
                    r"check|latest|how many|status|workspace|browser|website|websites|webpage|"
                    r"webpages|form|forms|login|log in|sign in|sign up|signup|checkout|click|"
                    r"fill|navigate)\b",
                    user_text or "",
                    re.IGNORECASE,
                )
            )
            if (
                not _needs_live_tools
                and preemptive_task is not None
                and normalize_transcript_key(user_text) == preemptive_key
            ):
                try:
                    matched_preemptive = await preemptive_task
                except asyncio.CancelledError:
                    matched_preemptive = None
                except Exception:
                    matched_preemptive = None
            _cancel_preemptive()

            active_stage = "llm"
            llm_t0 = time.monotonic()
            await _emit_trajectory(
                turn_id,
                "llm",
                "started",
                provider_name=llm_cfg.provider_type,
                model_name=llm_model
                or str(getattr(llm_cfg, "default_chat_model", None) or "default"),
            )
            turn_tools_used: list[str] = []
            if matched_preemptive is not None:
                for sentence in matched_preemptive:
                    if llm_first_ms is None:
                        llm_first_ms = int((time.monotonic() - llm_t0) * 1000)
                    planned_sentences.append(sentence)
                    await websocket.send_json({"type": "output_transcript", "text": sentence})
                    await tts_queue.put(sentence)
            else:
                had_tool_error = False
                pending_approval_seen = False
                filler_task: asyncio.Task[None] | None = None
                filler_emitted = False

                async def _delayed_tool_filler() -> None:
                    nonlocal filler_emitted
                    try:
                        await asyncio.sleep(2.0)
                        if not filler_emitted and not planned_sentences:
                            filler_emitted = True
                            await tts_queue.put("Still checking that for you—one moment.")
                    except asyncio.CancelledError:
                        return

                async def _emit_tool_evt(payload: dict[str, Any]) -> None:
                    nonlocal had_tool_error, pending_approval_seen, filler_task
                    await websocket.send_json(payload)
                    evt_type = str(payload.get("type") or "")
                    if evt_type == "tool_call" and filler_task is None and not filler_emitted:
                        filler_task = asyncio.create_task(_delayed_tool_filler())
                    elif evt_type == "tool_result":
                        if filler_task is not None and not filler_task.done():
                            filler_task.cancel()
                        filler_task = None
                        if payload.get("pending_approval"):
                            pending_approval_seen = True
                        elif payload.get("status") == "error":
                            had_tool_error = True
                        tool_name = str(payload.get("name") or "").strip()
                        tool_status = str(payload.get("status") or "done").strip()
                        if tool_name:
                            turn_tools_used.append(f"{tool_name}:{tool_status}")
                    if evt_type in {"tool_call", "tool_result"}:
                        await _emit_trajectory(
                            turn_id,
                            "tool",
                            evt_type,
                            detail=str(payload.get("name") or payload.get("id") or ""),
                        )

                async def _emit_raw_delta(delta: str) -> None:
                    nonlocal saw_raw_delta
                    if not delta:
                        return
                    saw_raw_delta = True
                    raw_markdown_parts.append(delta)
                    await websocket.send_json(
                        {"type": "output_transcript", "text": delta, "raw": True}
                    )

                async def _emit_narration_delta(delta: str) -> None:
                    if not delta:
                        return
                    await websocket.send_json(
                        {"type": "spoken_transcript", "text": delta, "raw": True}
                    )

                async def _consume_llm(
                    target_cfg: Any, target_key: str | None, target_model: str | None
                ) -> None:
                    nonlocal llm_first_ms
                    extra_kwargs: dict[str, Any] = {}
                    try:
                        sig_params = inspect.signature(stream_llm_sentences).parameters
                        if "on_text_delta" in sig_params:
                            extra_kwargs["on_text_delta"] = _emit_raw_delta
                        if "on_narration_delta" in sig_params:
                            extra_kwargs["on_narration_delta"] = _emit_narration_delta
                    except (TypeError, ValueError):
                        pass
                    async for sentence in stream_llm_sentences(
                        settings=settings,
                        provider=target_cfg,
                        api_key=target_key,
                        llm_model=target_model or None,
                        system_instruction=pipeline_system_instruction,
                        history=pipe_history,
                        user_text=user_text,
                        auth=auth,
                        session_id=session_id,
                        on_tool_event=_emit_tool_evt,
                        **extra_kwargs,
                    ):
                        if llm_first_ms is None:
                            llm_first_ms = int((time.monotonic() - llm_t0) * 1000)
                            await _emit_trajectory(
                                turn_id,
                                "llm",
                                "first_token",
                                provider_name=target_cfg.provider_type,
                                model_name=target_model
                                or str(getattr(target_cfg, "default_chat_model", "") or "default"),
                                duration_ms=llm_first_ms,
                            )
                        planned_sentences.append(sentence)
                        if not saw_raw_delta:
                            await websocket.send_json(
                                {"type": "output_transcript", "text": sentence}
                            )
                        await tts_queue.put(sentence)

                try:
                    await _consume_llm(llm_cfg, pipeline_bundle["llm_key"], llm_model or None)
                except Exception as llm_exc:  # noqa: BLE001
                    if planned_sentences:
                        raise
                    if backup_llm_cfg is not None:
                        failovers += 1
                        b_model = backup_llm_model or str(
                            getattr(backup_llm_cfg, "default_chat_model", "") or "default"
                        )
                        used_llm = f"{backup_llm_cfg.provider_type}:{b_model}"
                        await _emit_trajectory(
                            turn_id,
                            "llm",
                            "failover",
                            provider_name=backup_llm_cfg.provider_type,
                            model_name=b_model,
                            detail=_safe_pipeline_error_detail(llm_exc),
                        )
                        await _consume_llm(
                            backup_llm_cfg,
                            pipeline_bundle.get("backup_llm_key"),
                            backup_llm_model or None,
                        )
                    else:
                        retries += 1
                        await _emit_trajectory(
                            turn_id,
                            "llm",
                            "retry",
                            provider_name=llm_cfg.provider_type,
                            model_name=llm_model or "default",
                            detail=_safe_pipeline_error_detail(llm_exc),
                        )
                        await _consume_llm(llm_cfg, pipeline_bundle["llm_key"], llm_model or None)
                if not planned_sentences and had_tool_error and not pending_approval_seen:
                    fallback_msg = (
                        "I ran into an issue completing that tool request. "
                        "Please check your tool or provider configuration and try again."
                    )
                    planned_sentences.append(fallback_msg)
                    await websocket.send_json({"type": "output_transcript", "text": fallback_msg})
                    await tts_queue.put(fallback_msg)

            await _emit_trajectory(
                turn_id,
                "llm",
                "complete" if planned_sentences else "empty_response",
                provider_name=used_llm.split(":")[0],
                model_name=used_llm.split(":", 1)[1],
                duration_ms=int((time.monotonic() - llm_t0) * 1000),
                detail=(
                    None
                    if planned_sentences
                    else "The selected LLM completed without speakable text."
                ),
            )
            await tts_queue.put(None)
            active_stage = "tts"
            await tts_worker
            if planned_sentences and tts_first_ms is None:
                await _emit_trajectory(
                    turn_id,
                    "tts",
                    "empty_audio",
                    provider_name=used_tts.split(":")[0],
                    model_name=used_tts.split(":", 1)[1],
                    detail="TTS completed without returning playable audio chunks.",
                )
            elif planned_sentences:
                await _emit_trajectory(
                    turn_id,
                    "tts",
                    "complete",
                    provider_name=used_tts.split(":")[0],
                    model_name=used_tts.split(":", 1)[1],
                )
            full_reply = "".join(raw_markdown_parts).strip() or " ".join(planned_sentences).strip()
            if full_reply:
                tools_suffix = (
                    f"\n[Tools used: {', '.join(turn_tools_used)}]"
                    if not matched_preemptive and turn_tools_used
                    else ""
                )
                pipe_history.extend(
                    [
                        {"role": "user", "content": user_text},
                        {"role": "assistant", "content": f"{full_reply}{tools_suffix}"},
                    ]
                )
            total_ms = int((time.monotonic() - turn_t0) * 1000)
            await _emit_trajectory(
                turn_id,
                "turn",
                "complete",
                duration_ms=total_ms,
                detail=f"retries={retries}, failovers={failovers}",
            )
            await websocket.send_json(
                {
                    "type": "turn_complete",
                    "metrics": {
                        **({"sttMs": stt_ms} if stt_ms is not None else {}),
                        **({"llmFirstMs": llm_first_ms} if llm_first_ms is not None else {}),
                        **({"ttsFirstMs": tts_first_ms} if tts_first_ms is not None else {}),
                        "totalMs": total_ms,
                        "retries": retries,
                        "failovers": failovers,
                        "providersUsed": {
                            "stt": used_stt,
                            "llm": used_llm,
                            "tts": used_tts,
                        },
                    },
                }
            )
        except asyncio.CancelledError:
            if spoken_index < len(planned_sentences):
                pending_resume_sentences = planned_sentences[spoken_index:]
                pending_resume_deadline = time.monotonic() + 1.0
            if tts_worker and not tts_worker.done():
                tts_worker.cancel()
            while not tts_queue.empty():
                try:
                    tts_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            raise
        except Exception as exc:  # noqa: BLE001
            if tts_worker and not tts_worker.done():
                tts_worker.cancel()
            error_detail = _safe_pipeline_error_detail(exc)
            stage_provider = {
                "stt": used_stt,
                "llm": used_llm,
                "tts": used_tts,
            }.get(active_stage, "")
            provider_name, _, model_name = stage_provider.partition(":")
            await _emit_trajectory(
                turn_id,
                active_stage,
                "failed",
                provider_name=provider_name or None,
                model_name=model_name or None,
                detail=error_detail,
            )
            await websocket.send_json(
                {
                    "type": "error",
                    "stage": active_stage,
                    "turnId": turn_id,
                    "provider": provider_name or None,
                    "model": model_name or None,
                    "message": f"Pipeline {active_stage.upper()} failed: {error_detail}",
                }
            )
            await websocket.send_json({"type": "turn_complete"})

    async def _check_pipeline_timers(now: float) -> None:
        nonlocal commit_deadline, pending_resume_deadline, pipe_turn_task
        nonlocal last_interim_text, interim_commit_deadline
        if pending_user_texts and commit_deadline is not None and now >= commit_deadline:
            combined_user = sanitize_stt_transcript(" ".join(pending_user_texts))
            pending_user_texts.clear()
            commit_deadline = None
            last_interim_text = ""
            interim_commit_deadline = None
            if combined_user and is_self_echo_transcript(
                combined_user,
                last_assistant_spoken_text,
                elapsed_s=now - last_assistant_spoken_at,
            ):
                await _emit_trajectory(
                    turn_counter + 1,
                    "stt",
                    "echo_suppressed",
                    provider_name=stt_cfg.provider_type,
                    model_name=stt_model or "default",
                    detail="Suppressed streaming transcript matching recent TTS output.",
                )
                return
            if combined_user:
                if pipe_turn_task and not pipe_turn_task.done():
                    pipe_turn_task.cancel()
                await websocket.send_json({"type": "input_transcript", "text": combined_user})
                pipe_turn_task = asyncio.create_task(_run_pipeline_turn(None, combined_user))
            return
        if (
            not pending_user_texts
            and last_interim_text
            and interim_commit_deadline is not None
            and now >= interim_commit_deadline
            and (pipe_turn_task is None or pipe_turn_task.done())
        ):
            committed_interim = last_interim_text
            if local_stt_session is not None:
                flushed = await asyncio.to_thread(local_stt_session.flush)
                flushed_texts = [
                    sanitize_stt_transcript(ftx)
                    for _fkind, ftx in flushed
                    if sanitize_stt_transcript(ftx)
                ]
                if flushed_texts:
                    committed_interim = " ".join(flushed_texts)
            last_interim_text = ""
            interim_commit_deadline = None
            if committed_interim and is_self_echo_transcript(
                committed_interim,
                last_assistant_spoken_text,
                elapsed_s=now - last_assistant_spoken_at,
            ):
                await _emit_trajectory(
                    turn_counter + 1,
                    "stt",
                    "echo_suppressed",
                    provider_name=stt_cfg.provider_type,
                    model_name=stt_model or "default",
                    detail="Suppressed interim transcript matching recent TTS output.",
                )
                return
            if committed_interim:
                await websocket.send_json({"type": "input_transcript", "text": committed_interim})
                pipe_turn_task = asyncio.create_task(_run_pipeline_turn(None, committed_interim))
            return
        if (
            pending_resume_sentences
            and pending_resume_deadline is not None
            and now >= pending_resume_deadline
            and (pipe_turn_task is None or pipe_turn_task.done())
        ):
            to_resume = list(pending_resume_sentences)
            pending_resume_sentences.clear()
            pending_resume_deadline = None
            await _emit_trajectory(
                turn_counter + 1,
                "turn",
                "auto_resume",
                detail=f"{len(to_resume)} unspoken sentence(s)",
            )
            pipe_turn_task = asyncio.create_task(
                _run_pipeline_turn(None, None, resume_sentences=to_resume)
            )
            return
        pcm_utterance = neural_vad.flush_if_silent(
            now=now,
            partial_text=str(getattr(hosted_stt_session, "latest_interim", "") or ""),
        )
        if pcm_utterance and len(pcm_utterance) >= 6_400:
            pending_resume_sentences.clear()
            pending_resume_deadline = None
            pipe_turn_task = asyncio.create_task(_run_pipeline_turn(pcm_utterance, None))

    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=0.25)
            except TimeoutError:
                await _check_pipeline_timers(time.monotonic())
                continue

            if message.get("type") == "websocket.disconnect":
                break
            pcm_bytes = message.get("bytes")
            if pcm_bytes:
                pipeline_audio_frame_count += 1
                if pipeline_audio_frame_count == 1:
                    await _emit_trajectory(
                        turn_counter + 1,
                        "stt",
                        "audio_received",
                        provider_name=stt_cfg.provider_type,
                        model_name=stt_model or "default",
                        detail="Microphone PCM frames reached the backend (16 kHz mono PCM16).",
                    )
                if (
                    hosted_stt_session is not None
                    and not hosted_stt_session.active
                    and not hosted_stt_fallback_logged
                ):
                    await _emit_trajectory(
                        turn_counter + 1,
                        "stt",
                        "fallback",
                        provider_name=stt_cfg.provider_type,
                        model_name=stt_model or "default",
                        detail=(
                            "Hosted streaming STT stopped; switching to VAD and utterance transcription. "
                            + _safe_pipeline_error_detail(
                                RuntimeError(
                                    getattr(hosted_stt_session, "failure_reason", None)
                                    or "No connection detail was provided."
                                )
                            )
                        ),
                    )
                    hosted_stt_fallback_logged = True
                await _check_pipeline_timers(time.monotonic())
                barge_in_audio: bytes | None = None
                if pipe_vad.output_playing:
                    if not neural_vad.is_speech_detected(pcm_bytes):
                        continue
                    barge_in_audio = neural_vad.take_barge_in_audio() or pcm_bytes
                    if pipe_turn_task and not pipe_turn_task.done():
                        pipe_turn_task.cancel()
                    pipe_vad.set_output_playing(False)
                    await _emit_trajectory(
                        turn_counter,
                        "vad",
                        "barge_in",
                        detail=f"sensitivity={barge_in_sensitivity}",
                    )
                    await websocket.send_json({"type": "interrupted"})
                else:
                    neural_vad.reset_barge_in_detection()

                stt_audio = barge_in_audio or pcm_bytes
                if local_stt_session is not None or (
                    hosted_stt_session is not None and hosted_stt_session.active
                ):
                    pcm_tail_buf.extend(stt_audio)
                    if len(pcm_tail_buf) > 12_800:
                        del pcm_tail_buf[: len(pcm_tail_buf) - 12_800]
                    if local_stt_session is not None:
                        try:
                            stt_events = await asyncio.to_thread(
                                local_stt_session.feed_pcm16, stt_audio
                            )
                        except Exception as exc:  # noqa: BLE001
                            raise _PipelineStageError(
                                "stt",
                                stt_cfg.provider_type,
                                stt_model or "default",
                                _safe_pipeline_error_detail(exc),
                            ) from exc
                    else:
                        assert hosted_stt_session is not None
                        stt_events = await hosted_stt_session.feed_pcm16(stt_audio)
                    for kind, tx in stt_events:
                        if kind == "interim":
                            await _emit_trajectory(
                                turn_counter + 1,
                                "stt",
                                "interim",
                                provider_name=stt_cfg.provider_type,
                                model_name=stt_model or "default",
                                detail="Streaming transcript received.",
                            )
                            pending_resume_sentences.clear()
                            pending_resume_deadline = None
                            combined_preview = " ".join([*pending_user_texts, tx]).strip()
                            if pending_user_texts:
                                decision = predict_end_of_turn(
                                    combined_preview,
                                    pcm_tail=bytes(pcm_tail_buf),
                                    pause_ms=turn_pause_ms,
                                )
                                commit_deadline = time.monotonic() + decision.wait_seconds
                            else:
                                clean_interim = sanitize_stt_transcript(tx)
                                if clean_interim:
                                    last_interim_text = clean_interim
                                    interim_commit_deadline = time.monotonic() + max(
                                        1.5, (turn_pause_ms / 1000.0) + 0.9
                                    )
                            await websocket.send_json(
                                {"type": "live_interim", "text": combined_preview}
                            )
                            norm_key = normalize_transcript_key(combined_preview)
                            if (
                                len(norm_key.split()) >= 3
                                and norm_key != preemptive_key
                                and (pipe_turn_task is None or pipe_turn_task.done())
                            ):
                                _cancel_preemptive()
                                preemptive_key = norm_key
                                preemptive_task = asyncio.create_task(
                                    _run_preemptive(combined_preview)
                                )
                        elif kind == "final" and sanitize_stt_transcript(tx):
                            clean_tx = sanitize_stt_transcript(tx)
                            last_interim_text = ""
                            interim_commit_deadline = None
                            await _emit_trajectory(
                                turn_counter + 1,
                                "stt",
                                "final",
                                provider_name=stt_cfg.provider_type,
                                model_name=stt_model or "default",
                                detail="Streaming transcription finalized.",
                            )
                            pending_resume_sentences.clear()
                            pending_resume_deadline = None
                            pending_user_texts.append(clean_tx)
                            combined_so_far = " ".join(pending_user_texts).strip()
                            decision = predict_end_of_turn(
                                combined_so_far,
                                pcm_tail=bytes(pcm_tail_buf),
                                pause_ms=turn_pause_ms,
                            )
                            commit_deadline = time.monotonic() + decision.wait_seconds
                            await _emit_trajectory(
                                turn_counter + 1,
                                "turn",
                                "smart_turn",
                                detail=f"p={decision.probability:.2f} wait={decision.wait_seconds:.2f}s ({decision.reason})",
                            )
                            await websocket.send_json(
                                {"type": "live_interim", "text": combined_so_far}
                            )
                            norm_key = normalize_transcript_key(combined_so_far)
                            if (
                                len(norm_key.split()) >= 3
                                and norm_key != preemptive_key
                                and (pipe_turn_task is None or pipe_turn_task.done())
                            ):
                                _cancel_preemptive()
                                preemptive_key = norm_key
                                preemptive_task = asyncio.create_task(
                                    _run_preemptive(combined_so_far)
                                )
                    continue
                now = time.monotonic()
                try:
                    pcm_utterances = neural_vad.accept_pcm16(stt_audio, now=now)
                except Exception as exc:  # noqa: BLE001
                    raise _PipelineStageError(
                        "stt",
                        stt_cfg.provider_type,
                        stt_model or "default",
                        f"Speech detection failed: {_safe_pipeline_error_detail(exc)}",
                    ) from exc
                for pcm_utterance in pcm_utterances:
                    if len(pcm_utterance) >= 6_400:
                        await _emit_trajectory(
                            turn_counter + 1,
                            "stt",
                            "utterance_ready",
                            provider_name=stt_cfg.provider_type,
                            model_name=stt_model or "default",
                            detail=f"VAD produced an utterance ({len(pcm_utterance)} PCM bytes).",
                        )
                        pending_resume_sentences.clear()
                        pending_resume_deadline = None
                        pipe_turn_task = asyncio.create_task(
                            _run_pipeline_turn(pcm_utterance, None)
                        )
                continue
            text_raw = message.get("text")
            if isinstance(text_raw, str) and text_raw.strip():
                parsed = json.loads(text_raw)
                if parsed.get("type") == "pipeline_playback" and isinstance(
                    parsed.get("active"), bool
                ):
                    pipe_vad.set_output_playing(parsed["active"])
                    if not parsed["active"]:
                        neural_vad.reset_barge_in_detection()
                    continue
                if parsed.get("type") == "wake_word_config" and isinstance(
                    parsed.get("enabled"), bool
                ):
                    wake_word_active = parsed["enabled"]
                    if not wake_word_active:
                        wake_window_until = 0.0
                    continue
                if parsed.get("type") == "text" and isinstance(parsed.get("text"), str):
                    pending_resume_sentences.clear()
                    pending_resume_deadline = None
                    if pipe_turn_task and not pipe_turn_task.done():
                        pipe_turn_task.cancel()
                    pipe_turn_task = asyncio.create_task(_run_pipeline_turn(None, parsed["text"]))
    finally:
        _cancel_preemptive()
        if hosted_stt_session is not None:
            await hosted_stt_session.close()
        if not prewarm_task.done():
            prewarm_task.cancel()
        if pipe_turn_task and not pipe_turn_task.done():
            pipe_turn_task.cancel()
