"""Pure browser policy and redaction checks that run without a database."""

from __future__ import annotations

import pytest

from app.browser.services.actions import BROWSER_ACTION_SET, public_browser_arguments
from app.browser.services.policy import (
    BrowserPolicyError,
    browser_available,
    sanitize_display_url,
    validate_browser_url,
    validate_site,
)


def test_validate_browser_url_accepts_public_https() -> None:
    target = validate_browser_url("https://example.com/page?q=1#frag")
    assert target.site == "example.com"
    assert target.url == "https://example.com/page?q=1"


def test_validate_browser_url_rejects_insecure_and_private_targets() -> None:
    bad_urls = [
        "http://example.com/",
        "https://example.com:8443/",
        "https://user:pass@example.com/",
        "https://127.0.0.1/",
        "https://localhost/",
        "https://intranet.local/",
        "https://postgres/",
        "https://api.internal/",
        "https://browser-worker/",
        "https://192.168.1.1/",
    ]
    for bad in bad_urls:
        with pytest.raises(BrowserPolicyError):
            validate_browser_url(bad)


def test_sanitize_display_url_strips_query_and_fragment() -> None:
    assert (
        sanitize_display_url("https://example.com/path?q=token#frag") == "https://example.com/path"
    )
    assert sanitize_display_url("https://example.com/") == "https://example.com/"
    assert sanitize_display_url("http://example.com/") is None
    assert sanitize_display_url("https://user:pass@example.com/") is None
    assert sanitize_display_url("not a url") is None


def test_public_browser_arguments_redacts_fill_and_query_tokens() -> None:
    public = public_browser_arguments(
        {
            "action": "fill",
            "ref": "e3",
            "value": "super-secret-password",
        }
    )
    assert public == {"action": "fill", "ref": "e3", "value": "[redacted]"}
    assert "super-secret-password" not in str(public)


def test_public_browser_arguments_keeps_open_url_and_drops_query() -> None:
    public = public_browser_arguments({"action": "open", "url": "https://example.com/page?a=1"})
    assert public == {"action": "open", "url": "https://example.com/page"}


def test_validate_site_rejects_private_hosts() -> None:
    assert validate_site("example.com") == "example.com"
    with pytest.raises(BrowserPolicyError):
        validate_site("localhost")
    with pytest.raises(BrowserPolicyError):
        validate_site("127.0.0.1")


def test_browser_available_defaults_false() -> None:
    class Settings:
        browser_worker_enabled = False
        browser_worker_url = ""
        browser_worker_token = ""

    assert browser_available(Settings()) is False


def test_browser_available_true_when_configured() -> None:
    class Settings:
        browser_worker_enabled = True
        browser_worker_url = "http://browser-worker:3030"
        browser_worker_token = "a" * 32

    assert browser_available(Settings()) is True


def test_browser_task_actions_include_handoff_and_close() -> None:
    assert "handoff" in BROWSER_ACTION_SET
    assert "close" in BROWSER_ACTION_SET
    assert "fill" in BROWSER_ACTION_SET
