import pytest

from app.providers.services.catalog.models_catalog import (
    calculate_usage_cost,
    lookup_model_catalog_entry,
)
from app.providers.services.catalog.reasoning_capabilities import reasoning_capabilities
from app.providers.services.utils.context_window import resolve_verified_context_window
from app.providers.services.utils.usage_normalizer import normalize_chat_usage

pytestmark = pytest.mark.unit_no_db


def test_models_catalog_resolves_opencode_zen_context_and_efforts():
    entry = lookup_model_catalog_entry("nemotron-3.5-lightning-free", provider_type="opencode-zen")
    assert entry is not None
    assert entry.context_window == 262_144
    assert entry.reasoning_supported is True
    assert entry.reasoning_efforts == ("low", "medium", "high")

    verified = resolve_verified_context_window(
        "nemotron-3.5-lightning-free", provider_type="opencode-zen"
    )
    assert verified.context_window == 262_144

    caps = reasoning_capabilities("opencode-zen", "nemotron-3.5-lightning-free")
    assert caps["reasoning_capabilities_known"] is True
    assert caps["supports_reasoning"] is True
    assert caps["supported_reasoning_efforts"] == ["low", "medium", "high"]


def test_models_catalog_resolves_anthropic_and_openai_variants():
    claude = lookup_model_catalog_entry("claude-opus-4-8", provider_type="opencode-zen")
    assert claude is not None
    assert claude.context_window == 1_000_000
    assert claude.reasoning_efforts == ("low", "medium", "high", "xhigh", "max")

    gpt5 = lookup_model_catalog_entry("gpt-5.1", provider_type="openai")
    assert gpt5 is not None
    assert gpt5.context_window == 400_000
    assert gpt5.reasoning_efforts == ("none", "low", "medium", "high")


def test_usage_normalizer_extracts_reasoning_tokens_and_cost():
    normalized = normalize_chat_usage(
        {
            "prompt_tokens": 1000,
            "completion_tokens": 250,
            "prompt_tokens_details": {"cached_tokens": 400},
            "completion_tokens_details": {"reasoning_tokens": 120},
        }
    )
    assert normalized["input_tokens"] == 1000
    assert normalized["output_tokens"] == 250
    assert normalized["cached_input_tokens"] == 400
    assert normalized["reasoning_tokens"] == 120
    assert normalized["usage_source"] == "provider"

    cost = calculate_usage_cost(
        "gpt-5.1",
        provider_type="openai",
        usage={"input_tokens": 1_000_000, "output_tokens": 1_000_000, "cached_input_tokens": 0},
    )
    assert cost == pytest.approx(11.25)

    free_cost = calculate_usage_cost(
        "nemotron-3.5-lightning-free",
        provider_type="opencode-zen",
        usage={"input_tokens": 78_148, "output_tokens": 350, "reasoning_tokens": 407},
    )
    assert free_cost == 0.0
