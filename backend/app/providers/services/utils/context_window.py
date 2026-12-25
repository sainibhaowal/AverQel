from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True, frozen=True)
class ContextWindowResolution:
    context_window: int | None
    source: str | None = None


def coerce_positive_int(value: Any) -> int | None:
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, float) and value > 0:
        return int(value)
    if isinstance(value, str):
        stripped = value.strip().replace(",", "").replace("_", "")
        if stripped.isdigit():
            parsed = int(stripped)
            if parsed > 0:
                return parsed
    return None


def extract_context_window(
    payload: Any,
    *,
    candidate_keys: Iterable[str] = (),
) -> int | None:
    normalized_candidates = {
        _normalize_context_key(key)
        for key in candidate_keys
        if isinstance(key, str) and key.strip()
    }

    def walk(value: Any) -> int | None:
        if isinstance(value, dict):
            for key, nested_value in value.items():
                normalized_key = _normalize_context_key(str(key))
                if normalized_key in normalized_candidates:
                    coerced = coerce_positive_int(nested_value)
                    if coerced is not None:
                        return coerced
                found = walk(nested_value)
                if found is not None:
                    return found
        elif isinstance(value, list):
            for nested_value in value:
                found = walk(nested_value)
                if found is not None:
                    return found
        return None

    return walk(payload)


def extract_max_output_tokens(payload: Any) -> int | None:
    """Read a model's advertised output-token limit when an API exposes one.

    Provider model-list responses are not standardized.  This deliberately
    recognizes only explicit output-limit field names and never guesses a
    limit from a context window.  ``None`` means the provider should apply its
    own model default.
    """
    output_keys = {
        _normalize_context_key(key)
        for key in (
            "max_output_tokens",
            "maxOutputTokens",
            "max_output",
            "maxOutput",
            "max_completion_tokens",
            "maxCompletionTokens",
            "max_completion_length",
            "maxCompletionLength",
            "output_token_limit",
            "outputTokenLimit",
            "output_tokens_limit",
            "outputTokensLimit",
        )
    }

    def walk(value: Any) -> int | None:
        if isinstance(value, dict):
            for key, nested_value in value.items():
                if _normalize_context_key(str(key)) in output_keys:
                    coerced = coerce_positive_int(nested_value)
                    if coerced is not None:
                        return coerced
                found = walk(nested_value)
                if found is not None:
                    return found
        elif isinstance(value, list):
            for nested_value in value:
                found = walk(nested_value)
                if found is not None:
                    return found
        return None

    return walk(payload)


def resolve_verified_context_window(
    model_name: str,
    *,
    provider_type: str | None = None,
) -> ContextWindowResolution:
    normalized_model = _normalize_context_key(model_name)
    normalized_provider = _normalize_context_key(provider_type or "")

    # Explicit, provider-specific limits from verified documentation take
    # precedence over model catalogs, which can lag or round context lengths.
    if not normalized_provider or normalized_provider in _VERIFIED_CONTEXT_WINDOW_PROVIDER_TYPES:
        for predicate, limit, source in _VERIFIED_CONTEXT_WINDOW_RULES:
            if predicate(normalized_model):
                return ContextWindowResolution(limit, source)

    from app.providers.services.catalog.models_catalog import lookup_model_catalog_entry

    catalog_entry = lookup_model_catalog_entry(model_name, provider_type=provider_type)
    if catalog_entry is not None and catalog_entry.context_window is not None:
        return ContextWindowResolution(
            catalog_entry.context_window,
            f"models_catalog:{catalog_entry.provider_id}",
        )

    if normalized_provider and normalized_provider not in _VERIFIED_CONTEXT_WINDOW_PROVIDER_TYPES:
        return ContextWindowResolution(None, None)
    return ContextWindowResolution(None, None)


def _normalize_context_key(key: str) -> str:
    return "".join(ch for ch in key.lower() if ch.isalnum())


_VERIFIED_CONTEXT_WINDOW_PROVIDER_TYPES = {
    "anthropic",
    "custom",
    "deepseek",
    "fireworks",
    "google",
    "groq",
    "groqopenaicompatible",
    "lmstudio",
    "larprouter",
    "ollama",
    "mistral",
    "opencodezen",
    "openai",
    "openaicompatible",
    "openrouter",
    "perplexity",
    "together",
    "vllm",
}

_VERIFIED_CONTEXT_WINDOW_RULES: tuple[tuple[Callable[[str], bool], int, str], ...] = (
    (
        lambda model: "gptoss" in model,
        131_072,
        "official_docs:groq",
    ),
    (
        lambda model: model.startswith("minimaxm2"),
        204_800,
        "official_docs:minimax",
    ),
    (
        lambda model: (
            model.startswith("nemotron3super")
            or model.startswith("nemotron4")
            or "nemotron3ultra" in model
        ),
        1_048_576,
        "official_docs:nvidia",
    ),
    (
        lambda model: model.startswith("qwen3coder480b") or model.startswith("qwen25coder"),
        256_000,
        "official_docs:qwen",
    ),
    (
        lambda model: model.startswith("qwen3") or model.startswith("qwen25"),
        128_000,
        "official_docs:qwen",
    ),
    (
        # DeepSeek's current V4 API models use these public aliases. Both
        # expose a 1M-token context window in the official model catalogue.
        lambda model: model.startswith("deepseekflash") or model.startswith("deepseekv4"),
        1_048_576,
        "official_docs:deepseek",
    ),
    (
        lambda model: model.startswith("deepseekr1") or model.startswith("deepseekv3"),
        64_000,
        "official_docs:deepseek",
    ),
    (
        lambda model: model.startswith("deepseekv25") or model.startswith("deepseekcoder"),
        128_000,
        "official_docs:deepseek",
    ),
    (
        lambda model: model.startswith("kimik25")
        or model
        in {
            "kimik20905preview",
            "kimik2turbopreview",
            "kimik2thinking",
            "kimik2thinkingturbo",
            "kimik25",
            "kimik25pro",
        },
        256_000,
        "official_docs:moonshot",
    ),
    (
        lambda model: model.startswith("gemini3") or model.startswith("gemini25"),
        1_048_576,
        "official_docs:google",
    ),
    (
        lambda model: model.startswith("gemma4") or model.startswith("gemma3"),
        128_000,
        "official_docs:google",
    ),
    (
        lambda model: model
        in {
            "claudeopus4",
            "claudeopus41",
            "claudesonnet4",
            "claudesonnet41",
            "claudesonnet45",
            "claudecode4",
        },
        200_000,
        "official_docs:anthropic",
    ),
    (
        lambda model: model.startswith("claude37") or model.startswith("claude37"),
        200_000,
        "official_docs:anthropic",
    ),
    (
        lambda model: model
        in {
            "gpt51",
            "gpt51codex",
            "gpt51codexmax",
            "gpt51codexmini",
            "gpt5",
            "gpt5codex",
            "gpt5codexmax",
            "gpt5codexmini",
            "gpt41reasoning",
            "gpt4oreasoning",
        },
        400_000,
        "official_docs:openai",
    ),
    (
        lambda model: model
        in {
            "gpt51chatlatest",
            "gpt5chatlatest",
            "gpt41",
            "gpt4o",
            "gpt4omini",
        },
        128_000,
        "official_docs:openai",
    ),
    (
        lambda model: model.startswith("o1") or model.startswith("o3") or model.startswith("o4"),
        200_000,
        "official_docs:openai",
    ),
    (
        lambda model: model.startswith("llama31")
        or model.startswith("llama32")
        or model.startswith("llama33"),
        128_000,
        "official_docs:meta",
    ),
    (
        lambda model: model.startswith("llama4"),
        256_000,
        "official_docs:meta",
    ),
    (
        lambda model: model.startswith("mistrallarge") or model.startswith("mistralreasoning"),
        128_000,
        "official_docs:mistral",
    ),
)
