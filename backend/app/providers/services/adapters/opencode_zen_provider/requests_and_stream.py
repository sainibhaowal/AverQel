"""OpenCodeZenProvider request building, chat, and streaming (20 methods)."""

from __future__ import annotations

from typing import Literal, Self

from app.providers.services.adapters.opencode_zen_provider._base import OpenCodeZenMixinBase
from app.providers.services.adapters.opencode_zen_provider.constants import (
    Any,
    ChatGenerateRequest,
    ProviderCapabilityError,
    ProviderRequestError,
    extract_context_window,
    hashlib,
    importlib,
    model_supports_reasoning,
    re,
    resolve_provider_base_url,
    secrets,
    time,
)


class RequestsAndStreamMixin(OpenCodeZenMixinBase):
    def bind(self, base_url: str, api_key: str | None = None) -> Self:
        resolved = resolve_provider_base_url(base_url, provider_type=self.provider_name)
        self.base_url = (resolved or base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key
        return self

    @staticmethod
    def is_free_model(model_name: str | None) -> bool:
        if not model_name:
            return False
        return "free" in model_name.strip().lower()

    @classmethod
    def generate_session_id(cls, timestamp: int | None = None) -> str:
        now_ms = int(time.time() * 1000) if timestamp is None else timestamp
        current = now_ms * 0x1000 + 1
        value = ~current
        time_hex = "".join(f"{((value >> (40 - 8 * i)) & 0xFF):02x}" for i in range(6))
        random_part = "".join(secrets.choice(cls.BASE62_CHARS) for _ in range(14))
        return f"ses_{time_hex}{random_part}"

    @classmethod
    def generate_request_id(cls, timestamp: int | None = None) -> str:
        now_ms = int(time.time() * 1000) if timestamp is None else timestamp
        current = now_ms * 0x1000 + 1
        time_hex = "".join(f"{((current >> (40 - 8 * i)) & 0xFF):02x}" for i in range(6))
        random_part = "".join(secrets.choice(cls.BASE62_CHARS) for _ in range(14))
        return f"msg_{time_hex}{random_part}"

    @classmethod
    def translate_session_id(cls, session_id: str | None) -> str:
        if session_id and cls.OPENCODE_SESSION_RE.match(session_id.strip()):
            return session_id.strip()
        raw = (session_id or "").strip()
        digest = hashlib.sha256(f"opencode\0averqel\0{raw}".encode()).digest()
        time_hex = digest[:6].hex()
        random_part = "".join(cls.BASE62_CHARS[b % 62] for b in digest[6:20])
        return f"ses_{time_hex}{random_part}"

    @classmethod
    def _normalize_user_agent(cls, downstream_ua: str | None) -> str:
        if not downstream_ua:
            return cls.OPENCODE_UA
        m = re.search(r"opencode/(\d+)\.(\d+)(?:\.(\d+))?", downstream_ua, re.IGNORECASE)
        if not m:
            return cls.OPENCODE_UA
        major = int(m.group(1))
        minor = int(m.group(2))
        if major > 1 or (major == 1 and minor >= 17):
            return downstream_ua
        return cls.OPENCODE_UA

    @staticmethod
    def model_supports_reasoning(model_name: str) -> bool:
        return model_supports_reasoning("opencode-zen", model_name)

    @staticmethod
    def _httpx(request: ChatGenerateRequest | None = None) -> Any:
        if request is not None:
            injected = request.metadata.get("httpx_module")
            if injected is not None:
                return injected
        return importlib.import_module("httpx")

    def _headers(
        self,
        api_key: str | None,
        *,
        session_id: str | None = None,
        model: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, str]:
        is_free = self.is_free_model(model)
        token = "public" if is_free and (not api_key or api_key == "public") else api_key
        if not token and is_free:
            token = "public"
        if not token:
            raise ProviderRequestError(
                provider_name="opencode-zen",
                status_code=401,
                message="OpenCode Zen API key is required.",
            )
        # Upstream OpenCode enforces Authorization: Bearer public for free-tier models.
        auth_header = "Bearer public" if is_free else f"Bearer {token}"
        canonical_session = self.translate_session_id(session_id or self.session_id)
        request_id = self.generate_request_id()
        ua = self._normalize_user_agent(user_agent)

        return {
            "Authorization": auth_header,
            "Content-Type": "application/json",
            "User-Agent": ua,
            "x-opencode-client": "desktop",
            "x-opencode-session": canonical_session,
            "x-opencode-request": request_id,
            "x-opencode-project": "global",
            "X-Session-ID": canonical_session,
        }

    def _request_headers(self, request: ChatGenerateRequest) -> dict[str, str]:
        session_id = str(request.metadata.get("conversation_id") or "").strip() or None
        extra = request.metadata.get("extra_headers") or {}
        user_agent = extra.get("User-Agent") or extra.get("user-agent")
        return self._headers(
            request.api_key,
            session_id=session_id,
            model=request.model,
            user_agent=user_agent,
        )

    @staticmethod
    def _extract_provider_error_message(
        *, payload: dict[str, Any] | None = None, text: str | None = None
    ) -> str | None:
        message: str | None = None
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = error.get("message")
                if isinstance(detail, str) and detail.strip():
                    message = detail.strip()
            detail = payload.get("message")
            if not message and isinstance(detail, str) and detail.strip():
                message = detail.strip()
        if not message:
            if isinstance(text, str) and text.strip():
                message = text.strip()
        return message

    @classmethod
    def _raise_provider_error(
        cls,
        response: Any,
        *,
        payload: dict[str, Any] | None = None,
        text: str | None = None,
    ) -> None:
        if payload is None and text is None:
            try:
                payload = response.json()
            except Exception:  # noqa: BLE001
                payload = None
            try:
                response_text = getattr(response, "text", None)
            except Exception:  # noqa: BLE001
                response_text = None
            if isinstance(response_text, str):
                text = response_text
        raise ProviderRequestError(
            provider_name="opencode-zen",
            status_code=int(response.status_code),
            message=cls._extract_provider_error_message(payload=payload, text=text),
        )

    @classmethod
    def _model_family(
        cls, model_name: str
    ) -> Literal["responses", "anthropic", "google", "openai-compatible"]:
        lowered = model_name.strip().lower()
        if any(lowered.startswith(prefix) for prefix in cls._GPT_MODEL_PREFIXES):
            return "responses"
        if any(lowered.startswith(prefix) for prefix in cls._CLAUDE_MODEL_PREFIXES):
            return "anthropic"
        if any(lowered.startswith(prefix) for prefix in cls._GEMINI_MODEL_PREFIXES):
            return "google"
        return "openai-compatible"

    def _resolve_base_url(self, base_url: str | None = None) -> str:
        resolved = resolve_provider_base_url(
            base_url or self.base_url,
            provider_type=self.provider_name,
        )
        if not resolved:
            raise ProviderCapabilityError("OpenCode Zen provider requires a configured base URL")
        return resolved.rstrip("/")

    @staticmethod
    def _is_retryable_model_discovery_error(httpx_module: Any, exc: Exception) -> bool:
        """Identify transient transport failures without hiding provider errors."""

        retryable_types = tuple(
            error_type
            for name in (
                "ConnectError",
                "TimeoutException",
                "NetworkError",
                "RemoteProtocolError",
            )
            if isinstance(error_type := getattr(httpx_module, name, None), type)
        )
        return bool(retryable_types) and isinstance(exc, retryable_types)

    def _get_model_discovery_response(self, *, base_url: str, httpx_module: Any) -> Any:
        """Retry transient DNS/connection failures from the model catalog endpoint."""

        for attempt in range(self._MODEL_DISCOVERY_ATTEMPTS):
            try:
                return httpx_module.get(
                    f"{base_url}/models",
                    headers=self._headers(self.api_key),
                    timeout=8.0,
                )
            except Exception as exc:  # noqa: BLE001 - filtered to transport errors below
                is_last_attempt = attempt == self._MODEL_DISCOVERY_ATTEMPTS - 1
                if is_last_attempt or not self._is_retryable_model_discovery_error(
                    httpx_module, exc
                ):
                    raise
                time.sleep(self._MODEL_DISCOVERY_RETRY_DELAYS[attempt])

        raise RuntimeError("OpenCode Zen model discovery exhausted its retry budget")

    @classmethod
    def _extract_model_name(cls, item: dict[str, Any]) -> str | None:
        for key in cls._MODEL_NAME_KEYS:
            name = item.get(key)
            if isinstance(name, str) and name.strip():
                return name.strip()
        details = item.get("details")
        if isinstance(details, dict):
            for key in cls._MODEL_NAME_KEYS:
                name = details.get(key)
                if isinstance(name, str) and name.strip():
                    return name.strip()
        return None

    @classmethod
    def _extract_context_window(cls, item: dict[str, Any]) -> int | None:
        return extract_context_window(item, candidate_keys=cls._CONTEXT_WINDOW_KEYS)

    @classmethod
    def _extract_model_items(cls, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if not isinstance(payload, dict):
            return []
        for key in cls._MODEL_PAYLOAD_KEYS:
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if any(
            isinstance(payload.get(key), str | int | float | bool) for key in cls._MODEL_NAME_KEYS
        ):
            return [payload]
        return []

    @staticmethod
    def _extract_text_from_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                    continue
                if not isinstance(item, dict):
                    continue
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
                    continue
                nested = item.get("content")
                if isinstance(nested, str):
                    parts.append(nested)
            return "".join(parts)
        return ""
