"""PCM16/WAV conversion and RMS VAD buffer helpers for Aevora."""

from __future__ import annotations

import io
import re
import struct
import wave
from array import array
from collections import deque


def _pcm16_rms(pcm_bytes: bytes) -> float:
    if len(pcm_bytes) < 2:
        return 0.0
    samples = array("h")
    samples.frombytes(pcm_bytes[: len(pcm_bytes) - (len(pcm_bytes) % 2)])
    if not samples:
        return 0.0
    total = sum(s * s for s in samples)
    return float((total / len(samples)) ** 0.5)


class _PipelineVadBuffer:
    """Buffer PCM utterances and end them after continuous silence frames."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.preroll: deque[bytes] = deque(maxlen=4)
        self.active = False
        self.last_speech = 0.0
        self.output_playing = False

    def set_output_playing(self, active: bool) -> None:
        if active and not self.output_playing:
            self.buffer.clear()
            self.preroll.clear()
            self.active = False
            self.last_speech = 0.0
        self.output_playing = active

    def push(self, pcm_bytes: bytes, *, rms: float, now: float) -> bytes | None:
        if self.output_playing:
            return None
        if rms >= 160.0:
            if not self.active:
                for chunk in self.preroll:
                    self.buffer.extend(chunk)
                self.preroll.clear()
            self.active = True
            self.last_speech = now
            self.buffer.extend(pcm_bytes)
            return None

        if not self.active:
            self.preroll.append(pcm_bytes)
            return None

        # AudioWorklet keeps sending PCM during silence, so check the end-of-
        # utterance threshold on each quiet frame instead of waiting for a
        # WebSocket receive timeout that may never occur.
        self.buffer.extend(pcm_bytes)
        return self.flush_if_silent(now=now)

    def flush_if_silent(self, *, now: float) -> bytes | None:
        if self.output_playing or not self.active or now - self.last_speech < 0.75:
            return None
        utterance = bytes(self.buffer)
        self.buffer.clear()
        self.active = False
        self.last_speech = 0.0
        return utterance

    def interrupt(self, pcm_bytes: bytes, *, now: float) -> None:
        if self.output_playing:
            return
        self.buffer.clear()
        self.preroll.clear()
        self.buffer.extend(pcm_bytes)
        self.active = True
        self.last_speech = now


def _wav_bytes_to_pcm16(wav_bytes: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        return wf.readframes(wf.getnframes()), wf.getframerate()


def _pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1) -> bytes:
    """Wrap raw signed 16-bit little-endian PCM in a minimal RIFF/WAVE header."""
    data_size = len(pcm_bytes)
    byte_rate = sample_rate * channels * 2
    block_align = channels * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        16,
        b"data",
        data_size,
    )
    return header + pcm_bytes


def _parse_pcm_sample_rate(mime_type: str | None, default: int = 24000) -> int:
    if not mime_type:
        return default
    match = re.search(r"rate=(\d+)", mime_type, flags=re.IGNORECASE)
    if not match:
        return default
    try:
        rate = int(match.group(1))
        return rate if 8000 <= rate <= 96000 else default
    except ValueError:
        return default
