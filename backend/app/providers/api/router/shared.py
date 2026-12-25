from __future__ import annotations

import hashlib
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.auth.tenancy import require_request_tenant_id
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.infra.database.session import get_db, managed_db_session
from app.notifications.services.user_notifications import (
    add_user_notification,
    notify_platform_admins,
)
from app.providers.models.config import ProviderConfig
from app.providers.repositories.assignments import ProviderAssignmentsRepository
from app.providers.schemas import (
    MaskedProviderSecretResponse,
    ProviderAssignmentCreateRequest,
    ProviderAssignmentListResponse,
    ProviderAssignmentResponse,
    ProviderAssignmentUpdateRequest,
    ProviderCatalogEntry,
    ProviderCatalogResponse,
    ProviderConfigCreateRequest,
    ProviderConfigListResponse,
    ProviderConfigResponse,
    ProviderConfigUpdateRequest,
    ProviderDeleteResponse,
    ProviderDisconnectResponse,
    ProviderHealthResponse,
    ProviderModelListResponse,
    ProviderModelPreviewRequest,
    ProviderModelPullRequest,
    ProviderModelPullResponse,
    ProviderModelResponse,
    ProviderOAuthCallbackResponse,
    ProviderOAuthStartRequest,
    ProviderOAuthStartResponse,
    ProviderOAuthStatusResponse,
    ProviderRotateSecretRequest,
    ProviderTestResponse,
    ProviderVoiceOption,
    ProviderVoiceOptionsResponse,
    ReasoningDiscoveryItem,
    ReasoningDiscoveryRequest,
    ReasoningDiscoveryResponse,
)
from app.providers.services import (
    ProviderHealthService,
    ProviderManagementService,
    ProviderModelsService,
    ProviderOAuthService,
)
from app.providers.services.adapters.openai_compatible_config import (
    openai_compatible_settings,
    provider_model_listing_enabled,
)
from app.providers.services.catalog.models_service import (
    acquire_model_discovery_slot,
    provider_request_error_to_api_error,
    release_model_discovery_slot,
)
from app.providers.services.catalog.reasoning_capabilities import merge_reasoning_capabilities
from app.providers.services.catalog.reasoning_capability_discovery import (
    ReasoningCapabilityDiscoveryService,
)
from app.providers.services.core.base import ProviderCapabilityError, ProviderRequestError
from app.providers.services.core.registry import ProviderRegistry
from app.providers.services.security.secret_service import ProviderSecretService
from app.providers.services.utils.context_window import resolve_verified_context_window

logger = logging.getLogger(__name__)

OPTIONAL_WORKSPACE_QUERY = Query(default=None)

OPTIONAL_CODE_QUERY = Query(default=None)

OPTIONAL_STATE_QUERY = Query(default=None)

OPTIONAL_TENANT_QUERY = Query(default=None)


@dataclass(frozen=True, slots=True)
class _ProviderModelContext:
    id: uuid.UUID
    provider_type: str
    api_base_url: str | None
    metadata_json: dict[str, Any]
    supports_chat: bool
    default_chat_model: str | None


def _is_database_lock_timeout(exc: OperationalError) -> bool:
    """Return whether a provider-list failure was caused by a transient lock."""

    original = getattr(exc, "orig", None)
    if getattr(original, "pgcode", None) == "55P03":
        return True
    detail = str(original or exc).lower()
    return "lock timeout" in detail or "locknotavailable" in detail


def _enforce_tenant_scope(request_tenant_id: uuid.UUID, auth: AuthContext) -> None:
    if request_tenant_id != auth.tenant_id:
        raise ApiError(
            code="TENANT_SCOPE_MISMATCH",
            message="Requested tenant does not match authenticated tenant scope.",
            status_code=403,
        )


def _health_response(row: Any) -> ProviderHealthResponse | None:
    if row is None:
        return None
    return ProviderHealthResponse(
        status=row.status,
        latency_ms=row.latency_ms,
        http_status=row.http_status,
        error_code=row.error_code,
        error_message_redacted=row.error_message_redacted,
        metadata_json=dict(row.metadata_json or {}),
        checked_at=row.checked_at,
    )


def _masked_secret_response(row: Any) -> MaskedProviderSecretResponse:
    return MaskedProviderSecretResponse(
        secret_type=row.secret_type,
        masked_value=row.masked_value,
        expires_at=row.expires_at,
        metadata=dict(row.metadata or {}),
    )


def _provider_config_response(
    service: ProviderManagementService,
    *,
    tenant_id: uuid.UUID,
    provider: Any,
) -> ProviderConfigResponse:
    supports_web_search = provider.provider_type in {"tavily", "searxng"} or bool(
        dict(provider.metadata_json or {}).get("supports_web_search")
    )
    supports_voice = provider.provider_type in {
        "gemini_live",
        "openai_live",
        "cartesia",
        "elevenlabs",
        "deepgram",
        "groq",
        "lmstudio",
        "ollama",
    } or bool(dict(provider.metadata_json or {}).get("supports_voice"))
    return ProviderConfigResponse(
        id=provider.id,
        tenant_id=provider.tenant_id,
        workspace_id=provider.workspace_id,
        owner_user_id=provider.owner_user_id,
        visibility_scope=provider.visibility_scope,
        provider_type=provider.provider_type,
        display_name=provider.display_name,
        api_base_url=provider.api_base_url,
        auth_mode=provider.auth_mode,
        enabled=provider.enabled,
        is_local=provider.is_local,
        supports_chat=provider.supports_chat,
        supports_embeddings=provider.supports_embeddings,
        supports_reranking=provider.supports_reranking,
        supports_web_search=supports_web_search,
        supports_voice=supports_voice,
        supports_model_listing=provider.supports_model_listing,
        supports_model_install=provider.supports_model_install,
        default_chat_model=provider.default_chat_model,
        default_embedding_model=provider.default_embedding_model,
        default_reranker_model=provider.default_reranker_model,
        timeout_seconds=provider.timeout_seconds,
        priority=provider.priority,
        metadata_json=dict(provider.metadata_json or {}),
        created_at=provider.created_at,
        updated_at=provider.updated_at,
        secrets=[
            _masked_secret_response(item)
            for item in service.list_masked_secrets(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
            )
        ],
        latest_health=_health_response(
            service.get_latest_health(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
            )
        ),
    )


def _assignment_response(row: Any) -> ProviderAssignmentResponse:
    return ProviderAssignmentResponse(
        id=row.id,
        tenant_id=row.tenant_id,
        workspace_id=row.workspace_id,
        owner_user_id=row.owner_user_id,
        visibility_scope=row.visibility_scope,
        feature_scope=row.feature_scope,
        provider_config_id=row.provider_config_id,
        model_name=row.model_name,
        enabled=row.enabled,
        priority=row.priority,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _custom_reasoning_capabilities(
    provider: ProviderConfig | _ProviderModelContext | None,
) -> dict[str, Any] | None:
    if provider is None or provider.provider_type != "custom":
        return None
    configured = openai_compatible_settings(provider.metadata_json).reasoning
    efforts = (
        [effort for effort in configured.supported_efforts if effort in configured.effort_values]
        if configured.effort_parameter
        else []
    )
    return {
        "supports_reasoning": bool(efforts or configured.toggle_parameter),
        "reasoning_capabilities_known": True,
        "reasoning_visibility": "provider_exposed" if efforts else "hidden",
        "supports_thinking_summary_stream": bool(efforts) and configured.expose_response_reasoning,
        "supported_reasoning_efforts": efforts,
        "supports_thinking_toggle": bool(
            configured.toggle_parameter or configured.effort_off_value is not None
        ),
        "request_controls_on": (
            [configured.effort_parameter] if configured.effort_parameter else []
        )
        + ([configured.toggle_parameter] if configured.toggle_parameter else []),
        "request_controls_off": (
            [configured.toggle_parameter] if configured.toggle_parameter else []
        )
        + (
            [configured.effort_parameter]
            if configured.effort_off_value is not None and configured.effort_parameter
            else []
        ),
        "reasoning_effort_values": {effort: configured.effort_values[effort] for effort in efforts},
    }


def _model_response(
    row: Any,
    *,
    provider_type: str | None = None,
    base_url: str | None = None,
    custom_reasoning: dict[str, Any] | None = None,
) -> ProviderModelResponse:
    advertised_capabilities = dict(row.capabilities_json or {})
    capabilities = dict(advertised_capabilities)
    # Older cache rows can predate reasoning profiles. Resolve those profiles
    # in the response without rewriting persisted user/provider metadata; a
    # successful model refresh stores the merged result for subsequent reads.
    capabilities.update(
        merge_reasoning_capabilities(
            provider_type,
            row.model_name,
            base_url=base_url,
            advertised=capabilities,
        )
    )
    if custom_reasoning and advertised_capabilities.get("reasoning_capabilities_known") is not True:
        capabilities.update(custom_reasoning)
    context_window = row.context_window
    context_source = capabilities.get("context_window_source")
    if not isinstance(context_window, int) or context_window <= 0:
        verified = resolve_verified_context_window(
            row.model_name,
            provider_type=provider_type,
        )
        context_window = verified.context_window
        context_source = context_source or verified.source
    if context_source:
        capabilities["context_window_source"] = context_source
    from app.providers.services.catalog.models_catalog import lookup_model_catalog_entry

    catalog_entry = lookup_model_catalog_entry(row.model_name, provider_type=provider_type)
    if catalog_entry is not None:
        if catalog_entry.max_output_tokens is not None and "max_output_tokens" not in capabilities:
            capabilities["max_output_tokens"] = catalog_entry.max_output_tokens
        if catalog_entry.pricing is not None and "pricing" not in capabilities:
            capabilities["pricing"] = catalog_entry.pricing.to_dict()
    return ProviderModelResponse(
        id=getattr(row, "id", None),
        provider_config_id=getattr(row, "provider_config_id", None),
        model_name=row.model_name,
        model_kind=row.model_kind,
        display_name=row.display_name,
        context_window=context_window,
        capabilities_json=capabilities,
        is_available=row.is_available,
        last_seen_at=row.last_seen_at,
    )


def _provider_model_responses(
    rows: list[Any],
    *,
    provider: ProviderConfig | _ProviderModelContext | None,
    assigned_chat_model: str | None = None,
) -> list[ProviderModelResponse]:
    provider_type = provider.provider_type if provider is not None else None
    custom_reasoning = _custom_reasoning_capabilities(provider)
    responses = [
        _model_response(
            row,
            provider_type=provider_type,
            base_url=provider.api_base_url if provider is not None else None,
            custom_reasoning=custom_reasoning,
        )
        for row in rows
    ]
    default_model = (
        provider.default_chat_model.strip()
        if provider is not None and provider.supports_chat and provider.default_chat_model
        else ""
    )
    candidate_models = list(
        dict.fromkeys(model for model in (default_model, assigned_chat_model) if model)
    )
    for model_name in candidate_models:
        if any(
            response.model_kind == "chat" and response.model_name == model_name
            for response in responses
        ):
            continue

        # A default or assigned model can be valid before its first successful
        # catalog refresh (including when model listing is disabled). Return its
        # verified profile so DeepSpace can render controls on first use.
        verified = resolve_verified_context_window(
            model_name,
            provider_type=provider_type,
        )
        capabilities = merge_reasoning_capabilities(
            provider_type,
            model_name,
            base_url=provider.api_base_url if provider is not None else None,
        )
        if custom_reasoning is not None:
            capabilities = custom_reasoning
        responses.append(
            ProviderModelResponse(
                id=None,
                provider_config_id=provider.id if provider is not None else None,
                model_name=model_name,
                model_kind="chat",
                display_name=model_name,
                context_window=verified.context_window,
                capabilities_json={
                    **capabilities,
                    **({"context_window_source": verified.source} if verified.source else {}),
                },
                is_available=True,
                last_seen_at=None,
            )
        )
    return responses


def _active_chat_model_for_provider(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    provider_config_id: uuid.UUID,
) -> str | None:
    """Return this user's active chat model for the provider, within tenant scope."""
    assignment = ProviderAssignmentsRepository(db).get_active_assignment(
        tenant_id=tenant_id,
        workspace_id=None,
        feature_scope="chat",
        owner_user_id=user_id,
    )
    if assignment is None or assignment.provider_config_id != provider_config_id:
        return None
    model_name = assignment.model_name
    return model_name.strip() or None if isinstance(model_name, str) else None


def _commit_or_rollback(
    *,
    db: Session,
    message: str,
    context: dict[str, str],
) -> None:
    try:
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning(message, extra=context, exc_info=True)
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Provider operation failed.",
            status_code=500,
        ) from exc


_VOICE_OPTIONS_CACHE_TTL_SECONDS = 60.0

_VOICE_OPTIONS_CACHE_MAX_ENTRIES = 64

_VOICE_OPTIONS_CACHE_LOCK = threading.Lock()

_VOICE_OPTIONS_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}

_VOICE_OPTIONS_KEY_LOCKS: dict[str, threading.Lock] = {}

_VOICE_OPTIONS_FALLBACK: dict[str, list[dict[str, str]]] = {
    "cartesia": [
        {"id": "a0e99841-438c-4a64-b679-ae501e7d6091", "label": "Default · Warm Conversational"},
        {"id": "694f9389-aac1-45b6-b726-9d9369183238", "label": "Barbershop Man · Steady Male"},
        {"id": "79a125e8-cd45-4c13-8a67-188112f4dd22", "label": "British Lady · Clear Female"},
    ],
    "elevenlabs": [
        {"id": "21m00Tcm4TlvDq8ikWAM", "label": "Rachel · Calm Female"},
        {"id": "EXAVITQu4vr4xnSDxMaL", "label": "Bella · Soft Female"},
        {"id": "ErXwobaYiN019PkySvjV", "label": "Antoni · Well-Rounded Male"},
    ],
}

_voice_logger = logging.getLogger(__name__)


def _load_cached_voice_options(
    *,
    provider_id: uuid.UUID,
    provider_type: str,
    base_url: str | None,
    api_key: str | None,
    timeout_seconds: int,
    model_name: str | None,
) -> list[dict[str, str]]:
    from app.providers.services.adapters.voice_api_provider import VoiceApiProvider

    # Static catalogs do not perform network I/O and need no caching or locking.
    if provider_type not in {"cartesia", "elevenlabs"}:
        return VoiceApiProvider(
            provider_type=provider_type,
            base_url=base_url,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
        ).list_voice_personas(model=model_name)

    key_digest = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]
    cache_key = f"{provider_id}:{provider_type}:{base_url or ''}:{model_name or ''}:{key_digest}"
    now = time.monotonic()

    with _VOICE_OPTIONS_CACHE_LOCK:
        cached = _VOICE_OPTIONS_CACHE.get(cache_key)
        if cached is not None and cached[0] > now:
            return cached[1]
        key_lock = _VOICE_OPTIONS_KEY_LOCKS.setdefault(cache_key, threading.Lock())

    with key_lock:
        now = time.monotonic()
        stale_cached: list[dict[str, str]] | None = None
        with _VOICE_OPTIONS_CACHE_LOCK:
            cached = _VOICE_OPTIONS_CACHE.get(cache_key)
            if cached is not None:
                if cached[0] > now:
                    return cached[1]
                stale_cached = cached[1]

        try:
            options = VoiceApiProvider(
                provider_type=provider_type,
                base_url=base_url,
                api_key=api_key,
                timeout_seconds=timeout_seconds,
            ).list_voice_personas(model=model_name)
        except ProviderRequestError as exc:
            _voice_logger.warning(
                "Voice persona lookup failed for %s (%s); using fallback catalog",
                provider_type,
                exc,
            )
            return stale_cached or list(_VOICE_OPTIONS_FALLBACK.get(provider_type, []))

        with _VOICE_OPTIONS_CACHE_LOCK:
            if len(_VOICE_OPTIONS_CACHE) >= _VOICE_OPTIONS_CACHE_MAX_ENTRIES:
                _VOICE_OPTIONS_CACHE.clear()
            _VOICE_OPTIONS_CACHE[cache_key] = (
                time.monotonic() + _VOICE_OPTIONS_CACHE_TTL_SECONDS,
                options,
            )
        return options


router = APIRouter(prefix="/providers", tags=["providers"])

__all__ = [
    "APIRouter",
    "Any",
    "ApiError",
    "AuthContext",
    "Depends",
    "MaskedProviderSecretResponse",
    "OPTIONAL_CODE_QUERY",
    "OPTIONAL_STATE_QUERY",
    "OPTIONAL_TENANT_QUERY",
    "OPTIONAL_WORKSPACE_QUERY",
    "OperationalError",
    "ProviderAssignmentCreateRequest",
    "ProviderAssignmentListResponse",
    "ProviderAssignmentResponse",
    "ProviderAssignmentUpdateRequest",
    "ProviderAssignmentsRepository",
    "ProviderCapabilityError",
    "ProviderCatalogEntry",
    "ProviderCatalogResponse",
    "ProviderConfig",
    "ProviderConfigCreateRequest",
    "ProviderConfigListResponse",
    "ProviderConfigResponse",
    "ProviderConfigUpdateRequest",
    "ProviderDeleteResponse",
    "ProviderDisconnectResponse",
    "ProviderHealthResponse",
    "ProviderHealthService",
    "ProviderManagementService",
    "ProviderModelListResponse",
    "ProviderModelPreviewRequest",
    "ProviderModelPullRequest",
    "ProviderModelPullResponse",
    "ProviderModelResponse",
    "ProviderModelsService",
    "ProviderOAuthCallbackResponse",
    "ProviderOAuthService",
    "ProviderOAuthStartRequest",
    "ProviderOAuthStartResponse",
    "ProviderOAuthStatusResponse",
    "ProviderRegistry",
    "ProviderRequestError",
    "ProviderRotateSecretRequest",
    "ProviderSecretService",
    "ProviderTestResponse",
    "ProviderVoiceOption",
    "ProviderVoiceOptionsResponse",
    "Query",
    "ReasoningCapabilityDiscoveryService",
    "ReasoningDiscoveryItem",
    "ReasoningDiscoveryRequest",
    "ReasoningDiscoveryResponse",
    "Response",
    "Session",
    "Settings",
    "_ProviderModelContext",
    "_VOICE_OPTIONS_CACHE",
    "_VOICE_OPTIONS_CACHE_LOCK",
    "_VOICE_OPTIONS_CACHE_MAX_ENTRIES",
    "_VOICE_OPTIONS_CACHE_TTL_SECONDS",
    "_VOICE_OPTIONS_FALLBACK",
    "_VOICE_OPTIONS_KEY_LOCKS",
    "_active_chat_model_for_provider",
    "_assignment_response",
    "_commit_or_rollback",
    "_custom_reasoning_capabilities",
    "_enforce_tenant_scope",
    "_health_response",
    "_is_database_lock_timeout",
    "_load_cached_voice_options",
    "_masked_secret_response",
    "_model_response",
    "_provider_config_response",
    "_provider_model_responses",
    "_voice_logger",
    "acquire_model_discovery_slot",
    "add_user_notification",
    "dataclass",
    "get_auth_context",
    "get_db",
    "get_settings",
    "hashlib",
    "logger",
    "logging",
    "managed_db_session",
    "merge_reasoning_capabilities",
    "notify_platform_admins",
    "openai_compatible_settings",
    "provider_model_listing_enabled",
    "provider_request_error_to_api_error",
    "release_model_discovery_slot",
    "require_permissions",
    "require_request_tenant_id",
    "resolve_verified_context_window",
    "router",
    "threading",
    "time",
    "uuid",
]
