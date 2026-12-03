"""OpenCode-aligned retry backoff and retryability policy for model requests."""

from __future__ import annotations

import random
from collections.abc import Mapping

RETRY_AFTER_MAX_MS = 15 * 60 * 1000
MAX_TIMEOUT_RETRIES = 3
GENERAL_MAX_RETRIES = 10
GENERAL_BASE_DELAY_MS = 2_000
GENERAL_MAX_DELAY_MS = 10_000
UNREACHABLE_MAX_DELAY_MS = 30_000

UNREACHABLE_ERROR_CODES = frozenset(
    {"ENOTFOUND", "EAI_AGAIN", "ENETUNREACH", "EHOSTUNREACH", "ENETDOWN"}
)
RETRYABLE_HTTP_STATUSES = frozenset({408, 409, 425, 429, 500, 502, 503, 504, 529})


def parse_retry_after_ms(headers: Mapping[str, str] | None) -> int | None:
    """Parse Retry-After / x-ratelimit-reset headers into bounded milliseconds."""
    if not headers:
        return None
    lowered = {str(k).lower(): str(v).strip() for k, v in headers.items()}
    raw_ms = lowered.get("retry-after-ms")
    if raw_ms:
        try:
            ms = int(float(raw_ms))
            if ms >= 0:
                return min(ms, RETRY_AFTER_MAX_MS)
        except ValueError:
            pass
    raw_sec = lowered.get("retry-after")
    if raw_sec:
        try:
            sec = float(raw_sec)
            if sec >= 0:
                return min(int(sec * 1000), RETRY_AFTER_MAX_MS)
        except ValueError:
            pass
    return None


def is_retryable_provider_error(
    *,
    status_code: int | None = None,
    error_code: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> bool:
    """Determine if a provider failure should be retried."""
    if headers:
        lowered = {str(k).lower(): str(v).strip().lower() for k, v in headers.items()}
        override = lowered.get("x-should-retry")
        if override == "true":
            return True
        if override == "false":
            return False
    if error_code and error_code.upper() in UNREACHABLE_ERROR_CODES:
        return True
    if error_code and error_code.lower() in {"timeout", "timed_out", "connect_error"}:
        return True
    if status_code is not None and status_code in RETRYABLE_HTTP_STATUSES:
        return True
    return False


def compute_retry_delay_ms(
    attempt: int,
    *,
    retry_after_ms: int | None = None,
    is_unreachable: bool = False,
    jitter: bool = True,
) -> int:
    """Compute exponential backoff with jitter, respecting Retry-After."""
    step = max(0, attempt - 1)
    cap = UNREACHABLE_MAX_DELAY_MS if is_unreachable else GENERAL_MAX_DELAY_MS
    base = min(int(GENERAL_BASE_DELAY_MS * (2**step)), cap)
    if jitter:
        factor = random.uniform(0.8, 1.2)
        base = min(int(base * factor), cap)
    if retry_after_ms is not None and retry_after_ms > 0:
        bounded = min(retry_after_ms, RETRY_AFTER_MAX_MS)
        return max(base, bounded)
    return base
