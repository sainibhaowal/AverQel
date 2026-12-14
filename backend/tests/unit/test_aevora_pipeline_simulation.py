"""Aevora-native Pipeline QA Simulation Harness (automated multi-turn WebSocket tests)."""

from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.providers.services.registry as registry_mod
import app.voice.api.aevora as aevora_api


def _build_simulated_app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    """Create an isolated FastAPI app mounting aevora router with deterministic mocks."""
    app = FastAPI()
    app.include_router(aevora_api.router, prefix="/api/v1")

    fake_auth = SimpleNamespace(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        permissions={"queries:run"},
    )

    async def _fake_auth(_ticket: str, _redis: Any) -> Any:
        return fake_auth

    monkeypatch.setattr(aevora_api, "_authenticate_voice_live_ticket", _fake_auth)
    monkeypatch.setattr(
        aevora_api, "_require_websocket_permissions", lambda _auth: None
    )

    async def _noop_aclose() -> None:
        return None

    monkeypatch.setattr(
        aevora_api.aioredis,
        "from_url",
        lambda *_a, **_kw: SimpleNamespace(aclose=_noop_aclose),
    )

    class _FakeSessionStore:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def build_voice_context_prompt(self, _sid: uuid.UUID) -> str:
            return ""

    @contextmanager
    def _fake_session_local():
        yield SimpleNamespace()

    stt_id = uuid.uuid4()
    llm_id = uuid.uuid4()
    configs = {
        stt_id: SimpleNamespace(
            id=stt_id,
            provider_type="groq",
            api_base_url="https://api.groq.com/openai/v1",
            auth_mode="api_key",
        ),
        llm_id: SimpleNamespace(
            id=llm_id,
            provider_type="lmstudio",
            default_chat_model="qwen2.5-7b-instruct",
            api_base_url="http://localhost:1234/v1",
            priority=100,
            metadata_json={},
        ),
    }

    class _FakeRepo:
        def __init__(self, _db: Any) -> None:
            pass

        def get_accessible_by_id(
            self, *, provider_config_id: uuid.UUID, **_kw: Any
        ) -> Any:
            return configs.get(provider_config_id)

    class _FakeSecrets:
        def __init__(self, _db: Any) -> None:
            pass

        def get_secret_value(self, **_kw: Any) -> str | None:
            return "test-key"

    monkeypatch.setattr(aevora_api, "SessionLocal", _fake_session_local)
    monkeypatch.setattr(aevora_api, "AevoraSessionStore", _FakeSessionStore)
    monkeypatch.setattr(aevora_api, "ProviderConfigsRepository", _FakeRepo)
    monkeypatch.setattr(aevora_api, "ProviderSecretService", _FakeSecrets)
    monkeypatch.setattr(
        app, "state", SimpleNamespace(stt_id=str(stt_id), llm_id=str(llm_id))
    )
    return app


def test_gemini_live_uses_current_fallback_model_and_normalizes_model_prefix() -> None:
    assert aevora_api._normalize_gemini_live_model(None) == "models/gemini-4-live"
    assert (
        aevora_api._normalize_gemini_live_model(
            "gemini-2.5-flash-native-audio-preview-12-2025"
        )
        == "models/gemini-2.5-flash-native-audio-preview-12-2025"
    )
    assert (
        aevora_api._normalize_gemini_live_model("models/gemini-4-live")
        == "models/gemini-4-live"
    )


@pytest.mark.unit_no_db
def test_aevora_pipeline_simulation_full_turn_with_tools_audio_and_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simulate a real WebSocket user-vs-Aevora turn with tool call, TTS audio, and telemetry."""
    app = _build_simulated_app(monkeypatch)
    turn_step = 0
    pipeline_requests: list[Any] = []

    class _SimulatedChatProvider:
        async def stream_generate_events(self, _req: Any):
            nonlocal turn_step
            pipeline_requests.append(_req)
            turn_step += 1
            if turn_step == 1:
                yield {
                    "type": "tool_calls_delta",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "sim_call_1",
                            "function": {
                                "name": "aevora_remember",
                                "arguments": '{"key":"city"}',
                            },
                        }
                    ],
                }
            else:
                yield {"type": "delta", "text": "**Got it**, I saved `Berlin`. "}
                yield {
                    "type": "delta",
                    "text": "See [forecast](https://example.com) next.",
                }

    async def _fake_exec_tool(
        name: str, args: dict[str, Any], **_kw: Any
    ) -> dict[str, Any]:
        return {"ok": True, "name": name, "args": args}

    spoken_texts: list[str] = []

    def _fake_stream_local_tts(*, text: str, on_chunk: Any, **_kw: Any) -> int:
        assert text
        spoken_texts.append(text)
        on_chunk(b"\x01\x00\x02\x00" * 8, 24000)
        return 24000

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _cand: _SimulatedChatProvider(),
    )
    monkeypatch.setattr(aevora_api, "execute_aevora_tool", _fake_exec_tool)
    monkeypatch.setattr(aevora_api, "stream_local_tts", _fake_stream_local_tts)
    monkeypatch.setattr(
        aevora_api, "get_local_tts_engine", lambda *_a, **_kw: (None, None)
    )

    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}&tts_model=kokoro-int8-en-v0_19"
    )
    with client.websocket_connect(ws_url) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["provider"] == "pipeline"

        ws.send_json({"type": "text", "text": "Remember my city is Berlin."})
        events: list[dict[str, Any]] = []
        while True:
            evt = ws.receive_json()
            events.append(evt)
            if evt["type"] == "turn_complete":
                break

    event_types = [e["type"] for e in events]
    assert pipeline_requests
    assert pipeline_requests[0].tool_choice == "auto"
    tool_schemas = pipeline_requests[0].tools
    assert isinstance(tool_schemas, list)
    assert all(
        schema.get("type") == "function" and isinstance(schema.get("function"), dict)
        for schema in tool_schemas
    )
    from app.providers.services.tool_definitions import unique_tool_definitions

    normalized_tools = unique_tool_definitions(tool_schemas)
    assert len(normalized_tools) == len(tool_schemas)
    assert any(
        tool["function"].get("name") == "web_search" for tool in normalized_tools
    )
    assert "interaction_status" in event_types
    assert "tool_call" in event_types
    assert "tool_result" in event_types
    assert "output_transcript" in event_types
    assert "audio" in event_types
    assert event_types[-1] == "turn_complete"

    metrics = events[-1]["metrics"]
    assert isinstance(metrics["llmFirstMs"], int)
    assert isinstance(metrics["ttsFirstMs"], int)
    assert isinstance(metrics["totalMs"], int)

    output_texts = [e["text"] for e in events if e["type"] == "output_transcript"]
    assert any("**Got it**" in t for t in output_texts)
    assert all(
        "**" not in s and "`" not in s and "https://" not in s for s in spoken_texts
    )
    assert any("Got it, I saved Berlin." in s for s in spoken_texts)
    assert any("See forecast next." in s for s in spoken_texts)


@pytest.mark.unit_no_db
def test_clean_text_for_tts_strips_markdown_and_code_blocks() -> None:
    """clean_text_for_tts removes Markdown formatting without touching snake_case identifiers."""
    from app.voice.services.pipeline_runtime import clean_text_for_tts

    raw = (
        "<think>internal reasoning</think>\n"
        "### Status Update\n"
        "- **Berlin** is `20C` for `my_var_name`.\n"
        "> Check [the docs](https://example.com/docs) or *try again*.\n"
        "```python\nprint('ignore me')\n```"
    )
    cleaned = clean_text_for_tts(raw)
    assert (
        cleaned
        == "Status Update Berlin is 20C for my_var_name. Check the docs or try again."
    )
    assert clean_text_for_tts("```json\n{}\n```") == ""


@pytest.mark.unit_no_db
def test_aevora_pipeline_streaming_local_stt_initializes_recognizer_and_barges_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Streaming local STT receives get_online_recognizer() and interrupts playback on voice."""
    app = _build_simulated_app(monkeypatch)
    created_streams: list[object] = []
    received_audio: list[float] = []

    class _FakeOnlineRecognizer:
        def __init__(self) -> None:
            self._decoded = False

        def create_stream(self) -> object:
            stream = SimpleNamespace(
                accept_waveform=lambda _rate, samples: received_audio.extend(samples),
                input_finished=lambda: None,
            )
            created_streams.append(stream)
            return stream

        def is_ready(self, _stream: object) -> bool:
            if not self._decoded:
                self._decoded = True
                return True
            return False

        def decode_stream(self, _stream: object) -> None:
            return None

        def get_result(self, _stream: object) -> str:
            return "stop talking"

        def is_endpoint(self, _stream: object) -> bool:
            return False

        def reset(self, _stream: object) -> None:
            self._decoded = False

    fake_recognizer = _FakeOnlineRecognizer()

    def _get_selected_recognizer(
        *, model_id: str | None = None
    ) -> _FakeOnlineRecognizer:
        assert model_id == "sherpa-zipformer-en"
        return fake_recognizer

    monkeypatch.setattr(aevora_api, "get_online_recognizer", _get_selected_recognizer)
    monkeypatch.setattr(
        aevora_api, "get_local_tts_engine", lambda *_a, **_kw: (None, None)
    )

    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={aevora_api.BUILTIN_LOCAL_STT_PROVIDER_ID}&stt_model=sherpa-zipformer-en"
        f"&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}&tts_model=kokoro-int8-en-v0_19"
    )
    with client.websocket_connect(ws_url) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert len(created_streams) == 1

        # Simulate active TTS playback: silence/echo frames are ignored, sustained speech frames barge in.
        ws.send_json({"type": "pipeline_playback", "active": True})
        ws.send_bytes(b"\x00\x00" * 160)
        ws.send_bytes(b"\x10\x20" * 160)
        ws.send_bytes(b"\x10\x20" * 160)

        observed: list[dict[str, Any]] = []
        while True:
            event = ws.receive_json()
            observed.append(event)
            if event.get("type") == "live_interim":
                break

    assert any(
        event.get("type") == "trajectory"
        and event.get("stage") == "vad"
        and event.get("event") == "barge_in"
        for event in observed
    )
    assert {"type": "interrupted"} in observed
    assert observed[-1] == {"type": "live_interim", "text": "stop talking"}
    assert len(received_audio) == 480
    assert received_audio[:160] == [0.0] * 160
    assert any(
        event.get("type") == "trajectory" and event.get("event") == "audio_received"
        for event in observed
    )


@pytest.mark.unit_no_db
def test_aevora_pipeline_backup_failover_and_trajectory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Primary LLM/TTS failure switches to configured backup providers and logs trajectory."""
    app = _build_simulated_app(monkeypatch)
    call_count = 0

    class _FailingThenBackupChatProvider:
        def __init__(self, fail: bool) -> None:
            self._fail = fail

        async def stream_generate_events(self, _req: Any):
            if self._fail:
                raise RuntimeError("primary llm timeout")
            yield {"type": "delta", "text": "Backup brain answered cleanly."}

    def _select_provider(_self: Any, cand: Any) -> Any:
        nonlocal call_count
        call_count += 1
        return _FailingThenBackupChatProvider(fail=(call_count == 1))

    async def _fake_stream_tts(**kwargs: Any) -> None:
        if kwargs.get("tts_model") == "primary-bad-tts":
            raise RuntimeError("primary tts 503")
        await kwargs["on_pcm_chunk"](b"\x01\x00\x02\x00" * 10, 24000)

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        _select_provider,
    )
    monkeypatch.setattr(aevora_api, "_stream_hosted_tts_audio", _fake_stream_tts)

    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={app.state.stt_id}&tts_model=primary-bad-tts"
        f"&backup_llm_provider_id={app.state.llm_id}&backup_llm_model=backup-llm"
        f"&backup_tts_provider_id={app.state.stt_id}&backup_tts_model=backup-tts"
        f"&turn_pause_ms=900&barge_in_sensitivity=low"
    )
    with client.websocket_connect(ws_url) as ws:
        ready = ws.receive_json()
        assert ready["tuning"] == {"turnPauseMs": 900, "bargeInSensitivity": "low"}
        ws.send_json({"type": "text", "text": "Hello backup"})
        events: list[dict[str, Any]] = []
        while True:
            evt = ws.receive_json()
            events.append(evt)
            if evt["type"] == "turn_complete":
                break

    trajectories = [e for e in events if e["type"] == "trajectory"]
    assert any(t["stage"] == "llm" and t["event"] == "failover" for t in trajectories)
    assert any(t["stage"] == "llm" and t["event"] == "started" for t in trajectories)
    assert any(t["stage"] == "llm" and t["event"] == "complete" for t in trajectories)
    assert any(t["stage"] == "tts" and t["event"] == "failover" for t in trajectories)
    assert any(t["stage"] == "tts" and t["event"] == "started" for t in trajectories)
    assert any(t["stage"] == "tts" and t["event"] == "complete" for t in trajectories)
    assert any(t["stage"] == "turn" and t["event"] == "complete" for t in trajectories)
    metrics = events[-1]["metrics"]
    assert metrics["failovers"] == 2
    assert "backup-llm" in metrics["providersUsed"]["llm"]
    assert "backup-tts" in metrics["providersUsed"]["tts"]


@pytest.mark.unit_no_db
def test_pipeline_stage_failure_is_reported_and_redacts_provider_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Terminal provider errors identify their stage without exposing credential-like text."""
    app = _build_simulated_app(monkeypatch)

    class _BrokenChatProvider:
        async def stream_generate_events(self, _req: Any):
            raise RuntimeError(
                "request failed: https://provider.test/v1?key=key-super-secret-value"
            )
            yield  # pragma: no cover - make this an async generator

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _candidate: _BrokenChatProvider(),
    )
    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}"
    )

    with client.websocket_connect(ws_url) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "text", "text": "Diagnose this pipeline"})
        events: list[dict[str, Any]] = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "turn_complete":
                break

    error = next(event for event in events if event["type"] == "error")
    trajectories = [event for event in events if event["type"] == "trajectory"]
    failure = next(
        event
        for event in trajectories
        if event["stage"] == "llm" and event["event"] == "failed"
    )
    assert error["stage"] == "llm"
    assert error["provider"] == "lmstudio"
    assert "key-super-secret-value" not in error["message"]
    assert "key-super-secret-value" not in failure["detail"]
    assert any(
        event["stage"] == "stt" and event["event"] == "ready" for event in trajectories
    )
    assert any(
        event["stage"] == "llm" and event["event"] == "started"
        for event in trajectories
    )


@pytest.mark.unit_no_db
def test_safe_pipeline_error_detail_redacts_auth_header_and_limits_length() -> None:
    detail = aevora_api._safe_pipeline_error_detail(
        RuntimeError(
            "Authorization: Bearer abcdefghijklmnop https://host/path?token=secrettoken"
        )
    )
    assert "abcdefghijklmnop" not in detail
    assert "secrettoken" not in detail
    assert len(aevora_api._safe_pipeline_error_detail(RuntimeError("x" * 600))) == 480


@pytest.mark.unit_no_db
def test_local_streaming_stt_initialization_failure_is_labeled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_simulated_app(monkeypatch)

    def _fail_recognizer(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("Zipformer model files are missing")

    monkeypatch.setattr(aevora_api, "get_online_recognizer", _fail_recognizer)
    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={aevora_api.BUILTIN_LOCAL_STT_PROVIDER_ID}"
        f"&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}"
    )

    with client.websocket_connect(ws_url) as ws:
        assert ws.receive_json()["type"] == "ready"
        error = ws.receive_json()

    assert error["type"] == "error"
    assert error["stage"] == "stt"
    assert "Zipformer model files are missing" in error["message"]


@pytest.mark.unit_no_db
def test_pipeline_tts_terminal_failure_is_labeled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_simulated_app(monkeypatch)

    class _ChatProvider:
        async def stream_generate_events(self, _req: Any):
            yield {"type": "delta", "text": "This sentence must reach TTS."}

    async def _fail_tts(**_kwargs: Any) -> None:
        raise RuntimeError("TTS endpoint unavailable")

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _candidate: _ChatProvider(),
    )
    monkeypatch.setattr(aevora_api, "_stream_hosted_tts_audio", _fail_tts)
    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={app.state.stt_id}&tts_model=tts-test"
    )

    with client.websocket_connect(ws_url) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "text", "text": "Say something"})
        events: list[dict[str, Any]] = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "turn_complete":
                break

    error = next(event for event in events if event["type"] == "error")
    assert error["stage"] == "tts"
    assert error["provider"] == "groq"
    assert error["message"] == "Pipeline TTS failed: TTS endpoint unavailable"


@pytest.mark.unit_no_db
def test_pipeline_runtime_pause_and_barge_in_sensitivity_tuning() -> None:
    """turn_grace_delay scales with pause_ms and low sensitivity requires sustained speech."""
    from app.voice.services.pipeline_runtime import NeuralVadSession, turn_grace_delay

    assert turn_grace_delay("hello", pause_ms=1300) > turn_grace_delay(
        "hello", pause_ms=650
    )
    assert turn_grace_delay("hello", pause_ms=325) < turn_grace_delay(
        "hello", pause_ms=650
    )

    # Low sensitivity requires 3 consecutive frames >= 1100 RMS; high triggers on 2 frames >= 650.
    loud_frame = (900).to_bytes(2, "little", signed=True) * 160
    very_loud_frame = (1500).to_bytes(2, "little", signed=True) * 160
    low_vad = NeuralVadSession(models_root="/nonexistent", barge_in_sensitivity="low")
    high_vad = NeuralVadSession(models_root="/nonexistent", barge_in_sensitivity="high")

    assert high_vad.is_speech_detected(loud_frame) is False
    assert high_vad.is_speech_detected(loud_frame) is True
    assert low_vad.is_speech_detected(loud_frame) is False
    assert low_vad.is_speech_detected(very_loud_frame) is False
    assert low_vad.is_speech_detected(very_loud_frame) is False
    assert low_vad.is_speech_detected(very_loud_frame) is True

    class _FakeVAD:
        def __init__(self) -> None:
            self.accepted_samples = 0
            self.detected = False
            self.reset_count = 0

        def accept_waveform(self, samples: list[float]) -> None:
            self.accepted_samples += len(samples)
            self.detected = True

        def is_speech_detected(self) -> bool:
            return self.detected

        def empty(self) -> bool:
            return True

        def pop(self) -> None:
            return None

        def reset(self) -> None:
            self.reset_count += 1
            self.accepted_samples = 0
            self.detected = False

    neural_vad = NeuralVadSession(
        models_root="/nonexistent", barge_in_sensitivity="balanced"
    )
    fake_vad = _FakeVAD()
    neural_vad._vad = fake_vad
    # Faint echo (RMS=300 < 400 floor) must not trigger barge-in even if Silero fires.
    faint_echo = (300).to_bytes(2, "little", signed=True) * 1024
    assert neural_vad.is_speech_detected(faint_echo) is False
    assert neural_vad.is_speech_detected(faint_echo) is False
    # Real user speech (>= 400 RMS) requires 2 consecutive frames on balanced.
    real_speech = (500).to_bytes(2, "little", signed=True) * 1024
    assert neural_vad.is_speech_detected(real_speech) is False
    assert neural_vad.is_speech_detected(real_speech) is True
    assert fake_vad.accepted_samples == 4096
    assert neural_vad.take_barge_in_audio() == faint_echo * 2 + real_speech * 2
    assert fake_vad.reset_count == 1


@pytest.mark.unit_no_db
def test_build_aevora_system_identity_and_pipeline_assistant_name_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """build_aevora_system_identity sanitizes custom names and overrides pipeline prompt."""
    default_prompt = aevora_api.build_aevora_system_identity(None)
    assert "You are Aevora," in default_prompt
    assert "identify yourself as Aevora" in default_prompt

    custom_prompt = aevora_api.build_aevora_system_identity("Alex\n<script>")
    assert "You are Alexscript," in custom_prompt
    assert "identify yourself as Alexscript" in custom_prompt

    app = _build_simulated_app(monkeypatch)
    seen_system_prompts: list[str] = []

    class _PromptCaptureChatProvider:
        async def stream_generate_events(self, req: Any):
            msgs = getattr(req, "messages", None) or []
            seen_system_prompts.append(
                str((msgs[0] or {}).get("content", "") if msgs else "")
            )
            yield {"type": "delta", "text": "Hi, I am Charon."}

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _cand: _PromptCaptureChatProvider(),
    )
    monkeypatch.setattr(aevora_api, "stream_local_tts", lambda **_kw: 24000)
    monkeypatch.setattr(
        aevora_api, "get_local_tts_engine", lambda *_a, **_kw: (None, None)
    )

    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}&tts_model=kokoro-int8-en-v0_19"
        f"&assistant_name=Charon"
    )
    with client.websocket_connect(ws_url) as ws:
        ws.receive_json()
        ws.send_json({"type": "text", "text": "Who are you?"})
        while ws.receive_json()["type"] != "turn_complete":
            pass

    assert seen_system_prompts
    assert "You are Charon," in seen_system_prompts[0]
    assert "identify yourself as Charon" in seen_system_prompts[0]


@pytest.mark.unit_no_db
def test_smart_turn_linguistic_and_acoustic_prediction() -> None:
    """predict_end_of_turn combines linguistic completeness with trailing PCM energy decay."""
    from app.voice.services.pipeline_runtime import predict_end_of_turn

    complete = predict_end_of_turn("What is the weather in Berlin?", pause_ms=650)
    assert complete.is_complete is True
    assert complete.probability >= 0.85
    assert complete.wait_seconds == 0.20

    incomplete = predict_end_of_turn("I want to check the weather in", pause_ms=650)
    assert incomplete.is_complete is False
    assert incomplete.probability < 0.30
    assert incomplete.wait_seconds == 0.95

    loud_prev = (1200).to_bytes(2, "little", signed=True) * 3840
    quiet_tail = (150).to_bytes(2, "little", signed=True) * 1920
    decaying = predict_end_of_turn(
        "checking Berlin", pcm_tail=loud_prev + quiet_tail, pause_ms=650
    )
    sustained = predict_end_of_turn(
        "checking Berlin", pcm_tail=loud_prev + loud_prev[:3840], pause_ms=650
    )
    assert decaying.probability > sustained.probability
    assert "falling_energy" in decaying.reason
    assert "sustained_energy" in sustained.reason


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_stream_hosted_tts_audio_chunks_and_aligns_pcm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_stream_hosted_tts_audio streams even-aligned PCM16 chunks as HTTP bytes arrive."""

    class _FakeStreamResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        async def aiter_bytes(self, chunk_size: int = 4096):
            _ = chunk_size
            yield b"\x01\x00\x02"  # odd 3 bytes -> emits 2, carries 1
            yield b"\x00\x03\x00\x04\x00"  # +5 -> emits 6 bytes

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a: Any):
            return False

    class _FakeAsyncClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        def stream(self, _method: str, **_kw: Any):
            return _FakeStreamResp()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a: Any):
            return False

    monkeypatch.setattr(aevora_api.httpx, "AsyncClient", _FakeAsyncClient)
    received: list[tuple[bytes, int]] = []

    async def _on_chunk(data: bytes, sr: int) -> None:
        received.append((data, sr))

    await aevora_api._stream_hosted_tts_audio(
        provider_type="cartesia",
        api_key="k1",
        base_url="",
        tts_model="sonic-3",
        voice_name="Aoede",
        metadata={},
        text="Hello world.",
        on_pcm_chunk=_on_chunk,
    )
    assert len(received) == 2
    assert received[0] == (b"\x01\x00", 24000)
    assert received[1] == (b"\x02\x00\x03\x00\x04\x00", 24000)


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_stream_hosted_tts_audio_uses_gemini_tts_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gemini Live is a valid pipeline TTS provider and must use its audio generation API."""
    import base64

    request: dict[str, Any] = {}

    class _FakeResponse:
        status_code = 200
        text = ""

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/L16;rate=24000",
                                        "data": base64.b64encode(
                                            b"\x01\x00\x02\x00"
                                        ).decode(),
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

    class _FakeAsyncClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        async def post(self, url: str, **kwargs: Any) -> _FakeResponse:
            request.update(url=url, **kwargs)
            return _FakeResponse()

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *_a: Any) -> bool:
            return False

    monkeypatch.setattr(aevora_api.httpx, "AsyncClient", _FakeAsyncClient)
    received: list[tuple[bytes, int]] = []

    async def _on_chunk(data: bytes, sample_rate: int) -> None:
        received.append((data, sample_rate))

    await aevora_api._stream_hosted_tts_audio(
        provider_type="gemini_live",
        api_key="gemini-test-key",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        tts_model="gemini-2.5-flash-preview-tts",
        voice_name="Aoede",
        metadata={},
        text="Pipeline audio test.",
        on_pcm_chunk=_on_chunk,
    )

    assert request["url"].endswith(
        "/models/gemini-2.5-flash-preview-tts:generateContent"
    )
    assert request["params"] == {"key": "gemini-test-key"}
    assert request["json"]["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert received == [(b"\x01\x00\x02\x00", 24000)]


@pytest.mark.unit_no_db
def test_pipeline_reports_missing_provider_credential_before_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A disconnected cloud credential is reported as an STT setup error, not a dead stream."""
    from fastapi import WebSocketDisconnect

    app = _build_simulated_app(monkeypatch)
    monkeypatch.setattr(
        aevora_api.ProviderSecretService,
        "get_secret_value",
        lambda *_a, **_kw: None,
    )
    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}"
        f"&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}"
    )

    with client.websocket_connect(ws_url) as ws:
        event = ws.receive_json()
        assert event["type"] == "error"
        assert "Pipeline STT provider has no API key" in event["message"]
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


@pytest.mark.unit_no_db
def test_hosted_streaming_stt_parsing_and_pipeline_integration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HostedStreamingSttSession parses Deepgram/Cartesia frames and drives live_interim + smart_turn."""
    from app.voice.services.hosted_streaming_stt import (
        build_hosted_stt_ws_config,
        parse_hosted_stt_message,
    )

    dg_url, dg_headers = build_hosted_stt_ws_config(
        provider_type="deepgram",
        api_key="dg-key",
        base_url="",
        stt_model="nova-3",
        pause_ms=800,
    )
    assert dg_url.startswith("wss://api.deepgram.com/v1/listen?")
    assert "endpointing=800" in dg_url
    assert dg_headers["Authorization"] == "Token dg-key"

    assert parse_hosted_stt_message(
        "deepgram",
        json.dumps(
            {
                "channel": {"alternatives": [{"transcript": "hello world"}]},
                "is_final": True,
            }
        ),
    ) == [("final", "hello world")]
    assert parse_hosted_stt_message(
        "cartesia",
        json.dumps({"text": "checking", "is_final": False}),
    ) == [("interim", "checking")]

    app = _build_simulated_app(monkeypatch)
    app.state.stt_cfg_override = SimpleNamespace(
        id=app.state.stt_id, provider_type="deepgram", api_base_url=""
    )

    class _FakeHostedSession:
        def __init__(self, **_kw: Any) -> None:
            self.active = True

        async def connect(self) -> bool:
            return True

        async def feed_pcm16(self, _pcm: bytes) -> list[tuple[str, str]]:
            return [("final", "Hello from Deepgram?")]

        async def close(self) -> None:
            return None

    monkeypatch.setattr(aevora_api, "HostedStreamingSttSession", _FakeHostedSession)
    monkeypatch.setattr(
        aevora_api, "get_local_tts_engine", lambda *_a, **_kw: (None, None)
    )
    # Override repo lookup for deepgram stt
    orig_build = app

    client = TestClient(orig_build)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}"
    )
    # Swap stt provider type to deepgram via aevora_api.ProviderConfigsRepository
    orig_repo = aevora_api.ProviderConfigsRepository

    class _DeepgramRepo(orig_repo):  # type: ignore[misc,valid-type]
        def get_accessible_by_id(self, *, provider_config_id: Any, **_kw: Any):
            if str(provider_config_id) == str(app.state.stt_id):
                return SimpleNamespace(
                    id=app.state.stt_id,
                    provider_type="deepgram",
                    api_base_url="",
                    metadata_json={},
                    default_chat_model="",
                )
            return super().get_accessible_by_id(
                provider_config_id=provider_config_id, **_kw
            )

    monkeypatch.setattr(aevora_api, "ProviderConfigsRepository", _DeepgramRepo)

    with client.websocket_connect(ws_url) as ws:
        ws.receive_json()  # ready
        ws.send_bytes(b"\x01\x00" * 160)
        events: list[dict[str, Any]] = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event.get("type") == "live_interim":
                break

    assert any(
        event.get("type") == "trajectory"
        and event.get("stage") == "stt"
        and event.get("event") == "final"
        for event in events
    )
    assert any(
        event.get("type") == "trajectory" and event.get("event") == "smart_turn"
        for event in events
    )
    assert events[-1] == {"type": "live_interim", "text": "Hello from Deepgram?"}


@pytest.mark.unit_no_db
def test_streaming_stt_commits_turn_even_under_continuous_silence_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Continuous 16kHz silence frames from browser mic must not starve commit_deadline."""
    import time as time_mod

    app = _build_simulated_app(monkeypatch)
    emitted_once = False

    class _CommitFakeRecognizer:
        def create_stream(self) -> object:
            return SimpleNamespace(
                accept_waveform=lambda *_a: None, input_finished=lambda: None
            )

        def is_ready(self, _stream: object) -> bool:
            return False

        def decode_stream(self, _stream: object) -> None:
            return None

        def get_result(self, _stream: object) -> str:
            nonlocal emitted_once
            if not emitted_once:
                emitted_once = True
                return "Hello Aevora."
            return ""

        def is_endpoint(self, _stream: object) -> bool:
            return emitted_once

        def reset(self, _stream: object) -> None:
            return None

    class _SimpleChat:
        async def stream_generate_events(self, _req: Any):
            yield {"type": "delta", "text": "Hi there!"}

    monkeypatch.setattr(
        aevora_api, "get_online_recognizer", lambda *_a, **_kw: _CommitFakeRecognizer()
    )
    monkeypatch.setattr(
        aevora_api, "get_local_tts_engine", lambda *_a, **_kw: (None, None)
    )
    monkeypatch.setattr(aevora_api, "stream_local_tts", lambda **_kw: 24000)
    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _cand: _SimpleChat(),
    )

    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={aevora_api.BUILTIN_LOCAL_STT_PROVIDER_ID}&stt_model=sherpa-zipformer-en"
        f"&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}&tts_model=kokoro-int8-en-v0_19"
        f"&turn_pause_ms=250"
    )
    with client.websocket_connect(ws_url) as ws:
        ws.receive_json()  # ready
        ws.send_bytes(b"\x01\x00" * 160)
        # Keep sending continuous silence frames past the ~80ms commit deadline
        for _ in range(5):
            time_mod.sleep(0.05)
            ws.send_bytes(b"\x00\x00" * 160)

        events: list[dict[str, Any]] = []
        while True:
            evt = ws.receive_json()
            events.append(evt)
            if evt["type"] == "turn_complete":
                break

    assert any(
        e["type"] == "input_transcript" and e["text"] == "Hello Aevora." for e in events
    )
    assert any(
        e["type"] == "output_transcript" and "Hi there!" in e["text"] for e in events
    )


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_voice_error_close_is_attempted_when_error_frame_send_fails() -> None:
    """The close frame is still attempted when the browser cannot receive an error frame."""

    class _FailingWebSocket:
        def __init__(self) -> None:
            self.closed_with: tuple[int, str] | None = None

        async def send_json(self, _payload: dict[str, str]) -> None:
            raise RuntimeError("browser socket is already gone")

        async def close(self, *, code: int, reason: str) -> None:
            self.closed_with = (code, reason)

    websocket = _FailingWebSocket()
    await aevora_api._send_voice_error_and_close(
        websocket,  # type: ignore[arg-type]
        message="Provider failed",
        code=1011,
        reason="Aevora voice stream failed",
    )

    assert websocket.closed_with == (1011, "Aevora voice stream failed")


@pytest.mark.unit_no_db
def test_openai_live_upstream_clean_end_closes_browser_with_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A normal upstream EOF must not silently end the browser WebSocket handler."""
    from fastapi import WebSocketDisconnect

    app = _build_simulated_app(monkeypatch)
    provider_id = uuid.uuid4()
    monkeypatch.setattr(
        aevora_api,
        "_select_voice_provider",
        lambda *_a, **_kw: SimpleNamespace(
            id=provider_id,
            provider_type="openai_live",
            api_base_url="https://api.openai.com/v1",
            metadata_json={},
            enabled=True,
        ),
    )

    class _UpstreamSocket:
        def __init__(self) -> None:
            self.setup_events = iter(
                [
                    json.dumps({"type": "session.created"}),
                    json.dumps({"type": "session.updated"}),
                ]
            )

        async def recv(self) -> str:
            return next(self.setup_events)

        async def send(self, _payload: str) -> None:
            return None

        def __aiter__(self) -> _UpstreamSocket:
            return self

        async def __anext__(self) -> str:
            raise StopAsyncIteration

        async def close(self) -> None:
            return None

    async def _connect_upstream(*_args: Any, **_kwargs: Any) -> _UpstreamSocket:
        return _UpstreamSocket()

    monkeypatch.setattr(aevora_api.websockets, "connect", _connect_upstream)
    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&provider_id={provider_id}"
        "&model=gpt-realtime"
    )

    with client.websocket_connect(ws_url) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        error = ws.receive_json()
        assert error["type"] == "error"
        assert "closed its upstream connection unexpectedly" in error["message"]
        with pytest.raises(WebSocketDisconnect) as disconnect:
            ws.receive_json()

    assert disconnect.value.code == 1011


@pytest.mark.unit_no_db
def test_stt_hallucination_and_self_echo_guards() -> None:
    """Punctuation-only, high-no-speech Whisper hallucinations, quiet audio, and TTS echo are rejected."""
    from app.voice.services.pipeline_runtime import (
        has_sufficient_speech_energy,
        is_self_echo_transcript,
        is_whisper_silence_hallucination,
        sanitize_stt_transcript,
    )

    assert sanitize_stt_transcript("-") == ""
    assert sanitize_stt_transcript("...") == ""
    assert sanitize_stt_transcript("- *music*") == ""
    assert sanitize_stt_transcript("[BLANK_AUDIO]") == ""
    assert sanitize_stt_transcript("- *music* hi") == "hi"
    assert sanitize_stt_transcript("Thank you for watching.") == ""
    assert sanitize_stt_transcript("you") == ""
    assert sanitize_stt_transcript("Check my emails.") == "Check my emails."

    assert (
        is_whisper_silence_hallucination(
            {
                "text": "Thank you.",
                "segments": [
                    {"text": "Thank you.", "no_speech_prob": 0.85, "avg_logprob": -0.4}
                ],
            }
        )
        is True
    )
    assert (
        is_whisper_silence_hallucination(
            {
                "text": "- Hi.",
                "segments": [
                    {"text": "- Hi.", "no_speech_prob": 0.20, "avg_logprob": -1.35}
                ],
            }
        )
        is True
    )
    assert (
        is_whisper_silence_hallucination(
            {
                "text": "Thank you.",
                "segments": [
                    {"text": "Thank you.", "no_speech_prob": 0.05, "avg_logprob": -0.2}
                ],
            }
        )
        is False
    )

    assert (
        is_self_echo_transcript(
            "How can I help you today",
            "Hello! How can I help you today? Feel free to ask me anything.",
            elapsed_s=1.2,
        )
        is True
    )
    assert (
        is_self_echo_transcript(
            "How can I help you today",
            "Hello! How can I help you today? Feel free to ask me anything.",
            elapsed_s=6.0,
        )
        is False
    )
    assert (
        is_self_echo_transcript(
            "Check my calendar",
            "Hello! How can I help you today?",
            elapsed_s=0.5,
        )
        is False
    )

    quiet_pcm = (40).to_bytes(2, "little", signed=True) * 1024
    speech_pcm = (500).to_bytes(2, "little", signed=True) * 1024
    assert has_sufficient_speech_energy(quiet_pcm) is False
    assert has_sufficient_speech_energy(speech_pcm) is True


@pytest.mark.unit_no_db
def test_split_tts_chunks_and_alert_cleaning() -> None:
    """Long sentences split under 180 chars for Groq Orpheus and strip alert markers."""
    from app.voice.services.pipeline_runtime import clean_text_for_tts, split_tts_chunks

    cleaned = clean_text_for_tts("> [!NOTE]\n> If you have **documents**, let me know.")
    assert cleaned == "If you have documents, let me know."
    assert clean_text_for_tts("| --- | --- |") == ""
    assert clean_text_for_tts("...") == ""
    assert clean_text_for_tts("😊!") == ""

    long_text = (
        "What would you like to do next? For example, you could ask me to: "
        "1. Search for a specific file by name. 2. Create a new folder or save a new document. "
        "3. Check your connected apps like Gmail or Calendar."
    )
    chunks = split_tts_chunks(long_text, max_chars=180)
    assert len(chunks) >= 2
    assert all(len(c) <= 180 for c in chunks)
    assert "Gmail or Calendar." in chunks[-1]


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_stream_pipeline_preserves_raw_markdown_deltas_for_tables_and_callouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rich Markdown (tables, newlines, callouts) is preserved verbatim via on_text_delta."""
    import app.voice.api.aevora as aevora_api
    from app.providers.services.registry import ProviderRegistry
    from app.voice.services.pipeline_runtime import clean_text_for_tts

    md_chunks = [
        "## AI Market\n\n",
        "| Player | Update |\n",
        "| --- | --- |\n",
        "| OpenAI | GPT-5 released. |\n\n",
        "> [!NOTE]\n> Verify details.",
    ]

    class _FakeChatProvider:
        async def stream_generate_events(self, _req: Any):
            for part in md_chunks:
                yield {"type": "delta", "text": part}

    monkeypatch.setattr(
        ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda *_a, **_kw: _FakeChatProvider(),
    )
    provider = SimpleNamespace(
        id=uuid.uuid4(),
        provider_type="openai",
        default_chat_model="gpt-4o-mini",
        api_base_url="https://api.openai.com/v1",
        priority=100,
        metadata_json={},
    )
    raw_deltas: list[str] = []

    async def _on_delta(delta: str) -> None:
        raw_deltas.append(delta)

    tts_sentences = [
        s
        async for s in aevora_api._stream_pipeline_reply_sentences(
            settings=SimpleNamespace(),
            provider=provider,
            api_key="test-key",
            llm_model="gpt-4o-mini",
            system_instruction="You are Aevora.",
            history=[],
            user_text="Show market table",
            on_text_delta=_on_delta,
        )
    ]

    assert "".join(raw_deltas) == "".join(md_chunks)
    assert "\n| --- | --- |\n" in "".join(raw_deltas)
    assert len(tts_sentences) >= 1
    spoken = clean_text_for_tts(" ".join(tts_sentences))
    assert "---" not in spoken
    assert "[!NOTE]" not in spoken
    assert "GPT-5 released." in spoken


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_dual_output_stream_separates_spoken_narration_from_rich_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """<speak>...</speak> streams to narration+TTS while rich Markdown streams verbatim to display."""
    import app.voice.api.aevora as aevora_api
    from app.providers.services.registry import ProviderRegistry
    from app.voice.services.pipeline_runtime import DualOutputStreamChunker

    # 1. Verify DualOutputStreamChunker handles split tag boundaries and <think> blocks.
    chunker = DualOutputStreamChunker()
    chunks = [
        "<think>internal plan</think>",
        "<sp",
        "eak>I pulled the latest AI updates. ",
        "OpenAI launched GPT-5, and Google expanded AI Mode.</spe",
        "ak>\n\n## AI Market\n\n| Player | Update |\n| --- | --- |\n| OpenAI | GPT-5 |\n",
    ]
    narration_out: list[str] = []
    display_out: list[str] = []
    tts_out: list[str] = []
    for c in chunks:
        n, d, s = chunker.push(c)
        narration_out.append(n)
        display_out.append(d)
        tts_out.extend(s)
    n_end, d_end, s_end = chunker.flush()
    narration_out.append(n_end)
    display_out.append(d_end)
    tts_out.extend(s_end)

    full_narration = "".join(narration_out)
    full_display = "".join(display_out)
    assert (
        full_narration
        == "I pulled the latest AI updates. OpenAI launched GPT-5, and Google expanded AI Mode."
    )
    assert "## AI Market" in full_display
    assert "| Player | Update |\n| --- | --- |\n| OpenAI | GPT-5 |" in full_display
    assert "<speak>" not in full_display
    assert "internal plan" not in full_narration
    assert "GPT-5" in " ".join(tts_out)
    assert "| --- |" not in " ".join(tts_out)

    # 2. Verify fallback summary when a model outputs a Markdown table without <speak>.
    fallback_chunker = DualOutputStreamChunker()
    _, d1, s1 = fallback_chunker.push(
        "Here is the breakdown.\n\n| A | B |\n| --- | --- |\n| 1 | 2 |"
    )
    n2, d2, s2 = fallback_chunker.flush()
    assert "| A | B |" in (d1 + d2)
    assert n2 == ""
    assert s1 == []
    assert len(s2) == 1
    assert "full details on your screen" in s2[0]

    # 3. Verify _stream_pipeline_reply_sentences routes on_narration_delta + on_text_delta.
    class _FakeDualChatProvider:
        async def stream_generate_events(self, _req: Any):
            for part in chunks:
                yield {"type": "delta", "text": part}

    monkeypatch.setattr(
        ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda *_a, **_kw: _FakeDualChatProvider(),
    )
    provider = SimpleNamespace(
        id=uuid.uuid4(),
        provider_type="openai",
        default_chat_model="gpt-4o-mini",
        api_base_url="https://api.openai.com/v1",
        priority=100,
        metadata_json={},
    )
    seen_narration: list[str] = []
    seen_display: list[str] = []

    async def _on_narration(delta: str) -> None:
        seen_narration.append(delta)

    async def _on_display(delta: str) -> None:
        seen_display.append(delta)

    tts_sentences = [
        s
        async for s in aevora_api._stream_pipeline_reply_sentences(
            settings=SimpleNamespace(),
            provider=provider,
            api_key="test-key",
            llm_model="gpt-4o-mini",
            system_instruction="You are Aevora.",
            history=[],
            user_text="Latest AI news",
            on_text_delta=_on_display,
            on_narration_delta=_on_narration,
        )
    ]
    assert "".join(seen_narration) == full_narration
    assert "## AI Market" in "".join(seen_display)
    assert "I pulled the latest AI updates." in " ".join(tts_sentences)


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_multistep_interleaved_speak_tool_markdown_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Multi-step turns interleave pre-tool <speak>, tool calls, Markdown, and post-tool <speak>."""
    import app.voice.api.aevora as aevora_api
    from app.providers.services.registry import ProviderRegistry

    round_idx = 0

    class _FakeMultiStepChatProvider:
        async def stream_generate_events(self, _req: Any):
            nonlocal round_idx
            round_idx += 1
            if round_idx == 1:
                yield {
                    "type": "delta",
                    "text": "<speak>Give me a moment to search quantum physics.</speak>",
                }
                yield {
                    "type": "tool_calls_delta",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "function": {
                                "name": "web_search",
                                "arguments": '{"query": "quantum physics"}',
                            },
                        }
                    ],
                }
            else:
                yield {
                    "type": "delta",
                    "text": (
                        "<speak>Here is the overview—full table is on your screen.</speak>\n\n"
                        "| Concept | Summary |\n| --- | --- |\n| Superposition | Multiple states |\n"
                    ),
                }

    async def _fake_exec_tool(
        name: str, _args: dict[str, Any], **_kw: Any
    ) -> dict[str, Any]:
        return {
            "tool": name,
            "results": [{"title": "Quantum", "url": "https://example.com"}],
        }

    monkeypatch.setattr(
        ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda *_a, **_kw: _FakeMultiStepChatProvider(),
    )
    monkeypatch.setattr(aevora_api, "execute_aevora_tool", _fake_exec_tool)

    provider = SimpleNamespace(
        id=uuid.uuid4(),
        provider_type="openai",
        default_chat_model="gpt-4o-mini",
        api_base_url="https://api.openai.com/v1",
        priority=100,
        metadata_json={},
    )
    timeline: list[tuple[str, str]] = []

    async def _on_narration(delta: str) -> None:
        timeline.append(("narration", delta))

    async def _on_display(delta: str) -> None:
        timeline.append(("markdown", delta))

    async def _on_tool(payload: dict[str, Any]) -> None:
        timeline.append((str(payload.get("type")), str(payload.get("name"))))

    tts_sentences = [
        s
        async for s in aevora_api._stream_pipeline_reply_sentences(
            settings=SimpleNamespace(),
            provider=provider,
            api_key="test-key",
            llm_model="gpt-4o-mini",
            system_instruction="You are Aevora.",
            history=[],
            user_text="Explain quantum physics in detail",
            auth=SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4()),
            session_id=uuid.uuid4(),
            on_tool_event=_on_tool,
            on_text_delta=_on_display,
            on_narration_delta=_on_narration,
        )
    ]

    kinds = [k for k, _ in timeline]
    assert "narration" in kinds and "tool_call" in kinds and "markdown" in kinds
    assert kinds.index("narration") < kinds.index("tool_call") < kinds.index("markdown")
    assert len(tts_sentences) == 2
    assert "Give me a moment to search quantum physics." in tts_sentences[0]
    assert "Here is the overview" in tts_sentences[1]


@pytest.mark.unit_no_db
def test_pipeline_llm_and_tts_not_cancelled_by_mic_audio_before_playback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In-flight LLM/TTS turn must not be barge-in cancelled before TTS playback starts."""
    app = _build_simulated_app(monkeypatch)
    llm_calls: list[str] = []
    tts_calls: list[str] = []

    async def _slow_llm(**kwargs):
        llm_calls.append(kwargs["user_text"])
        await asyncio.sleep(0.15)
        yield "Here is your answer."

    def _fake_local_tts(**kwargs):
        tts_calls.append(kwargs["text"])
        kwargs["on_chunk"](b"\x01\x02" * 640, 24000)

    monkeypatch.setattr(
        aevora_api, "_transcribe_pipeline_audio", lambda **_kw: "check status"
    )
    monkeypatch.setattr(aevora_api, "_stream_pipeline_reply_sentences", _slow_llm)
    monkeypatch.setattr(
        aevora_api, "get_local_tts_engine", lambda *_a, **_kw: (None, None)
    )
    monkeypatch.setattr(aevora_api, "stream_local_tts", _fake_local_tts)

    client = TestClient(app)
    ws_url = (
        f"/api/v1/voice/aevora/live?ticket=t1&mode=pipeline"
        f"&stt_provider_id={app.state.stt_id}"
        f"&llm_provider_id={app.state.llm_id}"
        f"&tts_provider_id={aevora_api.BUILTIN_LOCAL_TTS_PROVIDER_ID}"
    )
    with client.websocket_connect(ws_url) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_json({"type": "text", "text": "check status"})
        # Send loud mic frames while LLM is thinking (output_playing is False)
        ws.send_bytes(b"\x10\x20" * 160)
        ws.send_bytes(b"\x10\x20" * 160)
        ws.send_bytes(b"\x10\x20" * 160)

        events: list[dict[str, Any]] = []
        while True:
            evt = ws.receive_json()
            events.append(evt)
            if evt.get("type") == "turn_complete":
                break

    assert llm_calls == ["check status"]
    assert tts_calls == ["Here is your answer."]
    assert not any(e.get("type") == "interrupted" for e in events)
    assert any(e.get("type") == "output_transcript" for e in events)
    assert any(e.get("type") == "audio" for e in events)


def test_noise_suppressor_and_turn_completion_classifier() -> None:
    from array import array

    from app.voice.services.pipeline_runtime import (
        AdaptiveEndpointing,
        PcmNoiseSuppressor,
        TurnCompletionClassifier,
        _pcm16_rms,
    )

    suppressor = PcmNoiseSuppressor(initial_floor_rms=150.0)
    # Low-energy stationary hum should be attenuated
    low_hum = array("h", [80, -80] * 160).tobytes()
    cleaned_hum = suppressor.process(low_hum)
    assert _pcm16_rms(cleaned_hum) < _pcm16_rms(low_hum)

    # Loud speech frame should pass through cleanly
    loud_speech = array("h", [3000, -3000] * 160).tobytes()
    cleaned_speech = suppressor.process(loud_speech)
    assert _pcm16_rms(cleaned_speech) > 2500.0

    # TurnCompletionClassifier extends delay on incomplete trailing words/hesitations
    ep = AdaptiveEndpointing()
    incomplete_delay = TurnCompletionClassifier.recommended_delay(
        ep, "I want to check my uh"
    )
    complete_delay = TurnCompletionClassifier.recommended_delay(
        ep, "Check my schedule."
    )
    assert incomplete_delay > complete_delay
    assert TurnCompletionClassifier.score_completeness("Check my schedule.") >= 0.9
    assert TurnCompletionClassifier.score_completeness("Wait, and") <= 0.25

    from app.voice.services.pipeline_runtime import matches_aevora_wake_word

    assert matches_aevora_wake_word("Hey Aevora, what is on my calendar?") == (
        True,
        "what is on my calendar",
    )
    assert matches_aevora_wake_word("random background conversation") == (False, "")
    assert matches_aevora_wake_word("hey Jarvis check todos", ["Jarvis"]) == (
        True,
        "check todos",
    )


@pytest.mark.asyncio
async def test_native_wake_word_gate_blocks_non_wake_speech(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.voice.services.aevora import live_adapters

    sent_events: list[dict[str, object]] = []

    class FakeWs:
        async def send_json(self, payload: dict[str, object]) -> None:
            sent_events.append(payload)

    class FakeVad:
        def __init__(self, **_kwargs: object) -> None:
            self.calls = 0

        def accept_pcm16(self, pcm: bytes) -> tuple[bool, bytes | None]:
            self.calls += 1
            return True, pcm

        def reset(self) -> None:
            pass

    transcripts = iter(["check the weather", "hey aevora check the weather"])
    monkeypatch.setattr(live_adapters, "NeuralVadSession", FakeVad)
    monkeypatch.setattr(
        live_adapters,
        "transcribe_local_offline_stt",
        lambda **_kwargs: next(transcripts),
    )

    gate = live_adapters._NativeWakeWordGate(enabled=True)
    ws = FakeWs()

    # 1. Non-wake utterance is blocked (only digital-silence keepalive emitted)
    out1 = await gate.filter_pcm(b"\x10\x00" * 512, ws)  # type: ignore[arg-type]
    assert out1 == [b"\x00" * 2048]
    assert sent_events == []

    # 2. Wake-word utterance emits wake_triggered and forwards real PCM audio
    out2 = await gate.filter_pcm(b"\x20\x00" * 512, ws)  # type: ignore[arg-type]
    assert out2 == [b"\x20\x00" * 512]
    assert sent_events == [{"type": "wake_triggered"}]

    # 3. Follow-up speech within 14s window passes straight through
    out3 = await gate.filter_pcm(b"\x30\x00" * 512, ws)  # type: ignore[arg-type]
    assert out3 == [b"\x30\x00" * 512]
