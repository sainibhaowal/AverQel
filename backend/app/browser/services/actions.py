"""Canonical argument validation and public redaction for browser tasks."""

from __future__ import annotations

import re
from typing import Any

from app.browser.services.policy import sanitize_display_url, validate_browser_url

BROWSER_ACTIONS = (
    "open",
    "observe",
    "click",
    "fill",
    "press",
    "select",
    "scroll",
    "back",
    "wait",
    "handoff",
    "close",
)
BROWSER_ACTION_SET = frozenset(BROWSER_ACTIONS)
ALLOWED_KEYS = frozenset(
    {
        "Enter",
        "Tab",
        "Escape",
        "Backspace",
        "Delete",
        "ArrowDown",
        "ArrowUp",
        "ArrowLeft",
        "ArrowRight",
        "PageDown",
        "PageUp",
        "Home",
        "End",
        "Space",
    }
)
SCROLL_DIRECTIONS = frozenset({"up", "down", "top", "bottom"})
MAX_FILL_VALUE_LENGTH = 4_000
MAX_HANDOFF_MESSAGE_LENGTH = 1_000
MAX_REF_LENGTH = 6
_REF_PATTERN = re.compile(r"^e[1-9]\d{0,2}$")


class BrowserActionError(ValueError):
    """A safe, model-visible browser argument validation error."""


def _validate_ref(value: object) -> str:
    ref = str(value or "").strip()
    if not ref or len(ref) > MAX_REF_LENGTH or not _REF_PATTERN.match(ref):
        raise BrowserActionError("A valid element ref (for example 'e3') is required.")
    return ref


def _validate_optional_ref(value: object) -> str | None:
    if value is None:
        return None
    return _validate_ref(value)


def _validate_key(value: object) -> str:
    key = str(value or "")
    if key not in ALLOWED_KEYS:
        raise BrowserActionError("That keyboard key is not allowed.")
    return key


def _validate_value(value: object) -> str:
    if not isinstance(value, str):
        raise BrowserActionError("A string value is required.")
    if len(value) > MAX_FILL_VALUE_LENGTH:
        raise BrowserActionError("The fill value exceeds the 4000-character safety limit.")
    return value


def _reject_unexpected(arguments: dict[str, Any], allowed: frozenset[str]) -> None:
    unexpected = sorted(
        key for key, value in arguments.items() if key not in allowed and value is not None
    )
    if unexpected:
        raise BrowserActionError(f"Unexpected browser argument(s): {', '.join(unexpected[:5])}.")


def normalize_browser_action(arguments: Any) -> dict[str, Any]:
    """Validate one model-provided browser action and return canonical fields."""

    if not isinstance(arguments, dict):
        raise BrowserActionError("Browser task arguments must be a JSON object.")
    action_raw = arguments.get("action")
    action = str(action_raw or "").strip().lower()
    if action not in BROWSER_ACTION_SET:
        raise BrowserActionError(
            "Unknown browser action. Use open, observe, click, fill, press, select, "
            "scroll, back, wait, handoff, or close."
        )

    if action == "open":
        _reject_unexpected(arguments, frozenset({"action", "url"}))
        target = validate_browser_url(arguments.get("url"))
        return {"action": "open", "url": target.url}

    if action in {"observe", "back", "close"}:
        _reject_unexpected(arguments, frozenset({"action"}))
        return {"action": action}

    if action == "click":
        _reject_unexpected(arguments, frozenset({"action", "ref"}))
        return {"action": "click", "ref": _validate_ref(arguments.get("ref"))}

    if action == "fill":
        _reject_unexpected(arguments, frozenset({"action", "ref", "value"}))
        if "value" not in arguments or arguments.get("value") is None:
            raise BrowserActionError("A fill value is required for action=fill.")
        return {
            "action": "fill",
            "ref": _validate_ref(arguments.get("ref")),
            "value": _validate_value(arguments.get("value")),
        }

    if action == "press":
        _reject_unexpected(arguments, frozenset({"action", "key", "ref"}))
        normalized: dict[str, Any] = {
            "action": "press",
            "key": _validate_key(arguments.get("key")),
        }
        ref = _validate_optional_ref(arguments.get("ref"))
        if ref is not None:
            normalized["ref"] = ref
        return normalized

    if action == "select":
        _reject_unexpected(arguments, frozenset({"action", "ref", "value"}))
        value = arguments.get("value")
        if not isinstance(value, str) or not value.strip() or len(value) > 240:
            raise BrowserActionError("A bounded select value is required.")
        return {
            "action": "select",
            "ref": _validate_ref(arguments.get("ref")),
            "value": value,
        }

    if action == "scroll":
        _reject_unexpected(arguments, frozenset({"action", "direction", "amount"}))
        direction = str(arguments.get("direction") or "down").strip().lower()
        if direction not in SCROLL_DIRECTIONS:
            raise BrowserActionError("Scroll direction must be up, down, top, or bottom.")
        amount_raw = arguments.get("amount", 600)
        if isinstance(amount_raw, bool):
            raise BrowserActionError("Scroll amount must be an integer.")
        try:
            amount = int(amount_raw)
        except (TypeError, ValueError) as exc:
            raise BrowserActionError("Scroll amount must be an integer.") from exc
        if amount < 50 or amount > 5_000:
            raise BrowserActionError("Scroll amount must be between 50 and 5000.")
        return {"action": "scroll", "direction": direction, "amount": amount}

    if action == "wait":
        _reject_unexpected(arguments, frozenset({"action", "seconds"}))
        seconds_raw = arguments.get("seconds", 1.0)
        if isinstance(seconds_raw, bool):
            raise BrowserActionError("Wait seconds must be a number.")
        try:
            seconds = float(seconds_raw)
        except (TypeError, ValueError) as exc:
            raise BrowserActionError("Wait seconds must be a number.") from exc
        if seconds < 0.2 or seconds > 5:
            raise BrowserActionError("Wait seconds must be between 0.2 and 5.")
        return {"action": "wait", "seconds": round(seconds, 2)}

    _reject_unexpected(arguments, frozenset({"action", "message"}))
    message = str(arguments.get("message") or "").strip()
    if not message or len(message) > MAX_HANDOFF_MESSAGE_LENGTH:
        raise BrowserActionError(
            "A handoff message of 1-1000 characters explaining why a human is needed is required."
        )
    return {"action": "handoff", "message": message}


def public_browser_arguments(arguments: Any) -> dict[str, Any]:
    """Return a UI/log/model-history safe copy with secrets removed.

    Fill values are always replaced with a placeholder. URL query strings and
    fragments are removed so tokens carried in navigation URLs do not enter
    durable approval records, SSE streams, or activity timelines.
    """

    if not isinstance(arguments, dict):
        return {}
    action = str(arguments.get("action") or "").strip().lower()
    if action not in BROWSER_ACTION_SET:
        return {"action": "unknown"}
    public: dict[str, Any] = {"action": action}

    if action == "open":
        safe_url = sanitize_display_url(arguments.get("url"))
        public["url"] = safe_url or "[invalid URL]"
        return public

    if action in {"click", "fill", "select"}:
        ref = str(arguments.get("ref") or "")
        if _REF_PATTERN.match(ref):
            public["ref"] = ref
        if action == "fill":
            public["value"] = "[redacted]"
        elif action == "select":
            raw_value = arguments.get("value")
            if isinstance(raw_value, str):
                public["value"] = raw_value[:240]
        return public

    if action == "press":
        key = str(arguments.get("key") or "")
        if key in ALLOWED_KEYS:
            public["key"] = key
        ref = str(arguments.get("ref") or "")
        if _REF_PATTERN.match(ref):
            public["ref"] = ref
        return public

    if action == "scroll":
        direction = str(arguments.get("direction") or "down")
        public["direction"] = direction if direction in SCROLL_DIRECTIONS else "down"
        amount = arguments.get("amount")
        if isinstance(amount, int) and not isinstance(amount, bool):
            public["amount"] = max(50, min(amount, 5_000))
        return public

    if action == "wait":
        seconds = arguments.get("seconds")
        if isinstance(seconds, int | float) and not isinstance(seconds, bool):
            public["seconds"] = max(0.2, min(float(seconds), 5.0))
        return public

    if action == "handoff":
        message = str(arguments.get("message") or "").strip()
        public["message"] = message[:MAX_HANDOFF_MESSAGE_LENGTH]
        return public

    return public


def browser_action_summary(arguments: Any) -> str:
    """Return one short user-facing line for a browser action without secrets."""

    public = public_browser_arguments(arguments)
    action = str(public.get("action") or "browser")
    if action == "open":
        return f"Open {public.get('url') or 'web page'}"
    if action == "observe":
        return "Observe page"
    if action == "click":
        return f"Click {public.get('ref') or 'element'}"
    if action == "fill":
        return f"Fill {public.get('ref') or 'field'} (value hidden)"
    if action == "press":
        ref = public.get("ref")
        return f"Press {public.get('key') or 'key'}" + (f" on {ref}" if ref else "")
    if action == "select":
        return f"Select option in {public.get('ref') or 'field'}"
    if action == "scroll":
        return f"Scroll {public.get('direction') or 'down'}"
    if action == "back":
        return "Go back"
    if action == "wait":
        seconds = public.get("seconds")
        return f"Wait {seconds}s" if seconds is not None else "Wait"
    if action == "handoff":
        message = str(public.get("message") or "").strip()
        return f"Request human handoff: {message[:160]}" if message else "Request human handoff"
    if action == "close":
        return "Close browser session"
    return "Browser action"
