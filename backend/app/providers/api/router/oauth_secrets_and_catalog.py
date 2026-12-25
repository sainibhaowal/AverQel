"""Providers API — routes part 3 (9 endpoints)."""

from __future__ import annotations

from fastapi import Depends, Query

from app.providers.api.router.shared import (
    OPTIONAL_CODE_QUERY,
    OPTIONAL_STATE_QUERY,
    OPTIONAL_TENANT_QUERY,
    Any,
    ApiError,
    AuthContext,
    ProviderDisconnectResponse,
    ProviderManagementService,
    ProviderOAuthCallbackResponse,
    ProviderOAuthService,
    ProviderOAuthStartRequest,
    ProviderOAuthStartResponse,
    ProviderOAuthStatusResponse,
    ProviderRotateSecretRequest,
    Session,
    Settings,
    _commit_or_rollback,
    _enforce_tenant_scope,
    get_auth_context,
    get_db,
    get_settings,
    require_permissions,
    require_request_tenant_id,
    router,
    uuid,
)


@router.post(
    "/oauth/openai/start",
    response_model=ProviderOAuthStartResponse,
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def start_openai_oauth(
    payload: ProviderOAuthStartRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderOAuthStartResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    if payload.provider_type != "openai":
        raise ApiError(
            code="PROVIDER_OAUTH_UNSUPPORTED",
            message="OAuth is only defined for OpenAI/Codex in this phase.",
            status_code=400,
        )
    available, authorization_url, message = ProviderOAuthService(db, settings).start(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to initialize provider OAuth flow.",
        context={"tenant_id": str(auth.tenant_id), "provider_type": "openai"},
    )
    return ProviderOAuthStartResponse(
        available=available,
        authorization_url=authorization_url,
        message=message,
    )


@router.get("/oauth/openai/callback", response_model=ProviderOAuthCallbackResponse)
def openai_oauth_callback(
    code: str | None = OPTIONAL_CODE_QUERY,
    state: str | None = OPTIONAL_STATE_QUERY,
    tenant_id: uuid.UUID | None = OPTIONAL_TENANT_QUERY,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderOAuthCallbackResponse:
    if tenant_id is None:
        raise ApiError(
            code="TENANT_REQUIRED",
            message="tenant_id query parameter is required for OAuth callback handling.",
            status_code=400,
        )
    connected, message = ProviderOAuthService(db, settings).callback(
        tenant_id=tenant_id,
        actor_user_id=None,
        code=code,
        state=state,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to handle provider OAuth callback.",
        context={"tenant_id": str(tenant_id), "provider_type": "openai"},
    )
    return ProviderOAuthCallbackResponse(connected=connected, message=message)


@router.get(
    "/oauth/openai/status",
    response_model=ProviderOAuthStatusResponse,
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def openai_oauth_status(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderOAuthStatusResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderOAuthService(db, settings)
    available, message = service.status(tenant_id=auth.tenant_id)
    return ProviderOAuthStatusResponse(
        available=available,
        connected=service.connected(tenant_id=auth.tenant_id),
        provider_type="openai",
        message=message,
    )


@router.post(
    "/{provider_id}/disconnect",
    response_model=ProviderDisconnectResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def disconnect_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDisconnectResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    count = ProviderManagementService(db).disconnect_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to disconnect provider.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderDisconnectResponse(provider_id=str(provider_id), revoked_secret_count=count)


@router.post(
    "/{provider_id}/refresh-token",
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def refresh_provider_token(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDisconnectResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    ProviderManagementService(db).get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    raise ApiError(
        code="PROVIDER_OAUTH_UNSUPPORTED",
        message="Provider token refresh is not available until officially supported and implemented.",
        status_code=400,
    )


@router.post(
    "/{provider_id}/rotate-secret",
    response_model=ProviderDisconnectResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def rotate_provider_secret(
    provider_id: uuid.UUID,
    payload: ProviderRotateSecretRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDisconnectResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    ProviderManagementService(db).rotate_secret(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        secret_type=payload.secret_type,
        secret_value=payload.secret_value,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to rotate provider secret.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderDisconnectResponse(provider_id=str(provider_id), revoked_secret_count=0)


@router.get(
    "/models/catalog/status",
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_models_catalog_status(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Return the active models.dev catalog source, counts, and last sync timestamp."""
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.providers.services.catalog.models_catalog import get_catalog_status

    return get_catalog_status()


@router.post(
    "/models/catalog/sync",
    dependencies=[Depends(require_permissions("providers:test"))],
)
def sync_models_catalog(
    force: bool = Query(default=False),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Sync the live models.dev catalog from https://models.opencode.ai/api.json."""
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.providers.services.catalog.models_catalog import sync_live_models_catalog

    return sync_live_models_catalog(force=force)


@router.get(
    "/usage-limits",
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_providers_usage_limits(
    provider_key: str | None = Query(default=None),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Return observed provider request/token rate-limit headers and reset timers."""
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.providers.services.utils.usage_normalizer import get_provider_rate_limits

    return {"limits": get_provider_rate_limits(provider_key)}
