"""Authenticated HTTP client for the separately isolated Playwright worker.

The API never launches or controls a host/desktop browser. It only talks to a
private browser-worker service on an internal container network with a shared
bearer token. Worker error messages are bounded and never include request
bodies, so fill values cannot leak through this boundary.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.browser.services.policy import browser_available

_SESSION_ID_PATTERN = re.compile(r"^[a-f0-9-]{36}$")
_ERROR_CODE_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")


class BrowserWorkerError(RuntimeError):
    """A safe, user-displayable failure from the isolated worker."""

    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code if _ERROR_CODE_PATTERN.match(code) else "browser_worker_error"
        self.message = " ".join(str(message or "").split())[:300]
        self.status_code = int(status_code)


class BrowserWorkerClient:
    """Async client for the token-authenticated browser worker API."""

    def __init__(self, settings: Any, *, transport: Any | None = None) -> None:
        self.settings = settings
        self._transport = transport

    def _configuration(self) -> tuple[str, str, float]:
        if not browser_available(self.settings):
            raise BrowserWorkerError(
                "browser_unavailable", "The isolated browser is not enabled on this deployment."
            )
        endpoint = str(getattr(self.settings, "browser_worker_url", "") or "").rstrip("/")
        token = str(getattr(self.settings, "browser_worker_token", "") or "")
        if not endpoint.startswith(("http://", "https://")) or not token:
            raise BrowserWorkerError(
                "browser_unavailable", "The isolated browser connection is not configured."
            )
        timeout = float(getattr(self.settings, "browser_worker_timeout_seconds", 20) or 20)
        return endpoint, token, max(5.0, min(timeout, 30.0))

    @staticmethod
    def _validate_session_id(session_id: str) -> str:
        value = str(session_id or "").strip()
        if not _SESSION_ID_PATTERN.match(value):
            raise BrowserWorkerError("session_not_found", "Browser session id is invalid.", 400)
        return value

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        allow_not_found: bool = False,
    ) -> dict[str, Any]:
        endpoint, token, timeout = self._configuration()
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(timeout, connect=3.0),
            "follow_redirects": False,
            "trust_env": False,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport
        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                response = await client.request(
                    method,
                    f"{endpoint}{path}",
                    json=json_body,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            raise BrowserWorkerError(
                "browser_unavailable", "The isolated browser is unavailable. Try again shortly."
            ) from exc
        try:
            data = response.json()
        except ValueError as exc:
            raise BrowserWorkerError(
                "invalid_worker_response", "The isolated browser returned an invalid response."
            ) from exc
        if not isinstance(data, dict):
            raise BrowserWorkerError(
                "invalid_worker_response", "The isolated browser returned an invalid response."
            )
        if response.status_code >= 400:
            error_code = str(data.get("error") or "browser_worker_error")
            raw_message = str(data.get("message") or "The isolated browser rejected the request.")
            if response.status_code == 404 and allow_not_found:
                return {"closed": True}
            raise BrowserWorkerError(
                error_code,
                raw_message,
                response.status_code,
            )
        return data

    async def healthy(self) -> bool:
        try:
            data = await self._request("GET", "/health")
        except BrowserWorkerError:
            return False
        return bool(data.get("ok"))

    async def create_session(self, *, allowed_sites: list[str], ttl_seconds: int) -> dict[str, Any]:
        data = await self._request(
            "POST",
            "/sessions",
            json_body={"allowed_sites": allowed_sites, "ttl_seconds": int(ttl_seconds)},
        )
        session_id = str(data.get("session_id") or "")
        if not _SESSION_ID_PATTERN.match(session_id):
            raise BrowserWorkerError(
                "invalid_worker_response", "The isolated browser returned an invalid session."
            )
        return data

    async def act(self, session_id: str, action: dict[str, Any]) -> dict[str, Any]:
        safe_session_id = self._validate_session_id(session_id)
        return await self._request("POST", f"/sessions/{safe_session_id}/act", json_body=action)

    async def observe(self, session_id: str) -> dict[str, Any]:
        safe_session_id = self._validate_session_id(session_id)
        return await self._request("POST", f"/sessions/{safe_session_id}/observe", json_body={})

    async def add_site(self, session_id: str, site: str) -> dict[str, Any]:
        safe_session_id = self._validate_session_id(session_id)
        return await self._request(
            "POST", f"/sessions/{safe_session_id}/sites", json_body={"site": site}
        )

    async def close_session(self, session_id: str) -> bool:
        safe_session_id = self._validate_session_id(session_id)
        data = await self._request("DELETE", f"/sessions/{safe_session_id}", allow_not_found=True)
        return bool(data.get("closed", True))

    async def screenshot(
        self,
        session_id: str,
        *,
        width: int | None = None,
        height: int | None = None,
    ) -> tuple[bytes, str, str]:
        """Fetch a live JPEG frame of the session's active Playwright page."""
        from urllib.parse import unquote

        safe_session_id = self._validate_session_id(session_id)
        endpoint, token, timeout = self._configuration()
        headers = {
            "Accept": "image/jpeg",
            "Authorization": f"Bearer {token}",
        }
        params: dict[str, int] = {}
        if width is not None and height is not None:
            params["w"] = max(360, min(1920, int(width)))
            params["h"] = max(360, min(1600, int(height)))
        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(timeout, connect=3.0),
            "follow_redirects": False,
            "trust_env": False,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport
        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                response = await client.get(
                    f"{endpoint}/sessions/{safe_session_id}/screenshot",
                    headers=headers,
                    params=params or None,
                )
        except httpx.HTTPError as exc:
            raise BrowserWorkerError(
                "browser_unavailable", "The isolated browser is unavailable. Try again shortly."
            ) from exc
        if response.status_code >= 400:
            code = "browser_worker_error"
            message = "Unable to capture browser preview."
            try:
                data = response.json()
                if isinstance(data, dict):
                    code = str(data.get("error") or code)
                    message = str(data.get("message") or message)
            except ValueError:
                pass
            raise BrowserWorkerError(code, message, response.status_code)
        safe_url = unquote(response.headers.get("X-Browser-Url", ""))
        safe_title = unquote(response.headers.get("X-Browser-Title", ""))
        return response.content, safe_url, safe_title

    async def user_input(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Forward an explicit user viewport interaction to the isolated worker."""
        safe_session_id = self._validate_session_id(session_id)
        return await self._request("POST", f"/sessions/{safe_session_id}/input", json_body=payload)
