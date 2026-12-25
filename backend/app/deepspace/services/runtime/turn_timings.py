"""Lightweight per-turn phase timing recorder for DeepSpace and Query."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass
class SpanTiming:
    name: str
    duration_ms: float


@dataclass
class TurnTimer:
    """Collects per-phase durations in milliseconds for one assistant turn."""

    _started_at: float = field(default_factory=time.perf_counter)
    _spans: list[SpanTiming] = field(default_factory=list)

    @contextmanager
    def phase(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self._spans.append(SpanTiming(name=name, duration_ms=round(elapsed_ms, 2)))

    def record(self, name: str, duration_ms: float) -> None:
        self._spans.append(SpanTiming(name=name, duration_ms=round(max(0.0, duration_ms), 2)))

    def total_ms(self) -> float:
        return round((time.perf_counter() - self._started_at) * 1000.0, 2)

    def to_dict(self) -> dict[str, object]:
        phases: dict[str, float] = {}
        for span in self._spans:
            phases[span.name] = round(phases.get(span.name, 0.0) + span.duration_ms, 2)
        return {
            "total_ms": self.total_ms(),
            "phases_ms": phases,
            "span_count": len(self._spans),
        }
