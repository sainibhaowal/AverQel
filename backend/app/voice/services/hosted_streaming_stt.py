"""Real-time WebSocket streaming STT sessions for hosted voice providers (Deepgram & Cartesia)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any
from urllib.parse import urlencode, urlparse

import websockets

logger = logging.getLogger(__name__)

HOSTED_STREAMING_STT_PROVIDERS = frozenset({"deepgram", "cartesia"})


def parse_hosted_stt_message(provider_type: str, raw_payload: str) -> list[tuple[str, str]]:
    """Parse an upstream Deepgram or Cartesia STT WebSocket frame into (kind, text) events."""
    try:
        data = json.loads(raw_payload)
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []

    if provider_type == "deepgram":
        channel = data.get("channel") or {}
        alts = channel.get("alternatives") if isinstance(channel, dict) else None
        transcript = ""
        if isinstance(alts, list) and alts and isinstance(alts[0], dict):
            transcript = str(alts[0].get("transcript") or "").strip()
        if not transcript:
            return []
        is_final = bool(data.get("is_final") or data.get("speech_final"))
        return [("final" if is_final else "interim", transcript)]

    if provider_type == "cartesia":
        transcript = str(data.get("text") or data.get("transcript") or "").strip()
        if not transcript:
            return []
        is_final = bool(data.get("is_final") or data.get("done"))
        return [("final" if is_final else "interim", transcript)]

    return []


def build_hosted_stt_ws_config(
    *,
    provider_type: str,
    api_key: str | None,
    base_url: str,
    stt_model: str | None,
    pause_ms: int = 650,
) -> tuple[str, dict[str, str]]:
    """Return (ws_url, headers) for a hosted streaming STT WebSocket connection."""
    if provider_type == "deepgram":
        raw_base = (base_url or "https://api.deepgram.com/v1").rstrip("/")
        parsed = urlparse(raw_base)
        scheme = "wss" if parsed.scheme in {"https", "wss", ""} else "ws"
        host = parsed.netloc or "api.deepgram.com"
        path = parsed.path.rstrip("/")
        listen_path = f"{path}/listen" if path.endswith("/v1") else f"{path}/v1/listen"
        query = urlencode(
            {
                "model": stt_model or "nova-3",
                "encoding": "linear16",
                "sample_rate": "16000",
                "channels": "1",
                "interim_results": "true",
                "smart_format": "true",
                "endpointing": str(max(250, min(1800, pause_ms))),
            }
        )
        return f"{scheme}://{host}{listen_path}?{query}", {
            "Authorization": f"Token {api_key or ''}"
        }

    if provider_type == "cartesia":
        raw_base = (base_url or "https://api.cartesia.ai").rstrip("/")
        parsed = urlparse(raw_base)
        scheme = "wss" if parsed.scheme in {"https", "wss", ""} else "ws"
        host = parsed.netloc or "api.cartesia.ai"
        query = urlencode(
            {
                "model": stt_model or "ink-whisper",
                "encoding": "pcm_s16le",
                "sample_rate": "16000",
            }
        )
        return (
            f"{scheme}://{host}/stt/ws?{query}",
            {
                "Authorization": f"Bearer {api_key or ''}",
                "Cartesia-Version": "2025-04-16",
            },
        )

    raise ValueError(f"Unsupported hosted streaming STT provider: {provider_type}")


class HostedStreamingSttSession:
    """Async WebSocket streaming STT client emitting ('interim'|'final', text) events."""

    def __init__(
        self,
        *,
        provider_type: str,
        api_key: str | None,
        base_url: str,
        stt_model: str | None,
        pause_ms: int = 650,
    ) -> None:
        self.provider_type = provider_type
        self._ws_url, self._headers = build_hosted_stt_ws_config(
            provider_type=provider_type,
            api_key=api_key,
            base_url=base_url,
            stt_model=stt_model,
            pause_ms=pause_ms,
        )
        self._ws: Any = None
        self._reader_task: asyncio.Task[None] | None = None
        self._events: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._failed = False
        self.failure_reason: str | None = None

    @property
    def active(self) -> bool:
        return self._ws is not None and not self._failed

    async def connect(self) -> bool:
        try:
            self._ws = await asyncio.wait_for(
                websockets.connect(self._ws_url, additional_headers=self._headers),
                timeout=6.0,
            )
            self._reader_task = asyncio.create_task(self._read_loop())
            return True
        except Exception as exc:  # noqa: BLE001
            self.failure_reason = f"{type(exc).__name__}: {exc}"
            logger.warning("Hosted streaming STT (%s) could not connect", self.provider_type)
            self._failed = True
            self._ws = None
            return False

    async def _read_loop(self) -> None:
        try:
            async for raw in self._ws:
                if isinstance(raw, str):
                    for evt in parse_hosted_stt_message(self.provider_type, raw):
                        await self._events.put(evt)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self.failure_reason = f"{type(exc).__name__}: {exc}"
            logger.warning("Hosted streaming STT (%s) stream ended", self.provider_type)
            self._failed = True

    async def feed_pcm16(self, pcm_bytes: bytes) -> list[tuple[str, str]]:
        if self._ws is None or self._failed:
            return []
        try:
            await self._ws.send(pcm_bytes)
        except Exception as exc:  # noqa: BLE001
            self.failure_reason = f"{type(exc).__name__}: {exc}"
            logger.warning("Hosted streaming STT (%s) audio send failed", self.provider_type)
            self._failed = True
            return []
        return self.drain_events()

    def drain_events(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        while not self._events.empty():
            try:
                out.append(self._events.get_nowait())
            except asyncio.QueueEmpty:
                break
        return out

    async def close(self) -> None:
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader_task
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.close()
            self._ws = None
