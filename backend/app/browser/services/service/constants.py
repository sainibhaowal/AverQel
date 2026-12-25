"""Tenant-and-user scoped browser approvals, sessions, and worker orchestration."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.browser.models import BrowserApproval, BrowserSessionRecord, BrowserSiteApproval
from app.browser.services.actions import (
    MAX_HANDOFF_MESSAGE_LENGTH,
    BrowserActionError,
    normalize_browser_action,
    public_browser_arguments,
)
from app.browser.services.client import BrowserWorkerClient, BrowserWorkerError
from app.browser.services.policy import (
    BrowserPolicyError,
    browser_available,
    sanitize_display_url,
    validate_browser_url,
    validate_site,
)
from app.infra.database.session import set_db_tenant_context, set_db_user_context

Product = Literal["deepspace", "aevora"]

BrowserDecision = Literal["approved", "denied"]

_MAX_ELEMENTS = 80

_MAX_TEXT_CHARS = 12_000

_WORKER_HARD_TTL_SECONDS = 900

_WORKER_ACTION_TOUCH_SECONDS = 30

_SAFE_SITE_PATTERN = re.compile(r"^[a-z0-9.-]{1,253}$")

_PRODUCT_NAMES: dict[str, str] = {"deepspace": "DeepSpace", "aevora": "Aevora"}


class BrowserAutomationError(RuntimeError):
    """A safe, expected browser automation error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class BrowserApprovalError(RuntimeError):
    """An approval lookup or state-transition failure for API routes."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime | None) -> str | None:
    parsed = _as_utc(value)
    return parsed.isoformat() if parsed is not None else None


def _clean_text(value: object, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _safe_blocked_site(value: object) -> str:
    raw = str(value or "").strip().rstrip(".").lower()
    if not raw or not _SAFE_SITE_PATTERN.match(raw):
        return "unapproved-site"
    return raw


def clean_message(value: object) -> str:
    return " ".join(str(value or "").split())[:500]


__all__ = [
    "Any",
    "BrowserActionError",
    "BrowserApproval",
    "BrowserApprovalError",
    "BrowserAutomationError",
    "BrowserDecision",
    "BrowserPolicyError",
    "BrowserSessionRecord",
    "BrowserSiteApproval",
    "BrowserWorkerClient",
    "BrowserWorkerError",
    "Literal",
    "MAX_HANDOFF_MESSAGE_LENGTH",
    "Product",
    "Session",
    "UTC",
    "_MAX_ELEMENTS",
    "_MAX_TEXT_CHARS",
    "_PRODUCT_NAMES",
    "_SAFE_SITE_PATTERN",
    "_WORKER_ACTION_TOUCH_SECONDS",
    "_WORKER_HARD_TTL_SECONDS",
    "_as_utc",
    "_clean_text",
    "_iso",
    "_now",
    "_safe_blocked_site",
    "browser_available",
    "clean_message",
    "datetime",
    "normalize_browser_action",
    "public_browser_arguments",
    "re",
    "sanitize_display_url",
    "select",
    "set_db_tenant_context",
    "set_db_user_context",
    "timedelta",
    "update",
    "uuid",
    "validate_browser_url",
    "validate_site",
]
