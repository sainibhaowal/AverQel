"""Unit tests for native Aevora voice capability reporting."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.system.api import capabilities

pytestmark = pytest.mark.unit_no_db


def _auth() -> AuthContext:
    return AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        token_id="capabilities-test-token",
    )


def test_get_capabilities_reports_native_voice_signals(monkeypatch) -> None:
    monkeypatch.setattr(capabilities, "is_webrtc_available", lambda: False)
    monkeypatch.setattr(capabilities, "list_local_stt_models", lambda: [object()])
    monkeypatch.setattr(capabilities, "list_local_tts_models", lambda: [])
    monkeypatch.setattr(capabilities, "has_enabled_voice_provider", lambda *_args, **_kwargs: True)

    response = capabilities.get_capabilities(
        settings=get_settings(),
        auth=_auth(),
        db=object(),
    )

    assert response.voice_enabled is True
    assert response.voice_webrtc_available is False
    assert response.voice_local_stt_available is True
    assert response.voice_local_tts_available is False
    assert response.voice_provider_configured is True


def test_get_capabilities_voice_disabled_when_no_native_signal(monkeypatch) -> None:
    monkeypatch.setattr(capabilities, "is_webrtc_available", lambda: False)
    monkeypatch.setattr(capabilities, "list_local_stt_models", lambda: [])
    monkeypatch.setattr(capabilities, "list_local_tts_models", lambda: [])
    monkeypatch.setattr(capabilities, "has_enabled_voice_provider", lambda *_args, **_kwargs: False)

    response = capabilities.get_capabilities(
        settings=get_settings(),
        auth=_auth(),
        db=None,
    )

    assert response.voice_enabled is False
    assert response.voice_webrtc_available is False
    assert response.voice_local_stt_available is False
    assert response.voice_local_tts_available is False
    assert response.voice_provider_configured is False


@pytest.mark.parametrize(
    ("signal", "attribute"),
    [
        ("is_webrtc_available", "voice_webrtc_available"),
        ("list_local_stt_models", "voice_local_stt_available"),
        ("list_local_tts_models", "voice_local_tts_available"),
    ],
)
def test_get_capabilities_voice_enabled_for_each_local_signal(
    monkeypatch,
    signal: str,
    attribute: str,
) -> None:
    monkeypatch.setattr(capabilities, "is_webrtc_available", lambda: False)
    monkeypatch.setattr(capabilities, "list_local_stt_models", lambda: [])
    monkeypatch.setattr(capabilities, "list_local_tts_models", lambda: [])
    if signal == "is_webrtc_available":
        monkeypatch.setattr(capabilities, signal, lambda: True)
    else:
        monkeypatch.setattr(capabilities, signal, lambda: [object()])
    monkeypatch.setattr(capabilities, "has_enabled_voice_provider", lambda *_args, **_kwargs: False)

    response = capabilities.get_capabilities(
        settings=get_settings(),
        auth=_auth(),
        db=None,
    )

    assert response.voice_enabled is True
    assert getattr(response, attribute) is True


def test_has_enabled_voice_provider_checks_enabled_accessible_providers(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _FakeRepo:
        def __init__(self, _db) -> None:
            pass

        def list_by_tenant(self, *, tenant_id, owner_user_id):
            captured["tenant_id"] = tenant_id
            captured["owner_user_id"] = owner_user_id
            return [
                SimpleNamespace(
                    enabled=False,
                    provider_type="cartesia",
                    metadata_json={},
                ),
                SimpleNamespace(
                    enabled=True,
                    provider_type="openai",
                    metadata_json={"supports_voice": True},
                ),
            ]

    monkeypatch.setattr(capabilities, "ProviderConfigsRepository", _FakeRepo)
    monkeypatch.setattr(capabilities, "set_db_tenant_context", lambda *_args: None)
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()

    assert capabilities.has_enabled_voice_provider(
        SimpleNamespace(execute=lambda *_args, **_kwargs: None),
        tenant_id=tenant_id,
        user_id=user_id,
    )
    assert captured == {"tenant_id": tenant_id, "owner_user_id": user_id}


def test_has_enabled_voice_provider_ignores_non_voice_and_fails_closed(monkeypatch) -> None:
    class _NonVoiceRepo:
        def __init__(self, _db) -> None:
            pass

        def list_by_tenant(self, **_kwargs):
            return [
                SimpleNamespace(enabled=True, provider_type="openai", metadata_json={}),
                SimpleNamespace(enabled=False, provider_type="cartesia", metadata_json={}),
            ]

    monkeypatch.setattr(capabilities, "ProviderConfigsRepository", _NonVoiceRepo)
    monkeypatch.setattr(capabilities, "set_db_tenant_context", lambda *_args: None)
    fake_db = SimpleNamespace(execute=lambda *_args, **_kwargs: None)
    assert not capabilities.has_enabled_voice_provider(
        fake_db,
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )

    class _FailingRepo:
        def __init__(self, _db) -> None:
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(capabilities, "ProviderConfigsRepository", _FailingRepo)
    assert not capabilities.has_enabled_voice_provider(
        fake_db,
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )
