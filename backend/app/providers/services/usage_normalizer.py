"""Provider-neutral usage and rate-limit normalization for cache-aware diagnostics."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

_PROVIDER_RATE_LIMITS: dict[str, dict[str, Any]] = {}


def extract_rate_limit_headers(headers: Mapping[str, str] | None) -> dict[str, Any] | None:
    """Extract normalized request/token rate-limit and reset metadata from HTTP headers."""
    if not headers:
        return None
    lowered = {str(k).lower(): str(v).strip() for k, v in headers.items()}

    def first_int(*keys: str) -> int | None:
        for key in keys:
            raw = lowered.get(key)
            if raw is not None and raw.isdigit():
                return int(raw)
        return None

    def first_str(*keys: str) -> str | None:
        for key in keys:
            raw = lowered.get(key)
            if raw:
                return raw
        return None

    req_limit = first_int("x-ratelimit-limit-requests", "anthropic-ratelimit-requests-limit")
    req_rem = first_int("x-ratelimit-remaining-requests", "anthropic-ratelimit-requests-remaining")
    req_reset = first_str("x-ratelimit-reset-requests", "anthropic-ratelimit-requests-reset")

    tok_limit = first_int("x-ratelimit-limit-tokens", "anthropic-ratelimit-tokens-limit")
    tok_rem = first_int("x-ratelimit-remaining-tokens", "anthropic-ratelimit-tokens-remaining")
    tok_reset = first_str("x-ratelimit-reset-tokens", "anthropic-ratelimit-tokens-reset")
    retry_after = first_str("retry-after", "retry-after-ms")

    if all(
        v is None
        for v in (req_limit, req_rem, req_reset, tok_limit, tok_rem, tok_reset, retry_after)
    ):
        return None

    return {
        "requests_limit": req_limit,
        "requests_remaining": req_rem,
        "requests_reset": req_reset,
        "tokens_limit": tok_limit,
        "tokens_remaining": tok_rem,
        "tokens_reset": tok_reset,
        "retry_after": retry_after,
        "observed_at": datetime.now(tz=UTC).isoformat(),
    }


def record_provider_rate_limits(
    provider_key: str,
    headers: Mapping[str, str] | None,
) -> dict[str, Any] | None:
    parsed = extract_rate_limit_headers(headers)
    if parsed is not None and provider_key:
        _PROVIDER_RATE_LIMITS[provider_key] = parsed
    return parsed


def get_provider_rate_limits(provider_key: str | None = None) -> dict[str, Any]:
    if provider_key:
        return dict(_PROVIDER_RATE_LIMITS.get(provider_key) or {})
    return {k: dict(v) for k, v in _PROVIDER_RATE_LIMITS.items()}


def _first_int(payload: dict[str, Any], *keys: str) -> int | None:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, int) and value >= 0:
            return value
    return None


def normalize_chat_usage(usage: object) -> dict[str, int | None | str]:
    """Normalize common OpenAI, Anthropic, Gemini, and OpenResponses fields."""
    raw = usage if isinstance(usage, dict) else {}
    prompt_details = raw.get("prompt_tokens_details") or raw.get("input_token_details")
    completion_details = raw.get("completion_tokens_details") or raw.get("output_token_details")
    prompt = _first_int(
        raw,
        "prompt_tokens",
        "input_tokens",
        "promptTokenCount",
        "inputTokenCount",
        # Ollama's native generate API calls these prompt/eval counts.  The
        # desktop adapter normally uses its OpenAI-compatible endpoint, but
        # accepting the native names keeps diagnostics correct for local
        # runtimes and future adapters too.
        "prompt_eval_count",
        "promptEvalCount",
    )
    output = _first_int(
        raw,
        "completion_tokens",
        "output_tokens",
        "candidatesTokenCount",
        "outputTokenCount",
        "eval_count",
        "evalCount",
    )
    cached = _first_int(
        raw,
        "cached_tokens",
        "cache_read_input_tokens",
        "cache_read_tokens",
        "cachedContentTokenCount",
        "cache_read",
    )
    written = _first_int(
        raw,
        "cache_creation_input_tokens",
        "cache_write_input_tokens",
        "cache_creation_tokens",
        "cache_write",
    )
    reasoning = _first_int(
        raw,
        "reasoning_tokens",
        "thinking_tokens",
        "thoughtsTokenCount",
        "thoughts_token_count",
        "reasoningTokens",
    )
    if isinstance(prompt_details, dict):
        cached = (
            cached
            if cached is not None
            else _first_int(prompt_details, "cached_tokens", "cache_read")
        )
    if isinstance(completion_details, dict):
        output = (
            output
            if output is not None
            else _first_int(completion_details, "tokens", "output_tokens")
        )
        reasoning = (
            reasoning
            if reasoning is not None
            else _first_int(
                completion_details,
                "reasoning_tokens",
                "thinking_tokens",
                "thoughts_token_count",
                "reasoningTokens",
            )
        )
    return {
        "input_tokens": prompt,
        "output_tokens": output,
        "cached_input_tokens": cached,
        "cache_write_input_tokens": written,
        "reasoning_tokens": reasoning,
        "usage_source": (
            "provider"
            if any(value is not None for value in (prompt, output, cached, written, reasoning))
            else "unavailable"
        ),
    }
