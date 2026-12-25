"""Unit tests for Aevora's native FramePipeline, isolated processors, and WebRTC transport."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_native_frame_pipeline_processes_and_cancels_on_interrupt() -> None:
    """StartInterruptionFrame immediately cancels active LLM/TTS tasks and drains queued frames."""
    from app.voice.services.aevora.core.frames import (
        SpeechSegmentFrame,
    )
    from app.voice.services.aevora.pipeline.frame_pipeline import FramePipeline
    from app.voice.services.aevora.pipeline.processors import (
        LlmToolProcessor,
        SttProcessor,
        TransportSinkProcessor,
        TtsProcessor,
    )

    events: list[dict[str, Any]] = []
    audio_out: list[tuple[bytes, int]] = []
    llm_cancelled = False

    async def _transcribe(_pcm: bytes) -> str:
        return "Hello Aevora"

    async def _slow_llm(**_kwargs: Any):
        nonlocal llm_cancelled
        yield "First sentence."
        try:
            await asyncio.sleep(10)
            yield "Should never be reached."
        except asyncio.CancelledError:
            llm_cancelled = True
            raise

    async def _synth(text: str, on_pcm: Any) -> None:
        await on_pcm(text.encode("utf-8"), 24000)

    async def _send_json(payload: dict[str, Any]) -> None:
        events.append(payload)

    async def _send_audio(pcm: bytes, sr: int) -> None:
        audio_out.append((pcm, sr))

    stt = SttProcessor(transcribe_fn=_transcribe)
    llm = LlmToolProcessor(
        stream_sentences_fn=_slow_llm,
        settings=None,
        provider=None,
        api_key=None,
        llm_model="test-model",
        system_instruction="You are Aevora.",
        history=[],
    )
    tts = TtsProcessor(synthesize_stream_fn=_synth)
    sink = TransportSinkProcessor(send_json=_send_json, send_audio=_send_audio)

    pipeline = FramePipeline([stt, llm, tts, sink])
    await pipeline.start()
    try:
        speech_pcm = (500).to_bytes(2, "little", signed=True) * 1600
        await pipeline.send(SpeechSegmentFrame(audio=speech_pcm))
        await asyncio.sleep(0.1)
        assert any(
            e.get("type") == "input_transcript" and e.get("text") == "Hello Aevora" for e in events
        )
        assert any(
            e.get("type") == "output_transcript" and e.get("text") == "First sentence."
            for e in events
        )
        assert len(audio_out) == 1

        await pipeline.interrupt("barge_in")
        await asyncio.sleep(0.05)
        assert llm_cancelled is True
        assert {"type": "interrupted"} in events
    finally:
        await pipeline.stop()


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_vad_processor_gates_echo_and_emits_interrupt_on_sustained_speech() -> None:
    """VadProcessor suppresses faint echo during playback and emits StartInterruptionFrame on real speech."""
    from app.voice.services.aevora.core.frames import InputAudioRawFrame, PlaybackStateFrame
    from app.voice.services.aevora.pipeline.frame_pipeline import FramePipeline
    from app.voice.services.aevora.pipeline.processors import TransportSinkProcessor, VadProcessor
    from app.voice.services.pipeline_runtime import NeuralVadSession

    events: list[dict[str, Any]] = []

    async def _send_json(payload: dict[str, Any]) -> None:
        events.append(payload)

    async def _send_audio(_pcm: bytes, _sr: int) -> None:
        return None

    vad = NeuralVadSession(models_root="/nonexistent", barge_in_sensitivity="balanced")
    vad_proc = VadProcessor(vad)
    sink = TransportSinkProcessor(send_json=_send_json, send_audio=_send_audio)
    pipeline = FramePipeline([vad_proc, sink])
    await pipeline.start()
    try:
        await pipeline.send(PlaybackStateFrame(active=True))
        quiet_echo = (200).to_bytes(2, "little", signed=True) * 320
        await pipeline.send(InputAudioRawFrame(audio=quiet_echo))
        await asyncio.sleep(0.05)
        assert {"type": "interrupted"} not in events

        loud_speech = (1200).to_bytes(2, "little", signed=True) * 320
        await pipeline.send(InputAudioRawFrame(audio=loud_speech))
        await pipeline.send(InputAudioRawFrame(audio=loud_speech))
        await asyncio.sleep(0.05)
        assert {"type": "interrupted"} in events
    finally:
        await pipeline.stop()


@pytest.mark.unit_no_db
def test_native_webrtc_capabilities_and_offer_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """WebRTC capabilities and /webrtc/offer cleanly report fallback when aiortc is absent."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth.dependencies import AuthContext, get_auth_context
    from app.core.errors import register_exception_handlers
    from app.voice.api import aevora as aevora_api
    from app.voice.services.aevora.transport import webrtc_transport

    monkeypatch.setattr(webrtc_transport, "is_webrtc_available", lambda: False)
    monkeypatch.setattr(
        "app.voice.api.aevora_voice_routes.is_webrtc_available",
        lambda: False,
    )

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(aevora_api.router, prefix="/api/v1")
    app.dependency_overrides[get_auth_context] = lambda: AuthContext(
        user_id=__import__("uuid").uuid4(),
        tenant_id=__import__("uuid").uuid4(),
        roles=frozenset(),
        permissions=frozenset({"queries:run"}),
        token_id="t1",
    )

    client = TestClient(app)
    caps = client.get("/api/v1/voice/aevora/webrtc/capabilities")
    assert caps.status_code == 200
    assert caps.json() == {"webrtc_available": False, "transport": "websocket_pcm"}

    offer = client.post(
        "/api/v1/voice/aevora/webrtc/offer",
        json={"sdp": "v=0\r\n", "type": "offer"},
    )
    assert offer.status_code == 501
