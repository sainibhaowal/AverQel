"""Native WebRTC audio & DataChannel transport for Aevora (with WebSocket fallback)."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def is_webrtc_available() -> bool:
    """Return True when native WebRTC (aiortc + av) is installed in the runtime."""
    return (
        importlib.util.find_spec("aiortc") is not None
        and importlib.util.find_spec("av") is not None
    )


class WebRtcOfferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sdp: str = Field(..., min_length=1, max_length=65536)
    type: str = Field(default="offer", pattern="^(offer)$")
    session_id: uuid.UUID | None = None


@dataclass(slots=True)
class WebRtcSession:
    """Tracks one active browser RTCPeerConnection + audio/data queues."""

    peer_id: str
    pc: Any
    audio_out_queue: asyncio.Queue[tuple[bytes, int]] = field(default_factory=asyncio.Queue)
    data_channel: Any | None = None

    async def send_json(self, payload: dict[str, Any]) -> bool:
        if self.data_channel is not None and getattr(self.data_channel, "readyState", "") == "open":
            self.data_channel.send(json.dumps(payload))
            return True
        return False

    async def send_audio(self, pcm_bytes: bytes, sample_rate: int = 24000) -> None:
        if pcm_bytes:
            await self.audio_out_queue.put((pcm_bytes, sample_rate))

    async def close(self) -> None:
        close_fn = getattr(self.pc, "close", None)
        if callable(close_fn):
            await close_fn()


class WebRtcSessionRegistry:
    """In-process registry for active native WebRTC peer sessions."""

    def __init__(self) -> None:
        self._sessions: dict[str, WebRtcSession] = {}

    def register(self, session: WebRtcSession) -> None:
        self._sessions[session.peer_id] = session

    def get(self, peer_id: str) -> WebRtcSession | None:
        return self._sessions.get(peer_id)

    async def remove(self, peer_id: str) -> None:
        session = self._sessions.pop(peer_id, None)
        if session is not None:
            await session.close()


_WEBRTC_REGISTRY = WebRtcSessionRegistry()


def get_webrtc_registry() -> WebRtcSessionRegistry:
    return _WEBRTC_REGISTRY


async def negotiate_webrtc_offer(
    *,
    sdp: str,
    sdp_type: str = "offer",
    on_pcm_in: Any = None,
) -> dict[str, str]:
    """Accept a browser WebRTC SDP offer and return an SDP answer + peer_id."""
    if not is_webrtc_available():
        raise RuntimeError(
            "Native WebRTC audio transport requires aiortc and av in this environment; "
            "using WebSocket PCM fallback."
        )

    aiortc = importlib.import_module("aiortc")
    rtc_peer_connection = aiortc.RTCPeerConnection
    rtc_session_description = aiortc.RTCSessionDescription

    pc = rtc_peer_connection()
    peer_id = uuid.uuid4().hex
    session = WebRtcSession(peer_id=peer_id, pc=pc)
    _WEBRTC_REGISTRY.register(session)

    def _on_datachannel(channel: Any) -> None:
        session.data_channel = channel

    def _on_track(track: Any) -> None:
        if getattr(track, "kind", "") != "audio" or on_pcm_in is None:
            return

        async def _consume() -> None:
            while True:
                try:
                    frame = await track.recv()
                    pcm = frame.to_ndarray().tobytes()
                    await on_pcm_in(pcm)
                except Exception:
                    break

        asyncio.create_task(_consume())

    async def _on_state_change() -> None:
        if getattr(pc, "connectionState", "") in {"failed", "closed", "disconnected"}:
            await _WEBRTC_REGISTRY.remove(peer_id)

    pc.on("datachannel", _on_datachannel)
    pc.on("track", _on_track)
    pc.on("connectionstatechange", _on_state_change)

    await pc.setRemoteDescription(rtc_session_description(sdp=sdp, type=sdp_type))
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)
    return {
        "peer_id": peer_id,
        "sdp": pc.localDescription.sdp,
        "type": pc.localDescription.type,
    }
