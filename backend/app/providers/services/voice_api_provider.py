"""Lightweight health-check adapter for external Voice API providers."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.providers.services.base import ProviderCapabilityError, ProviderRequestError
from app.providers.services.types import HealthCheckResult, ProviderModelInfo

VOICE_PROVIDER_DEFAULT_URLS: dict[str, str] = {
    "gemini_live": "https://generativelanguage.googleapis.com/v1beta",
    "openai_live": "https://api.openai.com/v1",
    "cartesia": "https://api.cartesia.ai",
    "elevenlabs": "https://api.elevenlabs.io/v1",
    "deepgram": "https://api.deepgram.com/v1",
}

VOICE_PROVIDER_TYPES: frozenset[str] = frozenset(VOICE_PROVIDER_DEFAULT_URLS)
CARTESIA_API_VERSION = "2026-08-14"

DEEPGRAM_AURA_VOICES: tuple[tuple[str, str], ...] = (
    ("aura-2-thalia-en", "Thalia · Warm female (Aura-2)"),
    ("aura-2-asteria-en", "Asteria · Clear female (Aura-2)"),
    ("aura-2-luna-en", "Luna · Soft female (Aura-2)"),
    ("aura-2-andromeda-en", "Andromeda · Expressive female (Aura-2)"),
    ("aura-2-apollo-en", "Apollo · Confident male (Aura-2)"),
    ("aura-2-orion-en", "Orion · Deep male (Aura-2)"),
)
GROQ_ORPHEUS_VOICES: tuple[tuple[str, str], ...] = (
    ("troy", "Troy · Conversational male (Orpheus)"),
    ("autumn", "Autumn · Warm female (Orpheus)"),
    ("diana", "Diana · Clear female (Orpheus)"),
    ("hannah", "Hannah · Friendly female (Orpheus)"),
    ("austin", "Austin · Crisp male (Orpheus)"),
    ("daniel", "Daniel · Deep male (Orpheus)"),
)
GEMINI_LIVE_VOICES: tuple[tuple[str, str], ...] = (
    ("Aoede", "Aoede · Warm female"),
    ("Kore", "Kore · Clear female"),
    ("Leda", "Leda · Soft female"),
    ("Zephyr", "Zephyr · Bright female"),
    ("Puck", "Puck · Conversational male"),
    ("Charon", "Charon · Deep male"),
    ("Fenrir", "Fenrir · Expressive male"),
    ("Orus", "Orus · Firm male"),
)
OPENAI_REALTIME_VOICES: tuple[tuple[str, str], ...] = tuple(
    (name, name.title())
    for name in (
        "alloy",
        "ash",
        "ballad",
        "coral",
        "echo",
        "sage",
        "shimmer",
        "verse",
        "marin",
        "cedar",
    )
)
OPENAI_TTS_VOICES: tuple[tuple[str, str], ...] = tuple(
    (name, name.title())
    for name in (
        "alloy",
        "ash",
        "ballad",
        "coral",
        "echo",
        "fable",
        "nova",
        "onyx",
        "sage",
        "shimmer",
        "verse",
        "marin",
        "cedar",
    )
)


def _extract_error_message(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        text = response.text.strip()
        return text[:300] if text else None
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            msg = err.get("message")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()
        msg = payload.get("message") or payload.get("detail")
        if isinstance(msg, str) and msg.strip():
            return msg.strip()
    return None


@dataclass(slots=True)
class VoiceApiProvider:
    """Validates connectivity and discovers live voice models for Voice API providers."""

    provider_type: str
    base_url: str | None = None
    api_key: str | None = None
    timeout_seconds: int = 15

    def _effective_base(self) -> str:
        default_url = (
            "https://api.groq.com/openai/v1"
            if self.provider_type == "groq"
            else VOICE_PROVIDER_DEFAULT_URLS.get(self.provider_type, "")
        )
        base = (self.base_url or default_url).rstrip("/")
        if self.provider_type == "groq" and base and not base.endswith("/v1"):
            base = f"{base}/openai/v1"
        return base

    def list_voice_models(self) -> list[ProviderModelInfo]:
        """Discover live/voice models directly from the configured provider API."""
        if not self.api_key:
            raise ProviderCapabilityError(
                "API key is required to discover voice models."
            )
        effective_base = self._effective_base()
        if not effective_base:
            raise ProviderCapabilityError("Voice provider API base URL is missing.")

        if self.provider_type == "gemini_live":
            return self._list_gemini_live_models(effective_base)
        if self.provider_type == "openai_live":
            return self._list_openai_live_models(effective_base)
        if self.provider_type == "cartesia":
            return self._list_cartesia_models(effective_base)
        if self.provider_type == "elevenlabs":
            return self._list_elevenlabs_models(effective_base)
        if self.provider_type == "deepgram":
            return self._list_deepgram_models()
        if self.provider_type == "groq":
            return self._list_groq_voice_models(effective_base)
        raise ProviderCapabilityError(
            f"Voice model discovery is unsupported for {self.provider_type}."
        )

    def list_voice_personas(self, *, model: str | None = None) -> list[dict[str, str]]:
        """Return voices supported by the selected provider/model."""
        if self.provider_type in {"gemini_live", "gemini"}:
            return [
                {"id": voice_id, "label": label}
                for voice_id, label in GEMINI_LIVE_VOICES
            ]
        if self.provider_type in {"openai_live", "openai"}:
            catalog = (
                OPENAI_REALTIME_VOICES
                if "realtime" in (model or "").lower()
                else OPENAI_TTS_VOICES
            )
            return [{"id": voice_id, "label": label} for voice_id, label in catalog]
        if self.provider_type == "cartesia":
            return self._list_cartesia_voices()
        if self.provider_type == "elevenlabs":
            return self._list_elevenlabs_voices()
        if self.provider_type == "deepgram":
            return [{"id": vid, "label": label} for vid, label in DEEPGRAM_AURA_VOICES]
        if self.provider_type == "groq":
            return [{"id": vid, "label": label} for vid, label in GROQ_ORPHEUS_VOICES]
        if self.provider_type in {"lmstudio", "ollama"}:
            return [{"id": "alloy", "label": "Default (Alloy)"}]
        raise ProviderCapabilityError(
            f"Voice persona discovery is unsupported for {self.provider_type}."
        )

    def _list_cartesia_voices(self) -> list[dict[str, str]]:
        headers = {
            "Authorization": f"Bearer {self.api_key or ''}",
            "Cartesia-Version": CARTESIA_API_VERSION,
        }
        personas: list[dict[str, str]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        for _ in range(50):
            params = {"limit": "100"}
            if cursor:
                params["starting_after"] = cursor
            payload = self._get_json(
                f"{self._effective_base()}/voices",
                headers=headers,
                params=params,
            )
            rows = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                raise ProviderRequestError(
                    provider_name=self.provider_type,
                    status_code=502,
                    message="Cartesia returned an invalid voice catalog.",
                )
            for item in rows:
                if (
                    not isinstance(item, dict)
                    or item.get("status", "active") != "active"
                ):
                    continue
                voice_id = item.get("id")
                name = item.get("name")
                if (
                    not isinstance(voice_id, str)
                    or not voice_id.strip()
                    or not isinstance(name, str)
                ):
                    continue
                personas.append({"id": voice_id, "label": name.strip()})
            next_cursor = (
                payload.get("next_page") if isinstance(payload, dict) else None
            )
            has_more = (
                bool(payload.get("has_more")) if isinstance(payload, dict) else False
            )
            if (
                not has_more
                or not isinstance(next_cursor, str)
                or not next_cursor.strip()
            ):
                break
            if next_cursor in seen_cursors:
                raise ProviderRequestError(
                    provider_name=self.provider_type,
                    status_code=502,
                    message="Cartesia repeated a voice catalog page cursor.",
                )
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        else:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=502,
                message="Cartesia voice catalog exceeded the supported page limit.",
            )
        return personas

    def _get_json(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        try:
            with httpx.Client(timeout=min(self.timeout_seconds, 15)) as client:
                response = client.get(url, headers=headers or {}, params=params or {})
        except httpx.TimeoutException as exc:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=504,
                message="Voice provider model discovery timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=502,
                message=f"Voice API connection failed: {type(exc).__name__}",
            ) from exc

        if response.status_code >= 400:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=response.status_code,
                message=_extract_error_message(response)
                or f"Voice API returned HTTP {response.status_code}.",
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=502,
                message="Voice provider returned invalid JSON.",
            ) from exc

    def _list_gemini_live_models(self, effective_base: str) -> list[ProviderModelInfo]:
        payload = self._get_json(
            f"{effective_base}/models",
            params={"key": self.api_key or "", "pageSize": "100"},
        )
        raw_models = payload.get("models") if isinstance(payload, dict) else None
        if not isinstance(raw_models, list):
            return []

        live_models: list[ProviderModelInfo] = []
        audio_fallback_models: list[ProviderModelInfo] = []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            raw_name = item.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                continue
            model_id = raw_name.removeprefix("models/").strip()
            raw_display = item.get("displayName")
            display_name = (
                raw_display.strip()
                if isinstance(raw_display, str) and raw_display.strip()
                else model_id
            )
            methods = [
                m
                for m in (item.get("supportedGenerationMethods") or [])
                if isinstance(m, str)
            ]
            lowered = model_id.lower()
            is_bidi = "bidiGenerateContent" in methods
            is_voice_named = any(
                token in lowered for token in ("native-audio", "live", "tts", "audio")
            )
            if not is_bidi and not is_voice_named:
                continue
            info = ProviderModelInfo(
                name=model_id,
                kind="voice",
                display_name=display_name,
                context_window=(
                    item.get("inputTokenLimit")
                    if isinstance(item.get("inputTokenLimit"), int)
                    and item.get("inputTokenLimit", 0) > 0
                    else None
                ),
                capabilities={
                    "supports_voice": True,
                    "live_realtime": is_bidi,
                    "supported_generation_methods": methods,
                },
            )
            if is_bidi:
                live_models.append(info)
            else:
                audio_fallback_models.append(info)
        return live_models + audio_fallback_models

    def _list_openai_live_models(self, effective_base: str) -> list[ProviderModelInfo]:
        payload = self._get_json(
            f"{effective_base}/models",
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        raw_models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_models, list):
            return []

        realtime_models: list[ProviderModelInfo] = []
        audio_models: list[ProviderModelInfo] = []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.strip():
                continue
            model_id = model_id.strip()
            lowered = model_id.lower()
            is_realtime = "realtime" in lowered
            is_audio_or_tts = (
                ("audio" in lowered and "gpt" in lowered)
                or lowered.startswith("tts-")
                or lowered.endswith("-tts")
            )
            if not is_realtime and not is_audio_or_tts:
                continue
            info = ProviderModelInfo(
                name=model_id,
                kind="voice",
                display_name=model_id,
                capabilities={
                    "supports_voice": True,
                    "live_realtime": is_realtime,
                },
            )
            if is_realtime:
                realtime_models.append(info)
            else:
                audio_models.append(info)

        realtime_models.sort(key=lambda m: m.name)
        audio_models.sort(key=lambda m: m.name)
        return realtime_models + audio_models

    def _list_cartesia_models(self, effective_base: str) -> list[ProviderModelInfo]:
        headers = {
            "Authorization": f"Bearer {self.api_key or ''}",
            "Cartesia-Version": CARTESIA_API_VERSION,
        }
        models_payload = self._get_json(
            f"{effective_base}/models",
            headers=headers,
            params={"capability": "tts"},
        )
        raw_models = (
            models_payload.get("data") if isinstance(models_payload, dict) else None
        )
        discovered: list[ProviderModelInfo] = []
        if isinstance(raw_models, list):
            for item in raw_models:
                if not isinstance(item, dict):
                    continue
                model_id = item.get("id") or item.get("name")
                if not isinstance(model_id, str) or not model_id.strip():
                    continue
                if item.get("capability") not in {None, "tts"}:
                    continue
                model_id = model_id.strip()
                discovered.append(
                    ProviderModelInfo(
                        name=model_id,
                        kind="voice",
                        display_name=model_id,
                        capabilities={"supports_voice": True, "live_realtime": False},
                    )
                )
        return discovered

    def _list_elevenlabs_voices(self) -> list[dict[str, str]]:
        effective_base = (
            self.base_url or VOICE_PROVIDER_DEFAULT_URLS["elevenlabs"]
        ).rstrip("/")
        payload = self._get_json(
            f"{effective_base}/voices",
            headers={"xi-api-key": self.api_key or ""},
        )
        raw_voices = payload.get("voices") if isinstance(payload, dict) else None
        voices: list[dict[str, str]] = []
        if isinstance(raw_voices, list):
            for item in raw_voices:
                if not isinstance(item, dict):
                    continue
                voice_id = item.get("voice_id")
                if not isinstance(voice_id, str) or not voice_id.strip():
                    continue
                label = str(item.get("name") or voice_id).strip()
                voices.append({"id": voice_id.strip(), "label": label})
        return voices

    def _list_elevenlabs_models(self, effective_base: str) -> list[ProviderModelInfo]:
        try:
            with httpx.Client(timeout=min(self.timeout_seconds, 20)) as client:
                response = client.get(
                    f"{effective_base}/models",
                    headers={"xi-api-key": self.api_key or ""},
                )
        except httpx.HTTPError as exc:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=0,
                message=f"Voice provider request failed: {type(exc).__name__}",
            ) from exc
        if response.status_code in {401, 403}:
            raise ProviderCapabilityError("Voice provider authentication failed.")
        if response.status_code >= 400:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=response.status_code,
                message=f"Voice provider returned HTTP {response.status_code}.",
            )
        try:
            raw_models = response.json()
        except ValueError as exc:
            raise ProviderRequestError(
                provider_name=self.provider_type,
                status_code=response.status_code,
                message="ElevenLabs returned an invalid model catalog.",
            ) from exc
        discovered: list[ProviderModelInfo] = []
        if isinstance(raw_models, list):
            for item in raw_models:
                if not isinstance(item, dict):
                    continue
                if item.get("can_do_text_to_speech") is False:
                    continue
                model_id = item.get("model_id")
                if not isinstance(model_id, str) or not model_id.strip():
                    continue
                display = str(item.get("name") or model_id).strip()
                discovered.append(
                    ProviderModelInfo(
                        name=model_id.strip(),
                        kind="voice",
                        display_name=display,
                        capabilities={"supports_voice": True, "live_realtime": False},
                    )
                )
        return discovered

    def _list_deepgram_models(self) -> list[ProviderModelInfo]:
        models = [
            ProviderModelInfo(
                name=voice_id,
                kind="voice",
                display_name=label,
                capabilities={"supports_voice": True, "live_realtime": False},
            )
            for voice_id, label in DEEPGRAM_AURA_VOICES
        ]
        models.append(
            ProviderModelInfo(
                name="flux-general-en",
                kind="voice",
                display_name="Flux General EN (Conversational)",
                capabilities={"supports_voice": True, "live_realtime": False},
            )
        )
        return models

    def _list_groq_voice_models(self, effective_base: str) -> list[ProviderModelInfo]:
        payload = self._get_json(
            f"{effective_base}/models",
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        raw_models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_models, list):
            return []

        tts_models: list[ProviderModelInfo] = []
        stt_models: list[ProviderModelInfo] = []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.strip():
                continue
            model_id = model_id.strip()
            lowered = model_id.lower()
            if not any(
                token in lowered
                for token in (
                    "whisper",
                    "orpheus",
                    "tts",
                    "audio",
                    "speech",
                    "playai",
                    "stt",
                )
            ):
                continue
            is_stt = "whisper" in lowered or "stt" in lowered
            ctx = item.get("context_window")
            info = ProviderModelInfo(
                name=model_id,
                kind="voice",
                display_name=model_id,
                context_window=ctx if isinstance(ctx, int) and ctx > 0 else None,
                capabilities={
                    "supports_voice": True,
                    "live_realtime": False,
                    "voice_role": "stt" if is_stt else "tts",
                },
            )
            if is_stt:
                stt_models.append(info)
            else:
                tts_models.append(info)

        tts_models.sort(key=lambda m: m.name)
        stt_models.sort(key=lambda m: m.name)
        return tts_models + stt_models

    def health_check(self) -> HealthCheckResult:
        if not self.api_key:
            return HealthCheckResult(
                status="unhealthy",
                error_code="AUTH_REQUIRED",
                error_message_redacted="API key is required for this voice provider.",
            )

        effective_base = self._effective_base()
        if not effective_base:
            return HealthCheckResult(
                status="unhealthy",
                error_code="PROVIDER_CONFIG_INVALID",
                error_message_redacted="API base URL is missing.",
            )

        headers: dict[str, str] = {}
        params: dict[str, str] = {}
        if self.provider_type == "gemini_live":
            url = f"{effective_base}/models"
            params["key"] = self.api_key
        elif self.provider_type in {"openai_live", "groq"}:
            url = f"{effective_base}/models"
            headers["Authorization"] = f"Bearer {self.api_key}"
        elif self.provider_type == "cartesia":
            url = f"{effective_base}/models"
            params["capability"] = "tts"
            headers["Authorization"] = f"Bearer {self.api_key}"
            headers["Cartesia-Version"] = CARTESIA_API_VERSION
        elif self.provider_type == "elevenlabs":
            url = f"{effective_base}/voices"
            headers["xi-api-key"] = self.api_key
        elif self.provider_type == "deepgram":
            url = f"{effective_base}/projects"
            headers["Authorization"] = f"Token {self.api_key}"
        else:
            url = effective_base
            headers["Authorization"] = f"Bearer {self.api_key}"

        started = time.perf_counter()
        try:
            with httpx.Client(timeout=min(self.timeout_seconds, 15)) as client:
                response = client.get(url, headers=headers, params=params)
        except httpx.HTTPError as exc:
            return HealthCheckResult(
                status="unhealthy",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="PROVIDER_UNREACHABLE",
                error_message_redacted=f"Voice API connection failed: {type(exc).__name__}",
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        if 200 <= response.status_code < 300:
            return HealthCheckResult(
                status="healthy",
                latency_ms=latency_ms,
                metadata={"http_status": response.status_code},
            )
        if response.status_code in {401, 403}:
            return HealthCheckResult(
                status="unhealthy",
                latency_ms=latency_ms,
                error_code="AUTH_FAILED",
                error_message_redacted="Voice API rejected the configured API key.",
                metadata={"http_status": response.status_code},
            )
        return HealthCheckResult(
            status="unhealthy",
            latency_ms=latency_ms,
            error_code="PROVIDER_HTTP_ERROR",
            error_message_redacted=f"Voice API returned HTTP {response.status_code}.",
            metadata={"http_status": response.status_code},
        )
