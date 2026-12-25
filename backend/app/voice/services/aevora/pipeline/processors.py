"""Concrete isolated FrameProcessors for Aevora's VAD -> STT -> LLM -> TTS pipeline."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.auth.dependencies import AuthContext
from app.voice.services.aevora.core.frames import (
    DataFrame,
    FrameDirection,
    InputAudioRawFrame,
    OutputAudioRawFrame,
    PlaybackStateFrame,
    SpeechSegmentFrame,
    StartInterruptionFrame,
    SystemFrame,
    TextFrame,
    ToolEventFrame,
    TrajectoryFrame,
    TranscriptionFrame,
    TurnCompleteFrame,
)
from app.voice.services.aevora.pipeline.frame_pipeline import FrameProcessor
from app.voice.services.pipeline_runtime import (
    NeuralVadSession,
    clean_text_for_tts,
    has_sufficient_speech_energy,
    is_self_echo_transcript,
    sanitize_stt_transcript,
)


class VadProcessor(FrameProcessor):
    """Isolates Silero/RMS VAD, playback echo gating, and sustained barge-in detection."""

    def __init__(self, vad: NeuralVadSession) -> None:
        super().__init__(name="VadProcessor")
        self._vad = vad
        self._output_playing = False

    async def process_system_frame(self, frame: SystemFrame, direction: FrameDirection) -> None:
        if isinstance(frame, PlaybackStateFrame):
            self._output_playing = frame.active
            if not frame.active:
                self._vad.reset_barge_in_detection()

    async def process_frame(self, frame: DataFrame, direction: FrameDirection) -> None:
        if not isinstance(frame, InputAudioRawFrame):
            await self.push_frame(frame, direction)
            return

        if self._output_playing:
            if not self._vad.is_speech_detected(frame.audio):
                return
            barge_audio = self._vad.take_barge_in_audio() or frame.audio
            self._output_playing = False
            await self.push_frame(
                StartInterruptionFrame(reason="barge_in"), FrameDirection.DOWNSTREAM
            )
            for seg in self._vad.accept_pcm16(barge_audio, now=time.monotonic()):
                if len(seg) >= 6_400:
                    await self.push_frame(SpeechSegmentFrame(audio=seg), FrameDirection.DOWNSTREAM)
            return

        for seg in self._vad.accept_pcm16(frame.audio, now=time.monotonic()):
            if len(seg) >= 6_400:
                await self.push_frame(SpeechSegmentFrame(audio=seg), FrameDirection.DOWNSTREAM)


class SttProcessor(FrameProcessor):
    """Isolates STT transcription, energy floor, hallucination, and self-echo filtering."""

    def __init__(
        self,
        *,
        transcribe_fn: Callable[[bytes], Awaitable[str]],
        get_last_spoken: Callable[[], tuple[str, float]] | None = None,
    ) -> None:
        super().__init__(name="SttProcessor")
        self._transcribe = transcribe_fn
        self._get_last_spoken = get_last_spoken

    async def process_frame(self, frame: DataFrame, direction: FrameDirection) -> None:
        if not isinstance(frame, SpeechSegmentFrame):
            await self.push_frame(frame, direction)
            return

        if not has_sufficient_speech_energy(frame.audio):
            await self.push_frame(TurnCompleteFrame(), FrameDirection.DOWNSTREAM)
            return

        raw_text = await self._transcribe(frame.audio)
        text = sanitize_stt_transcript(raw_text)
        if not text:
            await self.push_frame(TurnCompleteFrame(), FrameDirection.DOWNSTREAM)
            return

        if self._get_last_spoken is not None:
            last_text, last_at = self._get_last_spoken()
            if is_self_echo_transcript(text, last_text, elapsed_s=time.monotonic() - last_at):
                await self.push_frame(TurnCompleteFrame(), FrameDirection.DOWNSTREAM)
                return

        await self.push_frame(
            TranscriptionFrame(text=text, is_final=True, is_input=True),
            FrameDirection.DOWNSTREAM,
        )


class LlmToolProcessor(FrameProcessor):
    """Isolates LLM streaming and Aevora tool execution with StartInterruptionFrame cancellation."""

    def __init__(
        self,
        *,
        stream_sentences_fn: Callable[..., Any],
        settings: Any,
        provider: Any,
        api_key: str | None,
        llm_model: str | None,
        system_instruction: str,
        history: list[dict[str, str]],
        auth: AuthContext | None = None,
        session_id: uuid.UUID | None = None,
    ) -> None:
        super().__init__(name="LlmToolProcessor")
        self._stream_sentences = stream_sentences_fn
        self._settings = settings
        self._provider = provider
        self._api_key = api_key
        self._llm_model = llm_model
        self._system_instruction = system_instruction
        self._history = history
        self._auth = auth
        self._session_id = session_id

    async def process_frame(self, frame: DataFrame, direction: FrameDirection) -> None:
        if not isinstance(frame, TranscriptionFrame) or not frame.is_input or not frame.is_final:
            await self.push_frame(frame, direction)
            return

        await self.push_frame(frame, direction)
        sentences: list[str] = []

        async def _on_tool(payload: dict[str, Any]) -> None:
            await self.push_frame(ToolEventFrame(payload=payload), FrameDirection.DOWNSTREAM)

        async def _run() -> None:
            async for sentence in self._stream_sentences(
                settings=self._settings,
                provider=self._provider,
                api_key=self._api_key,
                llm_model=self._llm_model,
                system_instruction=self._system_instruction,
                history=self._history,
                user_text=frame.text,
                auth=self._auth,
                session_id=self._session_id,
                on_tool_event=_on_tool,
            ):
                sentences.append(sentence)
                await self.push_frame(TextFrame(text=sentence), FrameDirection.DOWNSTREAM)

        self._active_task = asyncio.create_task(_run())
        try:
            await self._active_task
        except asyncio.CancelledError:
            return
        finally:
            self._active_task = None

        if sentences:
            self._history.extend(
                [
                    {"role": "user", "content": frame.text},
                    {"role": "assistant", "content": " ".join(sentences).strip()},
                ]
            )
        await self.push_frame(TurnCompleteFrame(), FrameDirection.DOWNSTREAM)


class TtsProcessor(FrameProcessor):
    """Isolates TTS synthesis with immediate StartInterruptionFrame cancellation."""

    def __init__(
        self,
        *,
        synthesize_stream_fn: Callable[
            [str, Callable[[bytes, int], Awaitable[None]]], Awaitable[None]
        ],
    ) -> None:
        super().__init__(name="TtsProcessor")
        self._synthesize_stream = synthesize_stream_fn
        self.last_spoken_text = ""
        self.last_spoken_at = 0.0

    async def process_frame(self, frame: DataFrame, direction: FrameDirection) -> None:
        if not isinstance(frame, TextFrame):
            await self.push_frame(frame, direction)
            return

        await self.push_frame(
            TranscriptionFrame(text=frame.text, is_final=True, is_input=False),
            FrameDirection.DOWNSTREAM,
        )
        spoken = clean_text_for_tts(frame.text)
        if not spoken:
            return

        async def _on_pcm(pcm: bytes, sr: int) -> None:
            if pcm:
                await self.push_frame(
                    OutputAudioRawFrame(audio=pcm, sample_rate=sr),
                    FrameDirection.DOWNSTREAM,
                )

        self._active_task = asyncio.ensure_future(self._synthesize_stream(spoken, _on_pcm))
        try:
            await self._active_task
            self.last_spoken_text = f"{self.last_spoken_text} {spoken}".strip()[-1200:]
            self.last_spoken_at = time.monotonic()
        except asyncio.CancelledError:
            return
        finally:
            self._active_task = None


class TransportSinkProcessor(FrameProcessor):
    """Serializes downstream Aevora frames to WebSocket JSON or WebRTC tracks/DataChannel."""

    def __init__(
        self,
        *,
        send_json: Callable[[dict[str, Any]], Awaitable[None]],
        send_audio: Callable[[bytes, int], Awaitable[None]],
    ) -> None:
        super().__init__(name="TransportSinkProcessor")
        self._send_json = send_json
        self._send_audio = send_audio

    async def on_interrupt(self, frame: StartInterruptionFrame) -> None:
        await self._send_json({"type": "interrupted"})

    async def process_frame(self, frame: DataFrame, direction: FrameDirection) -> None:
        if isinstance(frame, OutputAudioRawFrame):
            await self._send_audio(frame.audio, frame.sample_rate)
        elif isinstance(frame, TranscriptionFrame):
            kind = "input_transcript" if frame.is_input else "output_transcript"
            await self._send_json({"type": kind, "text": frame.text})
        elif isinstance(frame, ToolEventFrame):
            await self._send_json(frame.payload)
        elif isinstance(frame, TrajectoryFrame):
            await self._send_json(
                {
                    "type": "trajectory",
                    "turnId": frame.turn_id,
                    "stage": frame.stage,
                    "event": frame.event,
                    **({"provider": frame.provider} if frame.provider else {}),
                    **({"model": frame.model} if frame.model else {}),
                    **({"durationMs": frame.duration_ms} if frame.duration_ms is not None else {}),
                    **({"detail": frame.detail} if frame.detail else {}),
                }
            )
        elif isinstance(frame, TurnCompleteFrame):
            payload: dict[str, Any] = {"type": "turn_complete"}
            if frame.metrics is not None:
                payload["metrics"] = frame.metrics
            await self._send_json(payload)
