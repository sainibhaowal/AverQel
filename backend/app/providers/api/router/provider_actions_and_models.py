"""Providers API — routes part 2 (9 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.providers.api.router.shared import (
    ApiError,
    AuthContext,
    ProviderConfig,
    ProviderConfigResponse,
    ProviderConfigUpdateRequest,
    ProviderDeleteResponse,
    ProviderHealthResponse,
    ProviderHealthService,
    ProviderManagementService,
    ProviderModelListResponse,
    ProviderModelPullRequest,
    ProviderModelPullResponse,
    ProviderModelsService,
    ProviderRegistry,
    ProviderTestResponse,
    ReasoningCapabilityDiscoveryService,
    ReasoningDiscoveryItem,
    ReasoningDiscoveryRequest,
    ReasoningDiscoveryResponse,
    Session,
    Settings,
    _active_chat_model_for_provider,
    _commit_or_rollback,
    _enforce_tenant_scope,
    _health_response,
    _provider_config_response,
    _provider_model_responses,
    _ProviderModelContext,
    add_user_notification,
    get_auth_context,
    get_db,
    get_settings,
    notify_platform_admins,
    require_permissions,
    require_request_tenant_id,
    router,
    uuid,
)


@router.get(
    "/{provider_id}",
    response_model=ProviderConfigResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderConfigResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderManagementService(db)
    provider = service.get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    return _provider_config_response(service, tenant_id=auth.tenant_id, provider=provider)


@router.patch(
    "/{provider_id}",
    response_model=ProviderConfigResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def update_provider(
    provider_id: uuid.UUID,
    payload: ProviderConfigUpdateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderConfigResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    values = payload.model_dump(exclude_none=True, exclude={"api_key"})
    service = ProviderManagementService(db)
    provider = service.update_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
        values=values,
        api_key=payload.api_key,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to update provider config.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return _provider_config_response(service, tenant_id=auth.tenant_id, provider=provider)


@router.delete(
    "/{provider_id}",
    response_model=ProviderDeleteResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def delete_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDeleteResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderManagementService(db)
    status = service.delete_or_disable_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to delete or disable provider config.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderDeleteResponse(provider_id=provider_id, status=status)


@router.post(
    "/{provider_id}/test",
    response_model=ProviderTestResponse,
    dependencies=[Depends(require_permissions("providers:test"))],
)
def test_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderTestResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = ProviderModelsService(db, ProviderRegistry(settings)).test_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    if row.status.lower() not in {"healthy", "ok", "success"}:
        provider = ProviderManagementService(db).get_provider(
            tenant_id=auth.tenant_id,
            provider_config_id=provider_id,
            actor_user_id=auth.user_id,
        )
        recipient_id = provider.owner_user_id or auth.user_id
        add_user_notification(
            db,
            tenant_id=auth.tenant_id,
            recipient_user_id=recipient_id,
            event_domain="provider",
            event_type="health_check_failed",
            title="Provider health check failed",
            message=f"{provider.display_name} is not responding successfully. Review provider settings and health details.",
            href="/dashboard/settings/providers",
            resource_id=provider_id,
            idempotency_key=f"provider:failed:{provider_id}:{row.checked_at.strftime('%Y%m%d%H%M')}",
        )
        notify_platform_admins(
            db,
            event_domain="provider",
            event_type="health_check_failed",
            title="Provider health check failed",
            message=f"A provider health check failed for {provider.display_name}.",
            href="/dashboard/settings/providers",
            resource_id=provider_id,
        )
    _commit_or_rollback(
        db=db,
        message="Failed to test provider.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderTestResponse(
        provider_id=str(provider_id),
        status=row.status,
        latency_ms=row.latency_ms,
        http_status=row.http_status,
        error_code=row.error_code,
        error_message_redacted=row.error_message_redacted,
        metadata_json=dict(row.metadata_json or {}),
        checked_at=row.checked_at,
    )


@router.get(
    "/{provider_id}/health",
    response_model=ProviderHealthResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_provider_health(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderHealthResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    ProviderManagementService(db).get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    service = ProviderHealthService(db, ProviderRegistry(settings))
    row = service.latest(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
    )
    if row is None:
        raise ApiError(
            code="PROVIDER_HEALTH_CHECK_FAILED",
            message="Provider health has not been checked yet.",
            status_code=404,
        )
    response = _health_response(row)
    if response is None:
        raise ApiError(
            code="PROVIDER_HEALTH_CHECK_FAILED",
            message="Provider health has not been checked yet.",
            status_code=404,
        )
    return response


@router.post(
    "/{provider_id}/models/refresh",
    response_model=ProviderModelListResponse,
    dependencies=[Depends(require_permissions("providers:test"))],
)
def refresh_provider_models(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    # Keep the provider row loaded before refresh. Its defaults can change while
    # the catalog is refreshed, so snapshot it after refresh but before commit.
    provider_row = db.get(ProviderConfig, provider_id)
    assigned_chat_model = _active_chat_model_for_provider(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_config_id=provider_id,
    )
    models_service = ProviderModelsService(db, ProviderRegistry(settings))
    rows = models_service.refresh_models(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    provider = (
        _ProviderModelContext(
            id=provider_row.id,
            provider_type=provider_row.provider_type,
            api_base_url=provider_row.api_base_url,
            metadata_json=dict(provider_row.metadata_json or {}),
            supports_chat=provider_row.supports_chat,
            default_chat_model=provider_row.default_chat_model,
        )
        if provider_row is not None
        else None
    )
    _commit_or_rollback(
        db=db,
        message="Failed to refresh provider models.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderModelListResponse(
        items=_provider_model_responses(
            rows,
            provider=provider,
            assigned_chat_model=assigned_chat_model,
        )
    )


@router.get(
    "/{provider_id}/models",
    response_model=ProviderModelListResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def list_provider_models(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    models_service = ProviderModelsService(db, ProviderRegistry(settings))
    rows = models_service.list_models(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    provider = db.get(ProviderConfig, provider_id)
    assigned_chat_model = _active_chat_model_for_provider(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_config_id=provider_id,
    )
    return ProviderModelListResponse(
        items=_provider_model_responses(
            rows,
            provider=provider,
            assigned_chat_model=assigned_chat_model,
        )
    )


@router.post(
    "/{provider_id}/models/pull",
    response_model=ProviderModelPullResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def pull_provider_model(
    provider_id: uuid.UUID,
    payload: ProviderModelPullRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelPullResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    model_name = ProviderModelsService(db, ProviderRegistry(settings)).pull_model(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        model_name=payload.model_name,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to pull provider model.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderModelPullResponse(
        status="accepted", message=f"Model {model_name} pull requested."
    )


@router.post(
    "/{provider_id}/models/reasoning/discover",
    response_model=ReasoningDiscoveryResponse,
    dependencies=[Depends(require_permissions("providers:test"))],
)
def discover_reasoning_capabilities(
    provider_id: uuid.UUID,
    payload: ReasoningDiscoveryRequest | None = None,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ReasoningDiscoveryResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ReasoningCapabilityDiscoveryService(db, ProviderRegistry(settings))
    result = service.discover_for_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
        model_names=payload.model_names if payload else None,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to persist reasoning capability discoveries.",
        context={
            "tenant_id": str(auth.tenant_id),
            "provider_id": str(provider_id),
        },
    )
    return ReasoningDiscoveryResponse(
        provider_config_id=str(result.provider_config_id),
        provider_type=result.provider_type,
        discovered=[
            ReasoningDiscoveryItem(
                model_name=d.model_name,
                model_kind=d.model_kind,
                reasoning_capabilities_known=d.reasoning_capabilities_known,
                supported_reasoning_efforts=d.supported_reasoning_efforts,
                reasoning_effort_values=d.reasoning_effort_values,
                supports_reasoning=d.supports_reasoning,
                supports_thinking_toggle=d.supports_thinking_toggle,
                request_controls_on=d.request_controls_on,
                request_controls_off=d.request_controls_off,
                default_reasoning_effort=d.default_reasoning_effort,
                reasoning_visibility=d.reasoning_visibility,
                discovery_method=d.discovery_method,
                discovery_error=d.discovery_error,
            )
            for d in result.discovered
        ],
        skipped=result.skipped,
        errors=result.errors,
    )
