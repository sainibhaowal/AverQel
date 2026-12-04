"""Native standardized frame definitions for Aevora's internal voice pipeline."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

_FRAME_SEQ = itertools.count(1)


class FrameDirection(str, Enum):
    DOWNSTREAM = "downstream"
    UPSTREAM = "upstream"


@dataclass(slots=True)
class Frame:
    """Base unit flowing between isolated Aevora pipeline processors."""

    id: int = field(default_factory=lambda: next(_FRAME_SEQ), init=False)
    metadata: dict[str, Any] = field(default_factory=dict, kw_only=True)


@dataclass(slots=True)
class SystemFrame(Frame):
    """High-priority control frame processed immediately, bypassing data queues."""


@dataclass(slots=True)
class DataFrame(Frame):
    """Ordered media, transcript, or event frame processed in FIFO order."""


@dataclass(slots=True)
class StartFrame(SystemFrame):
    audio_in_sample_rate: int = 16000
    audio_out_sample_rate: int = 24000


@dataclass(slots=True)
class CancelFrame(SystemFrame):
    reason: str = "pipeline_stopped"


@dataclass(slots=True)
class StartInterruptionFrame(SystemFrame):
    reason: str = "barge_in"


@dataclass(slots=True)
class StopInterruptionFrame(SystemFrame):
    pass


@dataclass(slots=True)
class PlaybackStateFrame(SystemFrame):
    active: bool = False


@dataclass(slots=True)
class InputAudioRawFrame(DataFrame):
    audio: bytes
    sample_rate: int = 16000
    num_channels: int = 1


@dataclass(slots=True)
class OutputAudioRawFrame(DataFrame):
    audio: bytes
    sample_rate: int = 24000
    num_channels: int = 1


@dataclass(slots=True)
class SpeechSegmentFrame(DataFrame):
    audio: bytes
    sample_rate: int = 16000


@dataclass(slots=True)
class TranscriptionFrame(DataFrame):
    text: str
    is_final: bool = True
    is_input: bool = True


@dataclass(slots=True)
class TextFrame(DataFrame):
    text: str


@dataclass(slots=True)
class ToolEventFrame(DataFrame):
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TrajectoryFrame(DataFrame):
    turn_id: int
    stage: str
    event: str
    provider: str | None = None
    model: str | None = None
    duration_ms: int | None = None
    detail: str | None = None


@dataclass(slots=True)
class MetricsFrame(DataFrame):
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TurnCompleteFrame(DataFrame):
    metrics: dict[str, Any] | None = None
