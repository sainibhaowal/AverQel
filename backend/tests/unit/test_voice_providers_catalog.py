from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.providers.api.router import _provider_config_response
from app.providers.schemas.configs import ProviderConfigCreateRequest
from app.providers.services.adapters.voice_api_provider import VoiceApiProvider
from app.providers.services.management.management_service import SUPPORTED_PROVIDER_CATALOG

pytestmark = pytest.mark.unit_no_db


def test_supported_provider_catalog_includes_voice_api_providers() -> None:
    for provider_type, expected_name in (
        ("gemini_live", "Google Gemini Live"),
        ("openai_live", "OpenAI Live"),
        ("cartesia", "Cartesia Voice"),
    ):
        entry = SUPPORTED_PROVIDER_CATALOG[provider_type]
        assert entry["display_name"] == expected_name
        assert entry["auth_modes"] == ["api_key"]
        assert entry["supports_voice"] is True
        assert entry["supports_model_listing"] is True
        assert entry["supports_chat"] is False


def test_voice_provider_create_schema_and_response_mapping() -> None:
    req = ProviderConfigCreateRequest(
        provider_type="gemini_live",
        display_name="Google Gemini Live",
        api_base_url="https://generativelanguage.googleapis.com/v1beta",
        auth_mode="api_key",
        supports_voice=True,
        api_key="test-key",
        metadata_json={"default_voice_model": "gemini-4-live"},
    )
    assert req.supports_voice is True

    now = datetime.now(UTC)
    fake_row = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        workspace_id=None,
        owner_user_id=uuid.uuid4(),
        visibility_scope="user",
        provider_type="cartesia",
        display_name="Cartesia Voice",
        api_base_url="https://api.cartesia.ai",
        auth_mode="api_key",
        enabled=True,
        is_local=False,
        supports_chat=False,
        supports_embeddings=False,
        supports_reranking=False,
        supports_model_listing=False,
        supports_model_install=False,
        default_chat_model=None,
        default_embedding_model=None,
        default_reranker_model=None,
        timeout_seconds=30,
        priority=100,
        metadata_json={"supports_voice": True, "default_voice_model": "sonic-3"},
        created_at=now,
        updated_at=now,
    )

    class _FakeService:
        def list_masked_secrets(self, *, tenant_id, provider_config_id):  # noqa: ANN001
            return []

        def get_latest_health(self, *, tenant_id, provider_config_id):  # noqa: ANN001
            return None

    resp = _provider_config_response(
        _FakeService(), tenant_id=fake_row.tenant_id, provider=fake_row
    )  # type: ignore[arg-type]
    assert resp.supports_voice is True
    assert resp.metadata_json["default_voice_model"] == "sonic-3"


def test_voice_api_provider_requires_api_key() -> None:
    result = VoiceApiProvider(provider_type="openai_live", api_key=None).health_check()
    assert result.status == "unhealthy"
    assert result.error_code == "AUTH_REQUIRED"


def test_aevora_pipeline_vad_flushes_while_silent_pcm_frames_continue() -> None:
    from app.voice.api.aevora import _PipelineVadBuffer

    vad = _PipelineVadBuffer()
    speech_frame = b"\x00\x20" * 1024
    silence_frame = b"\x00\x00" * 1024

    assert vad.push(speech_frame, rms=1_024.0, now=10.0) is None
    assert vad.push(silence_frame, rms=0.0, now=10.5) is None
    utterance = vad.push(silence_frame, rms=0.0, now=10.8)

    assert utterance == speech_frame + silence_frame + silence_frame
    assert vad.active is False
    assert vad.push(silence_frame, rms=0.0, now=10.9) is None


def test_aevora_pipeline_vad_ignores_mic_audio_during_tts_playback() -> None:
    from app.voice.api.aevora import _PipelineVadBuffer

    vad = _PipelineVadBuffer()
    speech_frame = b"\x00\x20" * 1024
    silence_frame = b"\x00\x00" * 1024

    assert vad.push(speech_frame, rms=1_024.0, now=10.0) is None
    vad.set_output_playing(True)
    assert vad.push(speech_frame, rms=1_024.0, now=11.0) is None
    assert vad.flush_if_silent(now=12.0) is None
    vad.set_output_playing(False)

    assert vad.push(speech_frame, rms=1_024.0, now=12.1) is None
    utterance = vad.push(silence_frame, rms=0.0, now=12.9)
    assert utterance == speech_frame + silence_frame


def test_aevora_voice_identity() -> None:
    from app.voice.api.aevora import (
        AEVORA_NAME,
        AEVORA_SYSTEM_IDENTITY,
        get_voice_identity,
    )

    identity = get_voice_identity(SimpleNamespace())  # type: ignore[arg-type]
    assert identity.name == "Aevora" == AEVORA_NAME
    assert "Aevora" in identity.system_instruction
    assert "Aevora" in AEVORA_SYSTEM_IDENTITY


def test_missing_aevora_session_uses_registered_not_found_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.voice.api.aevora as aevora_api
    from app.core.errors import ApiError

    class _Store:
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            pass

        def update_session(self, *args, **kwargs):  # noqa: ANN002, ANN003
            return None

    monkeypatch.setattr(aevora_api, "AevoraSessionStore", _Store)
    monkeypatch.setattr(aevora_api, "get_settings", lambda: SimpleNamespace())
    with pytest.raises(ApiError) as error:
        aevora_api.update_aevora_session(
            str(uuid.uuid4()),
            aevora_api.AevoraSessionUpdateRequest(messages=[]),
            SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4()),  # type: ignore[arg-type]
            db=SimpleNamespace(),  # type: ignore[arg-type]
        )

    assert error.value.code == "AEVORA_SESSION_NOT_FOUND"
    assert error.value.status_code == 404


def test_voice_api_provider_list_voice_models(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from app.providers.services.core.base import ProviderRequestError

    class _FakeResponse:
        def __init__(self, status_code: int, payload: object) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = ""

        def json(self) -> object:
            return self._payload

    def _mock_client(responses: list[_FakeResponse]):
        idx = 0

        class _Client:
            def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:  # noqa: ANN002
                return None

            def get(self, url: str, **kwargs):  # noqa: ANN003
                nonlocal idx
                resp = responses[idx]
                idx += 1
                return resp

        return _Client

    monkeypatch.setattr(
        httpx,
        "Client",
        _mock_client(
            [
                _FakeResponse(
                    200,
                    {
                        "models": [
                            {
                                "name": "models/gemini-2.5-flash",
                                "displayName": "Gemini 2.5 Flash",
                                "supportedGenerationMethods": ["generateContent"],
                            },
                            {
                                "name": "models/gemini-2.5-flash-native-audio-preview-12-2025",
                                "displayName": "Gemini 2.5 Flash Native Audio Preview 12-2025",
                                "supportedGenerationMethods": ["bidiGenerateContent"],
                                "inputTokenLimit": 131072,
                            },
                        ]
                    },
                )
            ]
        ),
    )
    gemini_models = VoiceApiProvider("gemini_live", api_key="gem-key").list_voice_models()
    assert [m.name for m in gemini_models] == ["gemini-2.5-flash-native-audio-preview-12-2025"]
    assert gemini_models[0].kind == "voice"
    assert gemini_models[0].context_window == 131072

    monkeypatch.setattr(
        httpx,
        "Client",
        _mock_client(
            [
                _FakeResponse(
                    200,
                    {
                        "data": [
                            {"id": "gpt-4o"},
                            {"id": "gpt-realtime"},
                            {"id": "gpt-4o-realtime-preview"},
                        ]
                    },
                )
            ]
        ),
    )
    openai_models = VoiceApiProvider("openai_live", api_key="sk-test").list_voice_models()
    assert [m.name for m in openai_models] == [
        "gpt-4o-realtime-preview",
        "gpt-realtime",
    ]

    monkeypatch.setattr(
        httpx,
        "Client",
        _mock_client(
            [
                _FakeResponse(
                    200,
                    {
                        "data": [
                            {"id": "sonic-3.6", "capability": "tts"},
                            {"id": "sonic-3", "capability": "tts"},
                            {"id": "ink-whisper", "capability": "stt"},
                        ]
                    },
                )
            ]
        ),
    )
    cartesia_models = VoiceApiProvider("cartesia", api_key="cart-key").list_voice_models()
    assert [m.name for m in cartesia_models] == ["sonic-3.6", "sonic-3"]
    assert all(model.capabilities["live_realtime"] is False for model in cartesia_models)

    monkeypatch.setattr(
        httpx,
        "Client",
        _mock_client([_FakeResponse(401, {"error": {"message": "Invalid API key"}})]),
    )
    with pytest.raises(ProviderRequestError) as exc_info:
        VoiceApiProvider("openai_live", api_key="bad-key").list_voice_models()
    assert exc_info.value.status_code == 401


def test_select_voice_provider_uses_real_repository_signatures() -> None:
    import inspect

    from app.providers.repositories.configs import ProviderConfigsRepository
    from app.providers.services.security.secret_service import ProviderSecretService
    from app.voice.api.aevora import _select_voice_provider

    assert (
        "owner_user_id"
        in inspect.signature(ProviderConfigsRepository.get_accessible_by_id).parameters
    )
    assert "owner_user_id" in inspect.signature(ProviderConfigsRepository.list_by_tenant).parameters
    assert hasattr(ProviderSecretService, "get_secret_value")

    provider_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    fake_provider = SimpleNamespace(
        id=provider_id,
        enabled=True,
        provider_type="gemini_live",
        metadata_json={"supports_voice": True},
    )

    class _FakeSession:
        def execute(self, *args, **kwargs):  # noqa: ANN002, ANN003
            class _Result:
                def scalar_one_or_none(self):
                    return fake_provider

                def scalars(self):
                    class _Scalars:
                        def all(self):
                            return [fake_provider]

                    return _Scalars()

            return _Result()

    selected = _select_voice_provider(
        _FakeSession(),  # type: ignore[arg-type]
        tenant_id=tenant_id,
        user_id=user_id,
        provider_id=provider_id,
    )
    assert selected is fake_provider

    selected_default = _select_voice_provider(
        _FakeSession(),  # type: ignore[arg-type]
        tenant_id=tenant_id,
        user_id=user_id,
        provider_id=None,
    )
    assert selected_default is fake_provider


def test_cartesia_discovery_uses_current_tts_catalog_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from app.providers.services.adapters.voice_api_provider import CARTESIA_API_VERSION

    calls: list[dict[str, object]] = []

    class _Response:
        status_code = 200
        text = ""

        def json(self) -> object:
            return {"data": [{"id": "sonic-3.6", "capability": "tts"}]}

    class _Client:
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:  # noqa: ANN002
            return None

        def get(self, url: str, **kwargs):  # noqa: ANN003
            calls.append({"url": url, **kwargs})
            return _Response()

    monkeypatch.setattr(httpx, "Client", _Client)
    models = VoiceApiProvider("cartesia", api_key="test-key").list_voice_models()

    assert [model.name for model in models] == ["sonic-3.6"]
    assert calls == [
        {
            "url": "https://api.cartesia.ai/models",
            "headers": {
                "Authorization": "Bearer test-key",
                "Cartesia-Version": CARTESIA_API_VERSION,
            },
            "params": {"capability": "tts"},
        }
    ]


def test_cartesia_model_preview_returns_discovered_sonic_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.providers.api.router as providers_api
    from app.auth.dependencies import AuthContext
    from app.providers.schemas.models import ProviderModelPreviewRequest
    from app.providers.services.core.types import ProviderModelInfo

    for _pm in (
        providers_api,
        providers_api.shared,
        providers_api.providers_and_assignments,
        providers_api.provider_actions_and_models,
        providers_api.oauth_secrets_and_catalog,
    ):
        if hasattr(_pm, "ProviderRegistry"):
            monkeypatch.setattr(_pm, "ProviderRegistry", lambda _settings: object())
    for _pm in (
        providers_api,
        providers_api.shared,
        providers_api.providers_and_assignments,
        providers_api.provider_actions_and_models,
        providers_api.oauth_secrets_and_catalog,
    ):
        if hasattr(_pm, "acquire_model_discovery_slot"):
            monkeypatch.setattr(_pm, "acquire_model_discovery_slot", lambda _kind: None)
    for _pm in (
        providers_api,
        providers_api.shared,
        providers_api.providers_and_assignments,
        providers_api.provider_actions_and_models,
        providers_api.oauth_secrets_and_catalog,
    ):
        if hasattr(_pm, "release_model_discovery_slot"):
            monkeypatch.setattr(_pm, "release_model_discovery_slot", lambda: None)
    monkeypatch.setattr(
        VoiceApiProvider,
        "list_voice_models",
        lambda self: [
            ProviderModelInfo(
                name="sonic-3.6",
                kind="voice",
                display_name="Sonic 3.6",
                context_window=1024,
                capabilities={"supports_voice": True, "live_realtime": False},
            )
        ],
    )

    tenant_id = uuid.uuid4()
    response = providers_api.preview_models(
        ProviderModelPreviewRequest(
            provider_type="cartesia",
            api_base_url="https://api.cartesia.ai",
            auth_mode="api_key",
            supports_voice=True,
            api_key="test-key",
        ),
        tenant_id,
        AuthContext(
            user_id=uuid.uuid4(),
            tenant_id=tenant_id,
            roles=frozenset(),
            permissions=frozenset({"providers:read"}),
            token_id="test-token",
        ),
        SimpleNamespace(),  # type: ignore[arg-type]
        SimpleNamespace(),  # type: ignore[arg-type]
    )

    assert [model.model_name for model in response.items] == ["sonic-3.6"]
    assert response.items[0].capabilities_json["live_realtime"] is False


def test_openai_live_uses_ga_realtime_protocol_shape() -> None:
    from app.voice.api.aevora import (
        _build_openai_realtime_session_update,
        _openai_ws_headers,
    )

    event = _build_openai_realtime_session_update(voice_name="marin")
    session = event["session"]
    assert event["type"] == "session.update"
    assert session["type"] == "realtime"
    assert session["output_modalities"] == ["audio"]
    assert session["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 16000}
    assert session["audio"]["output"] == {
        "format": {"type": "audio/pcm", "rate": 24000},
        "voice": "marin",
    }
    assert "modalities" not in session
    assert _openai_ws_headers("secret") == {"Authorization": "Bearer secret"}


def test_cartesia_synthesis_uses_selected_sonic_model_and_ga_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api
    from app.auth.dependencies import AuthContext

    provider = SimpleNamespace(
        id=uuid.uuid4(),
        enabled=True,
        provider_type="cartesia",
        api_base_url="https://api.cartesia.ai",
        metadata_json={"default_voice_id": "custom-voice-id"},
        timeout_seconds=30,
    )
    monkeypatch.setattr(aevora_api, "_select_voice_provider", lambda *args, **kwargs: provider)
    monkeypatch.setattr(
        aevora_api.ProviderSecretService,
        "get_secret_value",
        lambda *args, **kwargs: "test-key",
    )

    captured: dict[str, object] = {}

    class _Response:
        content = b"wav-audio"

        def raise_for_status(self) -> None:
            return None

    class _Client:
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:  # noqa: ANN002
            return None

        def post(self, url: str, **kwargs):  # noqa: ANN003
            captured.update({"url": url, **kwargs})
            return _Response()

    monkeypatch.setattr(httpx, "Client", _Client)
    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset(),
        permissions=frozenset({"queries:run"}),
        token_id="test-token",
    )
    selected_voice_uuid = "a0e99841-438c-4a64-b679-ae501e7d6091"
    response = aevora_api.synthesize_voice_reply(
        aevora_api.VoiceSynthesizeRequest(
            provider_id=provider.id,
            text="Hello from Aevora",
            model="sonic-3.6",
            voice_name=selected_voice_uuid,
        ),
        auth=auth,
        db=SimpleNamespace(),  # type: ignore[arg-type]
    )

    assert response.body == b"wav-audio"
    assert response.media_type == "audio/wav"
    assert captured["url"] == "https://api.cartesia.ai/tts/bytes"
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["headers"]["Cartesia-Version"] == aevora_api.CARTESIA_API_VERSION
    assert captured["json"] == {
        "model_id": "sonic-3.6",
        "transcript": "Hello from Aevora",
        "voice": {"mode": "id", "id": selected_voice_uuid},
        "output_format": {
            "container": "wav",
            "encoding": "pcm_s16le",
            "sample_rate": 24000,
        },
    }

    # Non-UUID persona names (e.g. Gemini's "Aoede") must fall back to Cartesia's configured UUID.
    aevora_api.synthesize_voice_reply(
        aevora_api.VoiceSynthesizeRequest(
            provider_id=provider.id,
            text="Fallback voice check",
            model=None,
            voice_name="Aoede",
        ),
        auth=auth,
        db=SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert captured["json"]["model_id"] == "sonic-3"
    assert captured["json"]["voice"] == {"mode": "id", "id": "custom-voice-id"}


def test_cartesia_voice_catalog_paginates_and_uses_current_auth_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from app.providers.services.adapters.voice_api_provider import CARTESIA_API_VERSION

    calls: list[dict[str, object]] = []

    class _Response:
        status_code = 200
        text = ""

        def __init__(self, payload: dict[str, object]) -> None:
            self.payload = payload

        def json(self) -> object:
            return self.payload

    class _Client:
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:  # noqa: ANN002
            return None

        def get(self, url: str, **kwargs):  # noqa: ANN003
            calls.append({"url": url, **kwargs})
            if len(calls) == 1:
                return _Response(
                    {
                        "data": [{"id": "voice-1", "name": "Skylar", "status": "active"}],
                        "has_more": True,
                        "next_page": "voice-1",
                    }
                )
            return _Response(
                {
                    "data": [{"id": "voice-2", "name": "River", "status": "active"}],
                    "has_more": False,
                    "next_page": None,
                }
            )

    monkeypatch.setattr(httpx, "Client", _Client)
    voices = VoiceApiProvider("cartesia", api_key="test-key").list_voice_personas(model="sonic-3.6")

    assert voices == [
        {"id": "voice-1", "label": "Skylar"},
        {"id": "voice-2", "label": "River"},
    ]
    assert calls[0]["params"] == {"limit": "100"}
    assert calls[1]["params"] == {"limit": "100", "starting_after": "voice-1"}
    assert calls[0]["headers"] == {
        "Authorization": "Bearer test-key",
        "Cartesia-Version": CARTESIA_API_VERSION,
    }


def test_provider_voice_personas_are_model_specific() -> None:
    gemini = VoiceApiProvider("gemini_live", api_key="test-key").list_voice_personas(
        model="gemini-3.8-live"
    )
    openai_realtime = VoiceApiProvider("openai_live", api_key="test-key").list_voice_personas(
        model="gpt-realtime-2.1"
    )
    openai_tts = VoiceApiProvider("openai_live", api_key="test-key").list_voice_personas(
        model="gpt-4o-mini-tts"
    )

    assert "Aoede" in {voice["id"] for voice in gemini}
    assert {"marin", "cedar"}.issubset({voice["id"] for voice in openai_realtime})
    assert "fable" in {voice["id"] for voice in openai_tts}


def test_provider_voice_options_route_is_tenant_scoped_and_never_returns_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.providers.api.router as providers_api
    from app.auth.dependencies import AuthContext

    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    provider_id = uuid.uuid4()
    provider = SimpleNamespace(
        id=provider_id,
        provider_type="cartesia",
        api_base_url="https://api.cartesia.ai",
        timeout_seconds=15,
        enabled=True,
    )

    class _ProviderService:
        def __init__(self, _db) -> None:  # noqa: ANN001
            pass

        def get_provider(self, **kwargs):  # noqa: ANN003
            assert kwargs["tenant_id"] == tenant_id
            assert kwargs["provider_config_id"] == provider_id
            assert kwargs["actor_user_id"] == user_id
            return provider

    for _pm in (
        providers_api,
        providers_api.shared,
        providers_api.providers_and_assignments,
        providers_api.provider_actions_and_models,
        providers_api.oauth_secrets_and_catalog,
    ):
        if hasattr(_pm, "ProviderManagementService"):
            monkeypatch.setattr(_pm, "ProviderManagementService", _ProviderService)
    monkeypatch.setattr(
        providers_api.ProviderSecretService,
        "get_secret_value",
        lambda *args, **kwargs: "provider-secret",
    )
    monkeypatch.setattr(
        VoiceApiProvider,
        "list_voice_personas",
        lambda self, *, model: [{"id": "voice-id", "label": "Voice Name"}],
    )

    result = providers_api.get_provider_voice_options(
        provider_id,
        "sonic-3.6",
        tenant_id,
        AuthContext(
            user_id=user_id,
            tenant_id=tenant_id,
            roles=frozenset(),
            permissions=frozenset({"providers:read"}),
            token_id="test-token",
        ),
        SimpleNamespace(),  # type: ignore[arg-type]
    )

    assert result.provider_config_id == provider_id
    assert result.provider_type == "cartesia"
    assert result.model_name == "sonic-3.6"
    assert [option.model_dump() for option in result.items] == [
        {"id": "voice-id", "label": "Voice Name"}
    ]
    assert "provider-secret" not in result.model_dump_json()


def test_local_lmstudio_and_ollama_support_voice_catalog_and_tts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api
    from app.auth.dependencies import AuthContext

    for ptype in ("lmstudio", "ollama"):
        assert SUPPORTED_PROVIDER_CATALOG[ptype]["supports_voice"] is True

    provider = SimpleNamespace(
        id=uuid.uuid4(),
        enabled=True,
        provider_type="lmstudio",
        api_base_url="http://127.0.0.1:1234",
        metadata_json={"default_voice_model": "kokoro-tts"},
        default_chat_model="kokoro-tts",
        timeout_seconds=15,
    )
    monkeypatch.setattr(aevora_api, "_select_voice_provider", lambda *args, **kwargs: provider)
    monkeypatch.setattr(
        aevora_api.ProviderSecretService,
        "get_secret_value",
        lambda self, **kwargs: None,
    )

    captured: dict[str, object] = {}

    class _Client:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url: str, **kwargs):
            captured["url"] = url
            captured["json"] = kwargs.get("json")
            return SimpleNamespace(
                content=b"mp3-bytes",
                headers={"content-type": "audio/mpeg"},
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(httpx, "Client", _Client)
    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset(),
        token_id="local-voice-test",
    )
    resp = aevora_api.synthesize_voice_reply(
        aevora_api.VoiceSynthesizeRequest(
            provider_id=provider.id,
            text="Local voice test",
            model="kokoro-tts",
        ),
        auth=auth,
        db=SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert resp.body == b"mp3-bytes"
    assert captured["url"] == "http://127.0.0.1:1234/v1/audio/speech"
    assert captured["json"]["model"] == "kokoro-tts"


def test_elevenlabs_catalog_models_voices_and_synthesis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api
    from app.auth.dependencies import AuthContext

    assert SUPPORTED_PROVIDER_CATALOG["elevenlabs"]["supports_voice"] is True
    assert SUPPORTED_PROVIDER_CATALOG["elevenlabs"]["display_name"] == "ElevenLabs Voice"

    calls: list[dict[str, object]] = []

    class _Client:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url: str, **kwargs):
            calls.append({"method": "GET", "url": url, **kwargs})
            if url.endswith("/models"):
                return SimpleNamespace(
                    status_code=200,
                    json=lambda: [
                        {
                            "model_id": "eleven_multilingual_v2",
                            "name": "Eleven Multilingual v2",
                            "can_do_text_to_speech": True,
                        },
                        {
                            "model_id": "scribe_v1",
                            "name": "Scribe v1",
                            "can_do_text_to_speech": False,
                        },
                    ],
                )
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "voices": [{"voice_id": "voice-abc", "name": "Rachel"}],
                },
            )

        def post(self, url: str, **kwargs):
            calls.append({"method": "POST", "url": url, **kwargs})
            return SimpleNamespace(
                content=b"eleven-mp3",
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(httpx, "Client", _Client)
    adapter = VoiceApiProvider("elevenlabs", api_key="el-key")
    models = adapter.list_voice_models()
    voices = adapter.list_voice_personas()
    health = adapter.health_check()

    assert [m.name for m in models] == ["eleven_multilingual_v2"]
    assert models[0].capabilities["live_realtime"] is False
    assert voices == [{"id": "voice-abc", "label": "Rachel"}]
    assert health.status == "healthy"

    provider = SimpleNamespace(
        id=uuid.uuid4(),
        enabled=True,
        provider_type="elevenlabs",
        api_base_url="https://api.elevenlabs.io/v1",
        metadata_json={"default_voice_id": "voice-abc"},
        timeout_seconds=20,
    )
    monkeypatch.setattr(aevora_api, "_select_voice_provider", lambda *args, **kwargs: provider)
    monkeypatch.setattr(
        aevora_api.ProviderSecretService,
        "get_secret_value",
        lambda self, **kwargs: "el-key",
    )

    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset(),
        token_id="elevenlabs-test",
    )
    resp = aevora_api.synthesize_voice_reply(
        aevora_api.VoiceSynthesizeRequest(
            provider_id=provider.id,
            text="Hello from ElevenLabs",
            model="eleven_multilingual_v2",
            voice_name="Aoede",
        ),
        auth=auth,
        db=SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert resp.body == b"eleven-mp3"
    assert resp.media_type == "audio/mpeg"
    post_call = [c for c in calls if c["method"] == "POST"][-1]
    assert post_call["url"] == "https://api.elevenlabs.io/v1/text-to-speech/voice-abc"
    assert post_call["headers"]["xi-api-key"] == "el-key"
    assert post_call["json"] == {
        "text": "Hello from ElevenLabs",
        "model_id": "eleven_multilingual_v2",
    }


def test_deepgram_and_groq_voice_catalog_personas_and_synthesis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api
    from app.auth.dependencies import AuthContext

    assert SUPPORTED_PROVIDER_CATALOG["deepgram"]["supports_voice"] is True
    assert SUPPORTED_PROVIDER_CATALOG["groq"]["supports_voice"] is True

    dg_adapter = VoiceApiProvider("deepgram", api_key="dg-key")
    dg_models = dg_adapter.list_voice_models()
    dg_voices = dg_adapter.list_voice_personas()
    assert any(m.name == "aura-2-thalia-en" for m in dg_models)
    assert any(m.name == "flux-general-en" for m in dg_models)
    assert any(v["id"] == "aura-2-thalia-en" for v in dg_voices)

    groq_adapter = VoiceApiProvider("groq", api_key="groq-key")
    groq_voices = groq_adapter.list_voice_personas()
    assert any(v["id"] == "troy" for v in groq_voices)

    calls: list[dict[str, object]] = []

    class _Client:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url: str, **kwargs):
            calls.append({"method": "GET", "url": url, **kwargs})
            return SimpleNamespace(status_code=200)

        def post(self, url: str, **kwargs):
            calls.append({"method": "POST", "url": url, **kwargs})
            return SimpleNamespace(
                content=b"audio-bytes",
                headers={"content-type": "audio/mpeg"},
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(httpx, "Client", _Client)
    assert dg_adapter.health_check().status == "healthy"
    assert calls[-1]["url"] == "https://api.deepgram.com/v1/projects"
    assert calls[-1]["headers"]["Authorization"] == "Token dg-key"

    auth = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset(),
        token_id="dg-groq-test",
    )

    dg_provider = SimpleNamespace(
        id=uuid.uuid4(),
        enabled=True,
        provider_type="deepgram",
        api_base_url="https://api.deepgram.com/v1",
        metadata_json={},
        timeout_seconds=15,
    )
    monkeypatch.setattr(aevora_api, "_select_voice_provider", lambda *args, **kwargs: dg_provider)
    monkeypatch.setattr(
        aevora_api.ProviderSecretService,
        "get_secret_value",
        lambda self, **kwargs: "dg-key",
    )
    dg_resp = aevora_api.synthesize_voice_reply(
        aevora_api.VoiceSynthesizeRequest(
            provider_id=dg_provider.id,
            text="Hello from Deepgram",
            voice_name="aura-2-apollo-en",
        ),
        auth=auth,
        db=SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert dg_resp.body == b"audio-bytes"
    assert calls[-1]["url"] == "https://api.deepgram.com/v1/speak"
    assert calls[-1]["params"] == {"model": "aura-2-apollo-en"}

    groq_provider = SimpleNamespace(
        id=uuid.uuid4(),
        enabled=True,
        provider_type="groq",
        api_base_url="https://api.groq.com/openai/v1",
        metadata_json={},
        timeout_seconds=15,
    )
    monkeypatch.setattr(aevora_api, "_select_voice_provider", lambda *args, **kwargs: groq_provider)
    monkeypatch.setattr(
        aevora_api.ProviderSecretService,
        "get_secret_value",
        lambda self, **kwargs: "groq-key",
    )
    groq_resp = aevora_api.synthesize_voice_reply(
        aevora_api.VoiceSynthesizeRequest(
            provider_id=groq_provider.id,
            text="Hello from Groq Orpheus",
            voice_name="Aoede",
        ),
        auth=auth,
        db=SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert groq_resp.body == b"audio-bytes"
    assert groq_resp.media_type == "audio/wav"
    assert calls[-1]["url"] == "https://api.groq.com/openai/v1/audio/speech"
    assert calls[-1]["json"] == {
        "model": "canopylabs/orpheus-v1-english",
        "voice": "troy",
        "input": "Hello from Groq Orpheus",
        "response_format": "wav",
    }


@pytest.mark.asyncio
async def test_groq_duplex_turn_chains_whisper_stt_chat_and_orpheus_wav_tts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api

    wav_out = aevora_api._pcm16_to_wav(b"\x01\x00\x02\x00", sample_rate=24000)
    calls: list[dict[str, object]] = []

    class _AsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url: str, **kwargs):
            calls.append({"url": url, **kwargs})
            if url.endswith("/audio/transcriptions"):
                return SimpleNamespace(
                    json=lambda: {"text": "What is my database?"},
                    raise_for_status=lambda: None,
                )
            if url.endswith("/chat/completions"):
                return SimpleNamespace(
                    json=lambda: {
                        "choices": [{"message": {"content": "You are using PostgreSQL."}}]
                    },
                    raise_for_status=lambda: None,
                )
            return SimpleNamespace(
                content=wav_out,
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(httpx, "AsyncClient", _AsyncClient)
    user_text, assistant_text, pcm_out, sample_rate = await aevora_api._groq_duplex_turn(
        api_key="groq-key",
        base_url="https://api.groq.com/openai/v1",
        chat_model="llama-3.3-70b-versatile",
        tts_model="canopylabs/orpheus-v1-english",
        voice_name="troy",
        system_instruction="You are Aevora.",
        history=[],
        audio_pcm=b"\x00\x01" * 100,
    )

    assert user_text == "What is my database?"
    assert assistant_text == "You are using PostgreSQL."
    assert pcm_out == b"\x01\x00\x02\x00"
    assert sample_rate == 24000
    assert [c["url"] for c in calls] == [
        "https://api.groq.com/openai/v1/audio/transcriptions",
        "https://api.groq.com/openai/v1/chat/completions",
        "https://api.groq.com/openai/v1/audio/speech",
    ]


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_transcribe_pipeline_audio_supports_cartesia_and_deepgram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api

    calls: list[dict[str, object]] = []

    class _AsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url: str, **kwargs):
            calls.append({"url": url, **kwargs})
            if url.endswith("/stt"):
                return SimpleNamespace(
                    json=lambda: {"text": "Hello from Cartesia Ink Whisper"},
                    raise_for_status=lambda: None,
                )
            return SimpleNamespace(
                json=lambda: {
                    "results": {
                        "channels": [{"alternatives": [{"transcript": "Hello from Deepgram"}]}]
                    }
                },
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(httpx, "AsyncClient", _AsyncClient)

    cartesia_text = await aevora_api._transcribe_pipeline_audio(
        provider_type="cartesia",
        api_key="ct-key",
        base_url="https://api.cartesia.ai",
        stt_model="ink-whisper",
        audio_pcm=b"\x00\x01" * 40,
    )
    deepgram_text = await aevora_api._transcribe_pipeline_audio(
        provider_type="deepgram",
        api_key="dg-key",
        base_url="https://api.deepgram.com",
        stt_model="nova-3",
        audio_pcm=b"\x00\x01" * 40,
    )

    assert cartesia_text == "Hello from Cartesia Ink Whisper"
    assert deepgram_text == "Hello from Deepgram"
    assert calls[0]["url"] == "https://api.cartesia.ai/stt"
    assert calls[1]["url"] == "https://api.deepgram.com/v1/listen"


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_generate_pipeline_reply_streams_from_any_chat_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.providers.services.core.registry as registry_mod
    import app.voice.api.aevora as aevora_api

    captured_models: list[str] = []

    class _FakeChatProvider:
        async def stream_generate_events(self, req):
            captured_models.append(req.model)
            assert req.max_tokens is None
            yield {"type": "delta", "text": "<think>internal reasoning</think>Hello "}
            yield {"type": "delta", "text": "from local LLM."}

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _candidate: _FakeChatProvider(),
    )

    fake_provider = SimpleNamespace(
        id="prov-lmstudio",
        provider_type="lmstudio",
        display_name="LM Studio",
        default_chat_model="qwen2.5-7b-instruct",
        api_base_url="http://localhost:1234/v1",
        is_local=True,
        priority=100,
        timeout_seconds=60,
        metadata_json={},
    )
    reply = await aevora_api._generate_pipeline_reply(
        settings=SimpleNamespace(),
        provider=fake_provider,
        api_key=None,
        llm_model="qwen2.5-7b-instruct",
        system_instruction="You are Aevora.",
        history=[],
        user_text="Hi!",
    )

    assert reply == "Hello from local LLM."
    assert captured_models == ["qwen2.5-7b-instruct"]


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_synthesize_pipeline_audio_cartesia_decodes_wav_to_pcm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import app.voice.api.aevora as aevora_api

    wav_out = aevora_api._pcm16_to_wav(b"\x03\x00\x04\x00", sample_rate=24000)
    calls: list[dict[str, object]] = []

    class _AsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url: str, **kwargs):
            calls.append({"url": url, **kwargs})
            return SimpleNamespace(content=wav_out, raise_for_status=lambda: None)

    monkeypatch.setattr(httpx, "AsyncClient", _AsyncClient)

    pcm_out, sample_rate = await aevora_api._synthesize_pipeline_audio(
        provider_type="cartesia",
        api_key="ct-key",
        base_url="https://api.cartesia.ai",
        tts_model="sonic-3",
        voice_name=None,
        metadata={},
        text="Pipeline ready.",
    )

    assert pcm_out == b"\x03\x00\x04\x00"
    assert sample_rate == 24000
    assert calls[0]["url"] == "https://api.cartesia.ai/tts/bytes"


@pytest.mark.unit_no_db
def test_local_tts_service_discovers_kokoro_piper_and_supertonic(tmp_path) -> None:
    from app.deepspace.services.voice.tts_service import (
        list_local_tts_models,
        resolve_local_tts_model,
    )

    tts_dir = tmp_path / "tts"
    kokoro_dir = tts_dir / "kokoro-int8-en-v0_19"
    kokoro_dir.mkdir(parents=True)
    (kokoro_dir / "model.int8.onnx").write_bytes(b"onnx")
    (kokoro_dir / "voices.bin").write_bytes(b"voices")
    (kokoro_dir / "tokens.txt").write_text("a 0\n", encoding="utf-8")

    piper_dir = tts_dir / "vits-piper-en_US-lessac-medium"
    piper_dir.mkdir(parents=True)
    (piper_dir / "en_US-lessac-medium.onnx").write_bytes(b"onnx")
    (piper_dir / "tokens.txt").write_text("a 0\n", encoding="utf-8")

    super_dir = tts_dir / "sherpa-onnx-supertonic-tts-int8-2026-03-06"
    super_dir.mkdir(parents=True)
    for fname in (
        "duration_predictor.int8.onnx",
        "text_encoder.int8.onnx",
        "vector_estimator.int8.onnx",
        "vocoder.int8.onnx",
        "tts.json",
        "unicode_indexer.bin",
        "voice.bin",
    ):
        (super_dir / fname).write_bytes(b"data")

    specs = list_local_tts_models(models_root=tmp_path)
    engines = {spec.engine: spec.model_id for spec in specs}
    assert engines == {
        "kokoro": "kokoro-int8-en-v0_19",
        "piper": "vits-piper-en_US-lessac-medium",
        "supertonic": "sherpa-onnx-supertonic-tts-int8-2026-03-06",
    }
    assert resolve_local_tts_model(model_id="piper", models_root=tmp_path).engine == "piper"
    assert (
        resolve_local_tts_model(model_id="supertonic", models_root=tmp_path).engine == "supertonic"
    )
    assert resolve_local_tts_model(model_id=None, models_root=tmp_path).engine == "kokoro"


@pytest.mark.unit_no_db
def test_local_stt_service_discovers_streaming_zipformer(tmp_path) -> None:
    from app.deepspace.services.voice.stt_service import list_local_stt_models

    stt_dir = tmp_path / "stt" / "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06"
    stt_dir.mkdir(parents=True)
    for fname in (
        "encoder-epoch-99-avg-1-chunk-16-left-128.int8.onnx",
        "decoder-epoch-99-avg-1-chunk-16-left-128.int8.onnx",
        "joiner-epoch-99-avg-1-chunk-16-left-128.int8.onnx",
        "tokens.txt",
    ):
        (stt_dir / fname).write_bytes(b"data")

    nemo_dir = (
        tmp_path / "stt" / "sherpa-onnx-nemo-fast-conformer-transducer-en-de-es-fr-14288-int8"
    )
    nemo_dir.mkdir(parents=True)
    for fname in (
        "encoder.int8.onnx",
        "decoder.int8.onnx",
        "joiner.int8.onnx",
        "tokens.txt",
    ):
        (nemo_dir / fname).write_bytes(b"data")

    specs = list_local_stt_models(models_root=tmp_path)
    engines = {spec.model_id: spec.engine for spec in specs}
    assert engines == {
        "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06": "streaming_zipformer",
        "sherpa-onnx-nemo-fast-conformer-transducer-en-de-es-fr-14288-int8": "nemo_transducer",
    }


@pytest.mark.unit_no_db
def test_sentence_stream_chunker_splits_incrementally_and_strips_think() -> None:
    from app.voice.services.pipeline_runtime import (
        AdaptiveEndpointing,
        SentenceStreamChunker,
    )

    chunker = SentenceStreamChunker(min_sentence_len=15)
    assert chunker.push("<think>hidden plan") == []
    assert chunker.push("ning</think>Version 2.1 is ready! ") == []
    out = chunker.push("It runs on CPU fast. Now let us test the next part")
    assert out == ["Version 2.1 is ready!", "It runs on CPU fast."]
    tail = chunker.flush()
    assert tail == "Now let us test the next part"

    ep = AdaptiveEndpointing(min_delay=0.4, max_delay=1.1)
    assert ep.current_delay("Done.") < ep.current_delay("Wait and")


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_stream_pipeline_reply_sentences_yields_per_sentence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.providers.services.core.registry as registry_mod
    import app.voice.api.aevora as aevora_api

    class _FakeChatProvider:
        async def stream_generate_events(self, _req):
            yield {
                "type": "delta",
                "text": "<think>plan</think>First sentence is long enough. ",
            }
            yield {"type": "delta", "text": "Second sentence follows right after."}

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _candidate: _FakeChatProvider(),
    )

    fake_provider = SimpleNamespace(
        id="prov-lmstudio",
        provider_type="lmstudio",
        display_name="LM Studio",
        default_chat_model="qwen2.5-7b-instruct",
        api_base_url="http://localhost:1234/v1",
        priority=100,
        metadata_json={},
    )
    collected = [
        s
        async for s in aevora_api._stream_pipeline_reply_sentences(
            settings=SimpleNamespace(),
            provider=fake_provider,
            api_key=None,
            llm_model="qwen2.5-7b-instruct",
            system_instruction="You are Aevora.",
            history=[],
            user_text="Go.",
        )
    ]
    assert collected == [
        "First sentence is long enough.",
        "Second sentence follows right after.",
    ]


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_stream_pipeline_reply_sentences_executes_tools_and_normalizes_preemptive_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.providers.services.core.registry as registry_mod
    import app.voice.api.aevora as aevora_api
    from app.voice.services.pipeline_runtime import (
        merge_tool_call_deltas,
        normalize_transcript_key,
    )

    assert normalize_transcript_key("Hello, world!") == "hello world"
    acc: dict[int, dict[str, str]] = {}
    merge_tool_call_deltas(
        acc,
        [
            {
                "index": 0,
                "id": "call_1",
                "function": {"name": "web_search", "arguments": '{"query":'},
            },
            {"index": 0, "function": {"arguments": '"averqel"}'}},
        ],
    )
    assert acc[0]["name"] == "web_search"
    assert acc[0]["arguments"] == '{"query":"averqel"}'

    calls: list[dict[str, object]] = []
    turn_counter = 0

    class _ToolChatProvider:
        async def stream_generate_events(self, _req):
            nonlocal turn_counter
            turn_counter += 1
            if turn_counter == 1:
                yield {
                    "type": "tool_calls_delta",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_99",
                            "function": {
                                "name": "aevora_remember",
                                "arguments": '{"key":"lang"}',
                            },
                        }
                    ],
                }
            else:
                yield {"type": "delta", "text": "I saved that preference for you!"}

    async def _fake_exec(name, args, **_kwargs):
        return {"saved": True, "name": name, "args": args}

    async def _on_tool(evt: dict[str, object]) -> None:
        calls.append(evt)

    monkeypatch.setattr(
        registry_mod.ProviderRegistry,
        "get_chat_provider_from_selection",
        lambda _self, _candidate: _ToolChatProvider(),
    )
    monkeypatch.setattr(aevora_api, "execute_aevora_tool", _fake_exec)

    fake_provider = SimpleNamespace(
        id="prov-lmstudio",
        provider_type="lmstudio",
        display_name="LM Studio",
        default_chat_model="qwen2.5-7b-instruct",
        api_base_url="http://localhost:1234/v1",
        priority=100,
        metadata_json={},
    )
    out = [
        s
        async for s in aevora_api._stream_pipeline_reply_sentences(
            settings=SimpleNamespace(),
            provider=fake_provider,
            api_key=None,
            llm_model="qwen2.5-7b-instruct",
            system_instruction="You are Aevora.",
            history=[],
            user_text="Remember my language.",
            auth=SimpleNamespace(),
            session_id=uuid.uuid4(),
            on_tool_event=_on_tool,
        )
    ]

    assert out == ["I saved that preference for you!"]
    assert [c["type"] for c in calls] == ["tool_call", "tool_result"]
    assert calls[0]["name"] == "aevora_remember"
    assert calls[1]["status"] == "done"


@pytest.mark.unit_no_db
def test_groq_voice_model_discovery_and_health_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """VoiceApiProvider discovers Groq Whisper/Orpheus voice models and checks /models health."""
    import httpx

    from app.providers.services.adapters.voice_api_provider import VoiceApiProvider

    seen_urls: list[str] = []

    class _Client:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *_args) -> None:
            return None

        def get(self, url: str, **_kwargs) -> SimpleNamespace:
            seen_urls.append(url)
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "data": [
                        {"id": "llama-3.3-70b-versatile", "context_window": 131072},
                        {"id": "whisper-large-v3-turbo", "context_window": 448},
                        {"id": "canopylabs/orpheus-v1-english", "context_window": 4000},
                    ]
                },
                text="ok",
            )

    monkeypatch.setattr(httpx, "Client", _Client)
    adapter = VoiceApiProvider(
        "groq", base_url="https://api.groq.com/openai/v1", api_key="gsk_test"
    )
    voice_models = adapter.list_voice_models()
    assert [m.name for m in voice_models] == [
        "canopylabs/orpheus-v1-english",
        "whisper-large-v3-turbo",
    ]
    assert all(m.kind == "voice" for m in voice_models)
    assert voice_models[0].capabilities["voice_role"] == "tts"
    assert voice_models[1].capabilities["voice_role"] == "stt"

    health = adapter.health_check()
    assert health.status == "healthy"
    assert seen_urls == [
        "https://api.groq.com/openai/v1/models",
        "https://api.groq.com/openai/v1/models",
    ]
