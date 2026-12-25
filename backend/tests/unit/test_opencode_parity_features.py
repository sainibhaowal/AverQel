from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.deepspace.services.runtime.instruction_discovery import (
    discover_workspace_instructions,
    format_workspace_instructions_prompt,
)
from app.deepspace.services.runtime.permission_rules import evaluate_tool_permission
from app.providers.services.catalog.models_catalog import (
    get_catalog_status,
    lookup_model_catalog_entry,
    sync_live_models_catalog,
)
from app.providers.services.catalog.reasoning_capabilities import resolve_thinking_payload_overlay
from app.providers.services.utils.model_retry import (
    RETRY_AFTER_MAX_MS,
    compute_retry_delay_ms,
    is_retryable_provider_error,
    parse_retry_after_ms,
)
from app.providers.services.utils.usage_normalizer import (
    extract_rate_limit_headers,
    get_provider_rate_limits,
    record_provider_rate_limits,
)

pytestmark = pytest.mark.unit_no_db


def test_live_models_catalog_sync_updates_catalog_and_handles_304(tmp_path: Path):
    payload = {
        "opencode": {
            "models": {
                "live-test-model": {
                    "limit": {"context": 512_000, "output": 32_768},
                    "capabilities": {"reasoning": {"supported": True, "effort": ["low", "high"]}},
                    "recommended_api": "chat-completions",
                    "cost": {"text": {"input": {"price": 1.0}, "output": {"price": 2.0}}},
                }
            }
        }
    }
    resp_200 = MagicMock(status_code=200, headers={"etag": '"v1"'})
    resp_200.json.return_value = payload
    resp_200.raise_for_status.return_value = None

    resp_304 = MagicMock(status_code=304, headers={})

    with patch(
        "app.providers.services.catalog.models_catalog._LIVE_CACHE_PATH", tmp_path / "cat.json"
    ):
        with patch("app.providers.services.catalog.models_catalog.httpx.Client") as client_cls:
            client_cls.return_value.__enter__.return_value.get.return_value = resp_200
            status = sync_live_models_catalog(force=True)
            assert status["source"] == "live"
            assert status["etag"] == '"v1"'
            entry = lookup_model_catalog_entry("live-test-model", provider_type="opencode-zen")
            assert entry is not None
            assert entry.context_window == 512_000
            assert entry.reasoning_efforts == ("low", "high")

            client_cls.return_value.__enter__.return_value.get.return_value = resp_304
            status_304 = sync_live_models_catalog(force=False)
            assert status_304["source"] == "live"
            assert get_catalog_status()["provider_count"] >= 1


def test_rate_limit_header_extraction_and_store():
    headers = {
        "x-ratelimit-limit-requests": "100",
        "x-ratelimit-remaining-requests": "42",
        "x-ratelimit-reset-requests": "12s",
        "x-ratelimit-limit-tokens": "200000",
        "x-ratelimit-remaining-tokens": "150000",
    }
    parsed = extract_rate_limit_headers(headers)
    assert parsed is not None
    assert parsed["requests_limit"] == 100
    assert parsed["requests_remaining"] == 42
    assert parsed["tokens_remaining"] == 150000

    record_provider_rate_limits("openai:gpt-5.1", headers)
    stored = get_provider_rate_limits("openai:gpt-5.1")
    assert stored["requests_remaining"] == 42


def test_thinking_payload_overlays_across_protocols(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.providers.services.catalog.models_catalog.lookup_model_catalog_entry",
        lambda model_name, provider_type=None: (
            SimpleNamespace(recommended_api="responses")
            if model_name == "gpt-5.1" and provider_type == "openai"
            else None
        ),
    )
    resp = resolve_thinking_payload_overlay("openai", "gpt-5.1", "high")
    assert resp == {
        "reasoning": {"effort": "high", "summary": "auto"},
        "include": ["reasoning.encrypted_content"],
    }

    claude = resolve_thinking_payload_overlay(
        "anthropic", "claude-opus-4-8", "max", max_output_tokens=16_000
    )
    assert claude["thinking"] == {"type": "enabled", "budget_tokens": 15_999}
    assert claude["output_config"] == {"effort": "max"}

    google = resolve_thinking_payload_overlay("google", "gemini-3.7-flash", "medium")
    assert google == {"thinking_config": {"thinking_level": "medium", "include_thoughts": True}}

    nim = resolve_thinking_payload_overlay(
        "nvidia-nim", "nvidia/nemotron-3.5-super-vl-120b-a12b", "thinking"
    )
    assert nim == {"chat_template_kwargs": {"enable_thinking": True}}


def test_model_retry_policy():
    assert parse_retry_after_ms({"Retry-After": "5"}) == 5000
    assert parse_retry_after_ms({"Retry-After": "999999"}) == RETRY_AFTER_MAX_MS
    assert is_retryable_provider_error(status_code=429) is True
    assert is_retryable_provider_error(status_code=400, headers={"x-should-retry": "true"}) is True
    assert (
        is_retryable_provider_error(status_code=429, headers={"x-should-retry": "false"}) is False
    )
    assert is_retryable_provider_error(error_code="ENOTFOUND") is True
    assert compute_retry_delay_ms(2, retry_after_ms=6000, jitter=False) == 6000


def test_instruction_discovery_and_permission_rules(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("Always run unit tests.", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "CLAUDE.md").write_text("Keep helpers concise.", encoding="utf-8")

    discovered = discover_workspace_instructions(sub)
    names = [item["name"] for item in discovered]
    assert "AGENTS.md" in names
    assert "CLAUDE.md" in names
    prompt = format_workspace_instructions_prompt(sub)
    assert "Always run unit tests." in prompt

    rules = [
        {"tool": "read_file", "pattern": "*", "action": "allow"},
        {"tool": "run_command", "pattern": "pytest*", "action": "allow"},
        {"tool": "run_command", "pattern": "rm -rf*", "action": "deny"},
    ]
    assert evaluate_tool_permission("read_file", "foo.py", rules) == "allow"
    assert evaluate_tool_permission("run_command", "pytest -q", rules) == "allow"
    assert evaluate_tool_permission("run_command", "rm -rf /", rules) == "deny"
    assert evaluate_tool_permission("write_file", "bar.py", rules) == "ask"
