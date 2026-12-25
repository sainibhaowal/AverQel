from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.providers.services.catalog.reasoning_capability_discovery import (
    DiscoveredReasoningCapability,
    ReasoningDiscoveryResult,
    _OllamaProbe,
    _OpenAICompatibleProbe,
)


def _make_provider(
    provider_type: str = "openai-compatible",
    base_url: str = "http://localhost:1234",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        provider_type=provider_type,
        api_base_url=base_url,
        supports_chat=True,
        supports_embeddings=False,
        supports_reranking=False,
        metadata_json={},
        timeout_seconds=30,
    )


class _FakeResponse:
    def __init__(self, status_code: int, json_data: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self._json = json_data
        self.text = text

    def json(self) -> Any:
        return self._json


class _FakeHttpClient:
    def __init__(self, responses: dict[str, _FakeResponse]) -> None:
        self._responses = responses
        self.calls: list[str] = []

    def get(self, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append(("GET", url))
        return self._responses.get(url, _FakeResponse(404))

    def post(self, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append(("POST", url))
        return self._responses.get(url, _FakeResponse(404))

    def close(self) -> None:
        return None


@pytest.fixture()
def fake_http() -> _FakeHttpClient:
    return _FakeHttpClient({})


@pytest.fixture()
def probe(fake_http: _FakeHttpClient) -> _OpenAICompatibleProbe:
    provider = _make_provider()
    return _OpenAICompatibleProbe(provider=provider, api_key="test-key", http_client=fake_http)


def test_openai_catalog_probe_detects_efforts(
    probe: _OpenAICompatibleProbe, fake_http: _FakeHttpClient
) -> None:
    fake_http._responses = {
        "http://localhost:1234/v1/models": _FakeResponse(
            200,
            {
                "data": [
                    {
                        "id": "deepseek-chat",
                        "metadata": {
                            "reasoning": {
                                "supported_efforts": ["low", "high", "extreme_high"],
                                "effort_values": {
                                    "low": "low",
                                    "high": "high",
                                    "extreme_high": "max",
                                },
                                "toggle_parameter": False,
                                "default_reasoning_effort": "high",
                            }
                        },
                    }
                ]
            },
        ),
    }
    result = probe.probe("deepseek-chat")
    assert result.reasoning_capabilities_known is True
    assert result.supported_reasoning_efforts == ["low", "high", "extreme_high"]
    assert result.reasoning_effort_values == {
        "low": "low",
        "high": "high",
        "extreme_high": "max",
    }
    assert result.supports_reasoning is True
    assert result.default_reasoning_effort == "high"
    assert result.discovery_method == "openai_catalog"


def test_openai_catalog_probe_reads_modern_reasoning_and_variant_metadata(
    probe: _OpenAICompatibleProbe, fake_http: _FakeHttpClient
) -> None:
    fake_http._responses = {
        "http://localhost:1234/v1/models": _FakeResponse(
            200,
            {
                "data": [
                    {
                        "id": "native-reasoner",
                        "capabilities": {
                            "reasoning": {
                                "supported": True,
                                "effort": ["none", "low", "medium", "high", "xhigh", "max"],
                            }
                        },
                        "variants": [{"id": "max", "settings": {"reasoningEffort": "max"}}],
                    }
                ]
            },
        ),
    }

    result = probe.probe("native-reasoner")

    assert result.reasoning_capabilities_known is True
    assert result.supported_reasoning_efforts == [
        "none",
        "low",
        "medium",
        "high",
        "very_high",
        "extreme_high",
    ]
    assert result.reasoning_effort_values["extreme_high"] == "max"
    assert result.discovery_method == "openai_catalog"


def test_openai_catalog_probe_negative_when_no_metadata(
    probe: _OpenAICompatibleProbe, fake_http: _FakeHttpClient
) -> None:
    fake_http._responses = {
        "http://localhost:1234/v1/models": _FakeResponse(200, {"data": []}),
    }
    result = probe.probe("unknown-model")
    assert result.reasoning_capabilities_known is True
    assert result.supported_reasoning_efforts == []
    assert result.supports_reasoning is False
    assert result.discovery_method == "openai_probe_negative"


def test_ollama_probe_detects_thinking(
    fake_http: _FakeHttpClient,
) -> None:
    provider = _make_provider(provider_type="ollama", base_url="http://localhost:11434")
    probe = _OllamaProbe(provider=provider, api_key=None, http_client=fake_http)
    fake_http._responses = {
        "http://localhost:11434/api/show": _FakeResponse(
            200,
            {"options": {"num_think": 1}, "details": {"thinking": True}},
        ),
    }
    result = probe.probe("qwen3:8b")
    assert result.reasoning_capabilities_known is True
    assert result.supports_reasoning is True
    assert result.supports_thinking_toggle is True
    assert result.supported_reasoning_efforts == ["on"]
    assert result.discovery_method == "ollama_show"


def test_discovery_result_dataclass() -> None:
    item = DiscoveredReasoningCapability(
        model_name="test-model",
        model_kind="chat",
        reasoning_capabilities_known=True,
        supported_reasoning_efforts=["low", "medium", "high"],
        reasoning_effort_values={"low": "low", "medium": "medium", "high": "high"},
        supports_reasoning=True,
        supports_thinking_toggle=False,
        request_controls_on=["reasoning_effort"],
        request_controls_off=[],
        default_reasoning_effort="medium",
        reasoning_visibility="provider_exposed",
        discovery_method="openai_catalog",
    )
    result = ReasoningDiscoveryResult(
        provider_config_id=uuid4(),
        provider_type="openai-compatible",
        discovered=[item],
        skipped=[],
        errors=[],
    )
    assert len(result.discovered) == 1
    assert result.discovered[0].model_name == "test-model"
    assert result.errors == []
