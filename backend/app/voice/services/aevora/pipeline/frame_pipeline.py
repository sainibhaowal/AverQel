"""Native isolated FrameProcessor & FramePipeline runtime for Aevora."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from app.voice.services.aevora.core.frames import (
    CancelFrame,
    DataFrame,
    Frame,
    FrameDirection,
    StartFrame,
    StartInterruptionFrame,
    SystemFrame,
)


class FrameProcessor:
    """Base processor with FIFO DataFrame queue and immediate SystemFrame handling."""

    def __init__(self, *, name: str | None = None) -> None:
        self.name = name or type(self).__name__
        self._prev: FrameProcessor | None = None
        self._next: FrameProcessor | None = None
        self._queue: asyncio.Queue[tuple[Frame, FrameDirection]] = asyncio.Queue()
        self._worker_task: asyncio.Task[None] | None = None
        self._active_task: asyncio.Task[Any] | None = None
        self._cancelled = False

    def link(self, next_processor: FrameProcessor) -> FrameProcessor:
        self._next = next_processor
        next_processor._prev = self
        return next_processor

    async def start(self) -> None:
        self._cancelled = False
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._run_queue(), name=f"aevora-{self.name}")

    async def stop(self) -> None:
        self._cancelled = True
        self._cancel_active_task()
        self._drain_queue()
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._worker_task
        self._worker_task = None

    def _cancel_active_task(self) -> None:
        if self._active_task and not self._active_task.done():
            self._active_task.cancel()
        self._active_task = None

    def _drain_queue(self) -> int:
        dropped = 0
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                dropped += 1
            except asyncio.QueueEmpty:
                break
        return dropped

    async def push_frame(
        self,
        frame: Frame,
        direction: FrameDirection = FrameDirection.DOWNSTREAM,
    ) -> None:
        target = self._next if direction == FrameDirection.DOWNSTREAM else self._prev
        if target is None:
            return
        await target.queue_frame(frame, direction)

    async def queue_frame(
        self,
        frame: Frame,
        direction: FrameDirection = FrameDirection.DOWNSTREAM,
    ) -> None:
        if isinstance(frame, SystemFrame):
            await self._handle_system_frame(frame, direction)
            return
        if not self._cancelled:
            await self._queue.put((frame, direction))

    async def _handle_system_frame(
        self,
        frame: SystemFrame,
        direction: FrameDirection,
    ) -> None:
        if isinstance(frame, StartInterruptionFrame):
            self._cancel_active_task()
            self._drain_queue()
            await self.on_interrupt(frame)
        elif isinstance(frame, CancelFrame):
            self._cancelled = True
            self._cancel_active_task()
            self._drain_queue()
            await self.on_cancel(frame)
        elif isinstance(frame, StartFrame):
            await self.on_start(frame)
        await self.process_system_frame(frame, direction)
        await self.push_frame(frame, direction)

    async def _run_queue(self) -> None:
        try:
            while not self._cancelled:
                frame, direction = await self._queue.get()
                if isinstance(frame, DataFrame):
                    await self.process_frame(frame, direction)
        except asyncio.CancelledError:
            raise

    async def on_start(self, frame: StartFrame) -> None:
        return None

    async def on_interrupt(self, frame: StartInterruptionFrame) -> None:
        return None

    async def on_cancel(self, frame: CancelFrame) -> None:
        return None

    async def process_system_frame(
        self,
        frame: SystemFrame,
        direction: FrameDirection,
    ) -> None:
        return None

    async def process_frame(
        self,
        frame: DataFrame,
        direction: FrameDirection,
    ) -> None:
        await self.push_frame(frame, direction)


class FramePipeline:
    """Connects ordered FrameProcessors and manages lifecycle & control propagation."""

    def __init__(self, processors: list[FrameProcessor]) -> None:
        if not processors:
            raise ValueError("FramePipeline requires at least one processor.")
        self.processors = list(processors)
        for left, right in zip(self.processors, self.processors[1:], strict=False):
            left.link(right)

    @property
    def entry(self) -> FrameProcessor:
        return self.processors[0]

    async def start(
        self, *, audio_in_sample_rate: int = 16000, audio_out_sample_rate: int = 24000
    ) -> None:
        for proc in self.processors:
            await proc.start()
        await self.entry.queue_frame(
            StartFrame(
                audio_in_sample_rate=audio_in_sample_rate,
                audio_out_sample_rate=audio_out_sample_rate,
            ),
            FrameDirection.DOWNSTREAM,
        )

    async def send(
        self,
        frame: Frame,
        direction: FrameDirection = FrameDirection.DOWNSTREAM,
    ) -> None:
        await self.entry.queue_frame(frame, direction)

    async def interrupt(self, reason: str = "barge_in") -> None:
        await self.entry.queue_frame(
            StartInterruptionFrame(reason=reason),
            FrameDirection.DOWNSTREAM,
        )

    async def stop(self, reason: str = "pipeline_stopped") -> None:
        await self.entry.queue_frame(
            CancelFrame(reason=reason),
            FrameDirection.DOWNSTREAM,
        )
        for proc in reversed(self.processors):
            await proc.stop()
