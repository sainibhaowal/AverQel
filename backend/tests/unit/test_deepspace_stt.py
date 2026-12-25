from __future__ import annotations

import json
import struct
import uuid
from pathlib import Path

import pytest

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.deepspace.api import stt as stt_api
from app.deepspace.services.voice.stt_service import (
    StreamingSttSession,
    SttUnavailableError,
    pcm16_bytes_to_float32,
    resolve_stt_model_files,
)

pytestmark = pytest.mark.unit_no_db


class _FakeStream:
    def __init__(self) -> None:
        self.chunks: list[tuple[int, int]] = []
        self.finished = False

    def accept_waveform(self, sample_rate: int, samples: object) -> None:
        self.chunks.append((sample_rate, len(samples)))  # type: ignore[arg-type]

    def input_finished(self) -> None:
        self.finished = True


class _FakeRecognizer:
    def __init__(self, responses: list[tuple[str, bool]]) -> None:
        self._responses = list(responses)
        self._ready_calls = 0
        self.resets = 0

    def create_stream(self) -> _FakeStream:
        return _FakeStream()

    def is_ready(self, stream: _FakeStream) -> bool:
        if self._ready_calls < len(self._responses):
            return True
        return False

    def decode_stream(self, stream: _FakeStream) -> None:
        self._ready_calls += 1

    def get_result(self, stream: _FakeStream) -> str:
        idx = min(max(self._ready_calls - 1, 0), len(self._responses) - 1)
        return self._responses[idx][0] if self._responses else ""

    def is_endpoint(self, stream: _FakeStream) -> bool:
        idx = min(max(self._ready_calls - 1, 0), len(self._responses) - 1)
        return self._responses[idx][1] if self._responses else False

    def reset(self, stream: _FakeStream) -> None:
        self.resets += 1


def test_resolve_stt_model_files_prefers_int8(tmp_path: Path) -> None:
    model_dir = tmp_path / "stt" / "zipformer-test"
    model_dir.mkdir(parents=True)
    for name in (
        "encoder-epoch-1.onnx",
        "encoder-epoch-1.int8.onnx",
        "decoder-epoch-1.onnx",
        "joiner-epoch-1.int8.onnx",
        "tokens.txt",
    ):
        (model_dir / name).write_bytes(b"test")

    resolved = resolve_stt_model_files(tmp_path)
    assert resolved.model_dir == model_dir
    assert resolved.encoder.name == "encoder-epoch-1.int8.onnx"
    assert resolved.decoder.name == "decoder-epoch-1.onnx"
    assert resolved.joiner.name == "joiner-epoch-1.int8.onnx"
    assert resolved.tokens.name == "tokens.txt"


def test_resolve_stt_model_files_raises_when_missing(tmp_path: Path) -> None:
    with pytest.raises(SttUnavailableError):
        resolve_stt_model_files(tmp_path)


def test_resolve_stt_model_files_honors_selected_streaming_model(tmp_path: Path) -> None:
    for model_name in ("zipformer-first", "streaming-selected"):
        model_dir = tmp_path / "stt" / model_name
        model_dir.mkdir(parents=True)
        for file_name in ("encoder.onnx", "decoder.onnx", "joiner.onnx", "tokens.txt"):
            (model_dir / file_name).write_bytes(b"test")

    selected = resolve_stt_model_files(tmp_path, model_id="streaming-selected")
    assert selected.model_dir.name == "streaming-selected"
    assert resolve_stt_model_files(tmp_path, model_id="sherpa-zipformer-en").model_dir.name == (
        "zipformer-first"
    )

    with pytest.raises(SttUnavailableError, match="Selected streaming STT model"):
        resolve_stt_model_files(tmp_path, model_id="missing-model")


def test_streaming_stt_resolver_never_selects_nemo_fastconformer(tmp_path: Path) -> None:
    for model_name in (
        "sherpa-onnx-nemo-fast-conformer-transducer-en-de-es-fr",
        "sherpa-onnx-streaming-zipformer-en-kroko",
    ):
        model_dir = tmp_path / "stt" / model_name
        model_dir.mkdir(parents=True)
        for file_name in ("encoder.onnx", "decoder.onnx", "joiner.onnx", "tokens.txt"):
            (model_dir / file_name).write_bytes(b"test")

    resolved = resolve_stt_model_files(tmp_path)
    assert resolved.model_dir.name == "sherpa-onnx-streaming-zipformer-en-kroko"


def test_pcm16_bytes_to_float32_normalizes_and_handles_edges() -> None:
    assert len(pcm16_bytes_to_float32(b"")) == 0
    assert len(pcm16_bytes_to_float32(b"\x01")) == 0

    raw = struct.pack("<3h", 0, 16384, -32768)
    samples = pcm16_bytes_to_float32(raw)
    assert len(samples) == 3
    assert samples[0] == pytest.approx(0.0, abs=1e-5)
    assert samples[1] == pytest.approx(0.5, abs=1e-4)
    assert samples[2] == pytest.approx(-1.0, abs=1e-5)


def test_streaming_stt_session_emits_interim_and_final_on_endpoint() -> None:
    recognizer = _FakeRecognizer(
        [
            ("hello", False),
            ("hello", False),
            ("hello world", True),
        ]
    )
    session = StreamingSttSession(recognizer)
    pcm = struct.pack("<2h", 1000, -1000)

    # All 3 responses are decoded in the first call because _FakeRecognizer drains all steps
    events = session.feed_pcm16(pcm)
    assert events == [("final", "hello world")]
    assert recognizer.resets == 1


def test_streaming_stt_session_deduplicates_interim_and_flushes() -> None:
    class _StepRecognizer(_FakeRecognizer):
        def __init__(self) -> None:
            super().__init__([("hello", False), ("hello", False), ("hello there", False)])
            self.step = 0

        def is_ready(self, stream: _FakeStream) -> bool:
            return self._ready_calls < self.step

    recognizer = _StepRecognizer()
    session = StreamingSttSession(recognizer)
    pcm = struct.pack("<2h", 1000, -1000)

    recognizer.step = 1
    assert session.feed_pcm16(pcm) == [("interim", "hello")]

    recognizer.step = 2
    assert session.feed_pcm16(pcm) == []

    recognizer.step = 3
    assert session.feed_pcm16(pcm) == [("interim", "hello there")]

    assert session.flush() == [("final", "hello there")]
    assert recognizer.resets == 1


@pytest.mark.asyncio
async def test_stt_ticket_issue_and_single_use_consume(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, str] = {}

    class _SyncRedis:
        def setex(self, key: str, ttl: int, value: str) -> None:
            store[key] = value

    class _AsyncRedis:
        async def eval(self, script: str, numkeys: int, key: str) -> str | None:
            return store.pop(key, None)

    monkeypatch.setattr(stt_api, "get_redis_client", lambda: _SyncRedis())

    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        permissions=frozenset({"deepspace:use"}),
        token_id="tok-1",
    )
    issued = stt_api.create_stt_ticket(auth)
    ticket = str(issued["ticket"])
    assert issued["expires_in_seconds"] == stt_api.STT_TICKET_TTL_SECONDS
    assert json.loads(store[f"{stt_api.STT_TICKET_PREFIX}{ticket}"])["user_id"] == str(auth.user_id)

    consumed = await stt_api._authenticate_stt_ticket(ticket, _AsyncRedis())
    assert consumed.user_id == auth.user_id
    assert consumed.tenant_id == auth.tenant_id

    with pytest.raises(ApiError) as exc_info:
        await stt_api._authenticate_stt_ticket(ticket, _AsyncRedis())
    assert exc_info.value.status_code == 401
