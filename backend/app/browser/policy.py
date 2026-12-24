"""Public-site policy and safe normalization for native browser automation."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

MAX_BROWSER_URL_LENGTH = 2048
MAX_SITE_LENGTH = 253

_BLOCKED_HOST_PATTERN = re.compile(
    r"(^|\.)("
    r"localhost|local|internal|home\.arpa|host\.docker\.internal|"
    r"api|postgres|redis|minio|clamav|inference|searxng|"
    r"research-egress-proxy|browser-egress-proxy|sandbox-executor|browser-worker"
    r")$",
    re.IGNORECASE,
)
_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_NUMERIC_LABEL_PATTERN = re.compile(r"^[0-9]+$")


class BrowserPolicyError(ValueError):
    """A safe, user-displayable browser policy failure."""


@dataclass(frozen=True, slots=True)
class BrowserTarget:
    url: str
    site: str


def _normalize_site(hostname: str) -> str:
    raw = str(hostname or "").strip().rstrip(".")
    if not raw or len(raw) > MAX_SITE_LENGTH:
        raise BrowserPolicyError("The browser target hostname is invalid.")
    try:
        ascii_host = raw.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise BrowserPolicyError("The browser target hostname is invalid.") from exc
    if (
        ascii_host != raw.lower() and not ascii_host.isascii()
    ):  # pragma: no cover - encode("idna") always returns ASCII
        raise BrowserPolicyError("The browser target hostname is invalid.")
    if len(ascii_host) > MAX_SITE_LENGTH:
        raise BrowserPolicyError("The browser target hostname is invalid.")
    try:
        ipaddress.ip_address(ascii_host)
    except ValueError:
        pass
    else:
        raise BrowserPolicyError(
            "IP-literal browser targets are blocked. Use a public domain name."
        )
    labels = ascii_host.split(".")
    if (
        len(labels) < 2
        or any(not _LABEL_PATTERN.match(label) for label in labels)
        or _NUMERIC_LABEL_PATTERN.match(labels[-1])
        or all(_NUMERIC_LABEL_PATTERN.match(label) for label in labels)
        or _BLOCKED_HOST_PATTERN.search(ascii_host)
    ):
        raise BrowserPolicyError("Private, local, or internal browser targets are blocked.")
    return ascii_host


def validate_site(site: str) -> str:
    """Validate and normalize an approved site hostname."""

    return _normalize_site(site)


def validate_browser_url(raw_url: object) -> BrowserTarget:
    """Validate a model-provided URL before worker or approval use.

    Only credential-free public HTTPS URLs on the default port are allowed.
    DNS resolution and rebinding protection remain enforced in the worker
    request interceptor and the egress proxy.
    """

    raw = str(raw_url or "").strip()
    if not raw or len(raw) > MAX_BROWSER_URL_LENGTH:
        raise BrowserPolicyError("A valid public HTTPS URL is required.")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in raw):
        raise BrowserPolicyError("The browser URL contains invalid characters.")
    try:
        parsed = urlsplit(raw)
    except ValueError as exc:
        raise BrowserPolicyError("A valid public HTTPS URL is required.") from exc
    if parsed.scheme.lower() != "https":
        raise BrowserPolicyError("Only public HTTPS URLs are allowed in the isolated browser.")
    if parsed.username is not None or parsed.password is not None:
        raise BrowserPolicyError("URLs containing credentials are blocked.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise BrowserPolicyError("The browser URL port is invalid.") from exc
    if port not in (None, 443):
        raise BrowserPolicyError("Only default HTTPS port 443 is allowed.")
    if not parsed.hostname:
        raise BrowserPolicyError("A valid public HTTPS URL is required.")
    site = _normalize_site(parsed.hostname)
    path = parsed.path or "/"
    normalized = urlunsplit(("https", site, path, parsed.query, ""))
    return BrowserTarget(url=normalized, site=site)


def sanitize_display_url(raw_url: object) -> str | None:
    """Return a safe URL for UI/tool summaries with query/fragment removed."""

    raw = str(raw_url or "").strip()
    if not raw:
        return None
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    try:
        site = _normalize_site(parsed.hostname)
    except BrowserPolicyError:
        return None
    if parsed.port not in (None, 443):
        return None
    return urlunsplit(("https", site, parsed.path or "/", "", ""))[:1000]


def browser_available(settings: object) -> bool:
    """Return whether a browser worker is explicitly configured."""

    return bool(
        getattr(settings, "browser_worker_enabled", False)
        and str(getattr(settings, "browser_worker_url", "") or "").strip()
        and str(getattr(settings, "browser_worker_token", "") or "").strip()
    )
