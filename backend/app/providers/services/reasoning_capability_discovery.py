from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.providers.models.config import ProviderConfig
from app.providers.models.model_cache import ProviderModelCache
from app.providers.repositories.model_cache import ProviderModelCacheRepository
from app.providers.services.reasoning_capabilities import (
    merge_reasoning_capabilities,
    normalize_reasoning_effort_value,
)
from app.providers.services.registry import ProviderRegistry
from app.system.services.audit_service import AuditService

logger = logging.getLogger(__name__)

_REASONING_DISCOVERY_GATE: dict[uuid.UUID, bool] = {}


def _acquire_reasoning_discovery_slot(provider_config_id: uuid.UUID) -> None:
    if provider_config_id in _REASONING_DISCOVERY_GATE:
        raise ApiError(
            code="REASONING_DISCOVERY_BUSY",
            message="Reasoning capability discovery is already running for this provider. Cached capabilities remain available; try again shortly.",
            status_code=409,
        )
    _REASONING_DISCOVERY_GATE[provider_config_id] = True


def _release_reasoning_discovery_slot(provider_config_id: uuid.UUID) -> None:
    _REASONING_DISCOVERY_GATE.pop(provider_config_id, None)


@dataclass(slots=True)
class DiscoveredReasoningCapability:
    model_name: str
    model_kind: str
    reasoning_capabilities_known: bool
    supported_reasoning_efforts: list[str]
    reasoning_effort_values: dict[str, str]
    supports_reasoning: bool
    supports_thinking_toggle: bool
    request_controls_on: list[str]
    request_controls_off: list[str]
    default_reasoning_effort: str | None
    reasoning_visibility: str
    discovery_method: str
    discovery_error: str | None = None


@dataclass(slots=True)
class ReasoningDiscoveryResult:
    provider_config_id: uuid.UUID
    provider_type: str
    discovered: list[DiscoveredReasoningCapability]
    skipped: list[str]
    errors: list[str]


class _ReasoningProbe:
    def __init__(
        self,
        *,
        provider: ProviderConfig,
        api_key: str | None,
        http_client: httpx.Client,
    ) -> None:
        self.provider = provider
        self.api_key = api_key
        self.http = http_client
        self.base_url = (provider.api_base_url or "").rstrip("/")

    def probe(self, model_name: str) -> DiscoveredReasoningCapability:
        raise NotImplementedError

    def _auth_headers(self) -> dict[str, str]:
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


class _OpenAICompatibleProbe(_ReasoningProbe):
    def probe(self, model_name: str) -> DiscoveredReasoningCapability:
        catalog_efforts = self._inspect_catalog(model_name)
        if catalog_efforts is not None:
            return DiscoveredReasoningCapability(
                model_name=model_name,
                model_kind="chat",
                reasoning_capabilities_known=True,
                supported_reasoning_efforts=catalog_efforts["efforts"],
                reasoning_effort_values=catalog_efforts["values"],
                supports_reasoning=len(catalog_efforts["efforts"]) > 0,
                supports_thinking_toggle=catalog_efforts["toggle"],
                request_controls_on=catalog_efforts["controls_on"],
                request_controls_off=catalog_efforts["controls_off"],
                default_reasoning_effort=catalog_efforts.get("default"),
                reasoning_visibility="provider_exposed",
                discovery_method="openai_catalog",
            )
        probe_result = self._probe_completion(model_name)
        if probe_result is not None:
            return probe_result
        return DiscoveredReasoningCapability(
            model_name=model_name,
            model_kind="chat",
            reasoning_capabilities_known=True,
            supported_reasoning_efforts=[],
            reasoning_effort_values={},
            supports_reasoning=False,
            supports_thinking_toggle=False,
            request_controls_on=[],
            request_controls_off=[],
            default_reasoning_effort=None,
            reasoning_visibility="hidden",
            discovery_method="openai_probe_negative",
        )

    def _inspect_catalog(self, model_name: str) -> dict[str, Any] | None:
        try:
            response = self.http.get(
                f"{self.base_url}/v1/models",
                timeout=httpx.Timeout(10.0),
                headers=self._auth_headers(),
            )
            if response.status_code != 200:
                return None
            data = response.json()
            models = data.get("data", [])
            for model in models:
                if model.get("id") != model_name:
                    continue
                capabilities = merge_reasoning_capabilities(
                    self.provider.provider_type,
                    model_name,
                    base_url=self.base_url,
                    advertised=model,
                )
                if capabilities.get("reasoning_capabilities_known") is not True:
                    # A model row without reasoning fields is not proof that
                    # the model lacks reasoning. Let the bounded completion
                    # probe inspect providers that omit catalog capabilities.
                    return None
                return {
                    "efforts": list(
                        capabilities.get("supported_reasoning_efforts") or []
                    ),
                    "values": dict(capabilities.get("reasoning_effort_values") or {}),
                    "toggle": bool(capabilities.get("supports_thinking_toggle")),
                    "controls_on": list(capabilities.get("request_controls_on") or []),
                    "controls_off": list(
                        capabilities.get("request_controls_off") or []
                    ),
                    "default": capabilities.get("default_reasoning_effort"),
                }
        except Exception:
            logger.debug(
                "OpenAI catalog inspection failed for %s", model_name, exc_info=True
            )
        return None

    def _probe_completion(
        self, model_name: str
    ) -> DiscoveredReasoningCapability | None:
        try:
            payload = {
                "model": model_name,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
                "temperature": 0.0,
                "stream": False,
                "reasoning": {"effort": "low"},
            }
            response = self.http.post(
                f"{self.base_url}/v1/chat/completions",
                json=payload,
                timeout=httpx.Timeout(15.0),
                headers=self._auth_headers(),
            )
            if response.status_code < 400:
                return DiscoveredReasoningCapability(
                    model_name=model_name,
                    model_kind="chat",
                    reasoning_capabilities_known=True,
                    supported_reasoning_efforts=["low", "medium", "high"],
                    reasoning_effort_values={
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                    },
                    supports_reasoning=True,
                    supports_thinking_toggle=False,
                    request_controls_on=["reasoning_effort"],
                    request_controls_off=[],
                    default_reasoning_effort="medium",
                    reasoning_visibility="provider_exposed",
                    discovery_method="openai_probe_positive",
                )
            body = response.text.lower()
            if "reasoning" in body or "effort" in body:
                return DiscoveredReasoningCapability(
                    model_name=model_name,
                    model_kind="chat",
                    reasoning_capabilities_known=True,
                    supported_reasoning_efforts=["low", "medium", "high"],
                    reasoning_effort_values={
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                    },
                    supports_reasoning=True,
                    supports_thinking_toggle=False,
                    request_controls_on=["reasoning_effort"],
                    request_controls_off=[],
                    default_reasoning_effort="medium",
                    reasoning_visibility="provider_exposed",
                    discovery_method="openai_probe_positive",
                )
        except Exception:
            logger.debug(
                "OpenAI completion probe failed for %s", model_name, exc_info=True
            )
        return None

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


class _OllamaProbe(_ReasoningProbe):
    def probe(self, model_name: str) -> DiscoveredReasoningCapability:
        try:
            response = self.http.post(
                f"{self.base_url}/api/show",
                json={"name": model_name},
                timeout=httpx.Timeout(10.0),
                headers=self._auth_headers(),
            )
            if response.status_code != 200:
                return self._negative(model_name)
            data = response.json()
            thinking_catalog = data.get("thinking") if isinstance(data, dict) else None
            thinking_values = (
                thinking_catalog.get("values")
                if isinstance(thinking_catalog, dict)
                else None
            )
            if isinstance(thinking_values, list):
                efforts: list[str] = []
                native_values: dict[str, str] = {}
                has_off = False
                for value in thinking_values:
                    if value is False:
                        has_off = True
                        continue
                    if value is True:
                        canonical, native = "on", "high"
                    elif isinstance(value, str):
                        native = value.strip()
                        canonical_value = normalize_reasoning_effort_value(native)
                        if canonical_value is None:
                            continue
                        canonical = canonical_value
                        if canonical in {"off", "none"}:
                            has_off = True
                            native_values["off"] = native
                            continue
                    else:
                        continue
                    if canonical not in efforts:
                        efforts.append(canonical)
                        native_values[canonical] = native
                if efforts or has_off:
                    return DiscoveredReasoningCapability(
                        model_name=model_name,
                        model_kind="chat",
                        reasoning_capabilities_known=True,
                        supported_reasoning_efforts=efforts,
                        reasoning_effort_values=native_values,
                        supports_reasoning=bool(efforts),
                        supports_thinking_toggle=has_off,
                        request_controls_on=["reasoning_effort"] if efforts else [],
                        request_controls_off=(
                            ["reasoning_effort_none"] if has_off else []
                        ),
                        default_reasoning_effort=efforts[0] if efforts else None,
                        reasoning_visibility="provider_exposed",
                        discovery_method="ollama_thinking_catalog",
                    )
            options = data.get("options", {}) or {}
            thinking = options.get("num_think")
            if thinking is not None:
                return DiscoveredReasoningCapability(
                    model_name=model_name,
                    model_kind="chat",
                    reasoning_capabilities_known=True,
                    supported_reasoning_efforts=["on"],
                    reasoning_effort_values={"on": "on"},
                    supports_reasoning=True,
                    supports_thinking_toggle=True,
                    request_controls_on=["enable_thinking"],
                    request_controls_off=["disable_thinking"],
                    default_reasoning_effort="on",
                    reasoning_visibility="provider_exposed",
                    discovery_method="ollama_show",
                )
            details = data.get("details", {}) or {}
            if details.get("thinking"):
                return DiscoveredReasoningCapability(
                    model_name=model_name,
                    model_kind="chat",
                    reasoning_capabilities_known=True,
                    supported_reasoning_efforts=["on"],
                    reasoning_effort_values={"on": "on"},
                    supports_reasoning=True,
                    supports_thinking_toggle=True,
                    request_controls_on=["enable_thinking"],
                    request_controls_off=["disable_thinking"],
                    default_reasoning_effort="on",
                    reasoning_visibility="provider_exposed",
                    discovery_method="ollama_details",
                )
        except Exception:
            logger.debug("Ollama probe failed for %s", model_name, exc_info=True)
        return self._negative(model_name)

    def _negative(self, model_name: str) -> DiscoveredReasoningCapability:
        return DiscoveredReasoningCapability(
            model_name=model_name,
            model_kind="chat",
            reasoning_capabilities_known=True,
            supported_reasoning_efforts=[],
            reasoning_effort_values={},
            supports_reasoning=False,
            supports_thinking_toggle=False,
            request_controls_on=[],
            request_controls_off=[],
            default_reasoning_effort=None,
            reasoning_visibility="hidden",
            discovery_method="ollama_negative",
        )

    def _auth_headers(self) -> dict[str, str]:
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


class _LMStudioProbe(_ReasoningProbe):
    def probe(self, model_name: str) -> DiscoveredReasoningCapability:
        try:
            response = self.http.get(
                f"{self.base_url}/v1/models",
                timeout=httpx.Timeout(10.0),
                headers=self._auth_headers(),
            )
            if response.status_code != 200:
                return self._negative(model_name)
            data = response.json()
            models = data.get("data", [])
            for model in models:
                if model.get("id") != model_name:
                    continue
                allowed = model.get("allowed_options", {}) or {}
                reasoning = allowed.get("reasoning", {}) or {}
                efforts = reasoning.get("efforts", [])
                if not isinstance(efforts, list):
                    efforts = []
                values = reasoning.get("values", {}) or {}
                if not isinstance(values, dict):
                    values = {}
                if efforts:
                    return DiscoveredReasoningCapability(
                        model_name=model_name,
                        model_kind="chat",
                        reasoning_capabilities_known=True,
                        supported_reasoning_efforts=[
                            e for e in efforts if isinstance(e, str)
                        ],
                        reasoning_effort_values={
                            str(k): str(v) for k, v in values.items()
                        },
                        supports_reasoning=True,
                        supports_thinking_toggle=bool(reasoning.get("toggle")),
                        request_controls_on=list(
                            reasoning.get("controls_on", []) or []
                        ),
                        request_controls_off=list(
                            reasoning.get("controls_off", []) or []
                        ),
                        default_reasoning_effort=reasoning.get("default"),
                        reasoning_visibility="provider_exposed",
                        discovery_method="lmstudio_catalog",
                    )
        except Exception:
            logger.debug("LM Studio probe failed for %s", model_name, exc_info=True)
        return self._negative(model_name)

    def _negative(self, model_name: str) -> DiscoveredReasoningCapability:
        return DiscoveredReasoningCapability(
            model_name=model_name,
            model_kind="chat",
            reasoning_capabilities_known=True,
            supported_reasoning_efforts=[],
            reasoning_effort_values={},
            supports_reasoning=False,
            supports_thinking_toggle=False,
            request_controls_on=[],
            request_controls_off=[],
            default_reasoning_effort=None,
            reasoning_visibility="hidden",
            discovery_method="lmstudio_negative",
        )

    def _auth_headers(self) -> dict[str, str]:
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


class _GenericProbe(_ReasoningProbe):
    def probe(self, model_name: str) -> DiscoveredReasoningCapability:
        try:
            payload = {
                "model": model_name,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
                "temperature": 0.0,
                "stream": False,
                "reasoning": {"effort": "low"},
            }
            response = self.http.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                timeout=httpx.Timeout(15.0),
                headers=self._auth_headers(),
            )
            if response.status_code < 400:
                return DiscoveredReasoningCapability(
                    model_name=model_name,
                    model_kind="chat",
                    reasoning_capabilities_known=True,
                    supported_reasoning_efforts=["low", "medium", "high"],
                    reasoning_effort_values={
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                    },
                    supports_reasoning=True,
                    supports_thinking_toggle=False,
                    request_controls_on=["reasoning_effort"],
                    request_controls_off=[],
                    default_reasoning_effort="medium",
                    reasoning_visibility="provider_exposed",
                    discovery_method="generic_probe_positive",
                )
        except Exception:
            logger.debug("Generic probe failed for %s", model_name, exc_info=True)
        return DiscoveredReasoningCapability(
            model_name=model_name,
            model_kind="chat",
            reasoning_capabilities_known=True,
            supported_reasoning_efforts=[],
            reasoning_effort_values={},
            supports_reasoning=False,
            supports_thinking_toggle=False,
            request_controls_on=[],
            request_controls_off=[],
            default_reasoning_effort=None,
            reasoning_visibility="hidden",
            discovery_method="generic_probe_negative",
        )

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


def _build_probe(
    provider: ProviderConfig,
    api_key: str | None,
    http_client: httpx.Client,
) -> _ReasoningProbe:
    provider_type = (provider.provider_type or "").lower()
    if provider_type == "ollama":
        return _OllamaProbe(provider=provider, api_key=api_key, http_client=http_client)
    if provider_type == "lmstudio":
        return _LMStudioProbe(
            provider=provider, api_key=api_key, http_client=http_client
        )
    return _OpenAICompatibleProbe(
        provider=provider, api_key=api_key, http_client=http_client
    )


@dataclass(slots=True)
class ReasoningCapabilityDiscoveryService:
    db: Session
    registry: ProviderRegistry
    configs: Any = field(init=False)
    cache: ProviderModelCacheRepository = field(init=False)
    secrets: Any = field(init=False)
    audit: AuditService = field(init=False)

    def __post_init__(self) -> None:
        from app.providers.repositories.configs import ProviderConfigsRepository
        from app.providers.services.secret_service import ProviderSecretService

        object.__setattr__(self, "configs", ProviderConfigsRepository(self.db))
        object.__setattr__(self, "cache", ProviderModelCacheRepository(self.db))
        object.__setattr__(self, "secrets", ProviderSecretService(self.db))
        object.__setattr__(self, "audit", AuditService(self.db))

    def discover_for_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        model_names: list[str] | None = None,
    ) -> ReasoningDiscoveryResult:
        provider: ProviderConfig | None = self.configs.get_accessible_by_id(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
            owner_user_id=actor_user_id,
        )
        if provider is None:
            raise ApiError(
                code="PROVIDER_NOT_FOUND",
                message="Provider configuration not found.",
                status_code=404,
            )
        if not provider.supports_chat:
            raise ApiError(
                code="PROVIDER_CHAT_UNSUPPORTED",
                message="Provider does not support chat models.",
                status_code=400,
            )

        api_key = (
            None
            if provider.provider_type == "cline"
            else self.secrets.get_secret_value(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
                secret_type="api_key",
            )
        )

        _acquire_reasoning_discovery_slot(provider_config_id)
        try:
            return self._run_discovery(
                provider=provider,
                api_key=api_key,
                model_names=model_names,
                actor_user_id=actor_user_id,
            )
        finally:
            _release_reasoning_discovery_slot(provider_config_id)

    def _run_discovery(
        self,
        *,
        provider: ProviderConfig,
        api_key: str | None,
        model_names: list[str] | None,
        actor_user_id: uuid.UUID | None,
    ) -> ReasoningDiscoveryResult:
        discovered: list[DiscoveredReasoningCapability] = []
        skipped: list[str] = []
        errors: list[str] = []

        if model_names is None:
            rows = self.cache.list_models(
                tenant_id=provider.tenant_id,
                provider_config_id=provider.id,
                model_kind="chat",
            )
            target_names = [row.model_name for row in rows]
        else:
            target_names = model_names

        if not target_names:
            return ReasoningDiscoveryResult(
                provider_config_id=provider.id,
                provider_type=provider.provider_type,
                discovered=[],
                skipped=[],
                errors=[],
            )

        timeout = httpx.Timeout(
            connect=5.0,
            read=min(provider.timeout_seconds, 30),
            write=5.0,
            pool=5.0,
        )
        http_client = httpx.Client(timeout=timeout)
        try:
            probe = _build_probe(provider, api_key, http_client)
            for model_name in target_names:
                try:
                    result = probe.probe(model_name)
                    discovered.append(result)
                    self._persist_capabilities(
                        tenant_id=provider.tenant_id,
                        provider_config_id=provider.id,
                        model_name=model_name,
                        capability=result,
                        provider_type=provider.provider_type,
                        base_url=provider.api_base_url,
                    )
                except Exception as exc:
                    logger.exception(
                        "Reasoning discovery failed for model %s",
                        model_name,
                        extra={
                            "tenant_id": str(provider.tenant_id),
                            "provider_config_id": str(provider.id),
                            "model_name": model_name,
                        },
                    )
                    errors.append(f"{model_name}: {str(exc)}")
        finally:
            http_client.close()

        self.db.flush()

        self.audit.write_event(
            tenant_id=provider.tenant_id,
            actor_user_id=actor_user_id,
            action="provider.reasoning.discover",
            resource_type="provider_config",
            resource_id=str(provider.id),
            details={
                "provider_type": provider.provider_type,
                "discovered_count": str(len(discovered)),
                "error_count": str(len(errors)),
            },
        )

        return ReasoningDiscoveryResult(
            provider_config_id=provider.id,
            provider_type=provider.provider_type,
            discovered=discovered,
            skipped=skipped,
            errors=errors,
        )

    def _persist_capabilities(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        model_name: str,
        capability: DiscoveredReasoningCapability,
        provider_type: str,
        base_url: str | None,
    ) -> None:
        row = self.cache.get_model(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
            model_name=model_name,
            model_kind="chat",
        )
        existing = dict(row.capabilities_json or {}) if row is not None else {}
        merged = merge_reasoning_capabilities(
            provider_type=provider_type,
            model_name=model_name,
            base_url=base_url,
            advertised={
                **existing,
                "reasoning_capabilities_known": capability.reasoning_capabilities_known,
                "supported_reasoning_efforts": capability.supported_reasoning_efforts,
                "reasoning_effort_values": capability.reasoning_effort_values,
                "supports_reasoning": capability.supports_reasoning,
                "supports_thinking_toggle": capability.supports_thinking_toggle,
                "request_controls_on": capability.request_controls_on,
                "request_controls_off": capability.request_controls_off,
                "default_reasoning_effort": capability.default_reasoning_effort,
                "reasoning_visibility": capability.reasoning_visibility,
            },
        )
        if row is None:
            row = ProviderModelCache(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                model_name=model_name,
                model_kind="chat",
                display_name=model_name,
                context_window=None,
                capabilities_json=merged,
                is_available=True,
            )
            self.db.add(row)
        else:
            row.capabilities_json = merged
        row.last_seen_at = datetime.now(tz=UTC)
