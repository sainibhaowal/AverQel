"""Providers API — routes part 1 (9 endpoints)."""

from __future__ import annotations

from fastapi import Depends, Query

from app.providers.api.router.shared import (
    OPTIONAL_WORKSPACE_QUERY,
    ApiError,
    AuthContext,
    OperationalError,
    ProviderAssignmentCreateRequest,
    ProviderAssignmentListResponse,
    ProviderAssignmentResponse,
    ProviderAssignmentUpdateRequest,
    ProviderCapabilityError,
    ProviderCatalogEntry,
    ProviderCatalogResponse,
    ProviderConfig,
    ProviderConfigCreateRequest,
    ProviderConfigListResponse,
    ProviderConfigResponse,
    ProviderManagementService,
    ProviderModelListResponse,
    ProviderModelPreviewRequest,
    ProviderModelResponse,
    ProviderRegistry,
    ProviderRequestError,
    ProviderSecretService,
    ProviderVoiceOption,
    ProviderVoiceOptionsResponse,
    Response,
    Session,
    Settings,
    _assignment_response,
    _commit_or_rollback,
    _enforce_tenant_scope,
    _is_database_lock_timeout,
    _load_cached_voice_options,
    _provider_config_response,
    acquire_model_discovery_slot,
    get_auth_context,
    get_db,
    get_settings,
    logger,
    managed_db_session,
    merge_reasoning_capabilities,
    provider_model_listing_enabled,
    provider_request_error_to_api_error,
    release_model_discovery_slot,
    require_permissions,
    require_request_tenant_id,
    resolve_verified_context_window,
    router,
    uuid,
)


@router.get(
    "",
    response_model=ProviderConfigListResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
async def list_providers(
    workspace_id: uuid.UUID | None = OPTIONAL_WORKSPACE_QUERY,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
) -> ProviderConfigListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.deepspace.integrations.client_proxy import (
        INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
        client_proxy_registry,
    )

    if client_proxy_registry.is_client_connected(str(auth.tenant_id), str(auth.user_id)):
        try:
            items_data = await client_proxy_registry.db_proxy_call(
                str(auth.tenant_id),
                str(auth.user_id),
                "db.providers.list_providers",
                {"workspace_id": str(workspace_id) if workspace_id else None},
                timeout=INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
            )
            return ProviderConfigListResponse(
                items=[ProviderConfigResponse.model_validate(item) for item in items_data]
            )
        except (TimeoutError, RuntimeError, OSError):
            logger.warning(
                "Client provider storage unavailable; using server-side provider data.",
                extra={"tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id)},
            )

    # Do not acquire a database connection until the client-owned storage
    # branch is complete.  A suspended client must never occupy a pool slot
    # while its RPC timeout elapses.
    with managed_db_session() as db:
        service = ProviderManagementService(db)
        try:
            items = service.list_providers(
                tenant_id=auth.tenant_id,
                actor_user_id=auth.user_id,
                workspace_id=workspace_id,
            )
        except OperationalError as exc:
            # A concurrent maintenance request can still hold a row lock if
            # it started before advisory locking was deployed.  Serve the
            # persisted provider configuration instead of surfacing a 500;
            # the next request will refresh the managed cache once the lock is
            # free.  Never hide unrelated database failures.
            if not _is_database_lock_timeout(exc):
                raise
            db.rollback()
            logger.warning(
                "Provider maintenance was lock-contended; serving persisted provider rows.",
                extra={"tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id)},
            )
            items = list(
                service.configs.list_by_workspace(
                    tenant_id=auth.tenant_id,
                    workspace_id=None,
                    owner_user_id=auth.user_id,
                )
            )
        return ProviderConfigListResponse(
            items=[
                _provider_config_response(service, tenant_id=auth.tenant_id, provider=item)
                for item in items
            ]
        )


@router.post(
    "",
    response_model=ProviderConfigResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
async def create_provider(
    payload: ProviderConfigCreateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderConfigResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_client_connected(str(auth.tenant_id), str(auth.user_id)):
        payload_dict = payload.model_dump()
        if "workspace_id" in payload_dict and payload_dict["workspace_id"]:
            payload_dict["workspace_id"] = str(payload_dict["workspace_id"])
        provider_data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.providers.create_provider",
            payload_dict,
        )
        return ProviderConfigResponse.model_validate(provider_data)

    service = ProviderManagementService(db)
    provider = service.create_provider(
        tenant_id=auth.tenant_id,
        workspace_id=payload.workspace_id,
        actor_user_id=auth.user_id,
        provider_type=payload.provider_type,
        display_name=payload.display_name,
        api_base_url=payload.api_base_url,
        auth_mode=payload.auth_mode,
        enabled=payload.enabled,
        is_local=payload.is_local,
        supports_chat=payload.supports_chat,
        supports_embeddings=payload.supports_embeddings,
        supports_reranking=payload.supports_reranking,
        supports_web_search=payload.supports_web_search,
        supports_voice=payload.supports_voice,
        supports_model_listing=payload.supports_model_listing,
        supports_model_install=payload.supports_model_install,
        default_chat_model=payload.default_chat_model,
        default_embedding_model=payload.default_embedding_model,
        default_reranker_model=payload.default_reranker_model,
        timeout_seconds=payload.timeout_seconds,
        priority=payload.priority,
        metadata_json=payload.metadata_json,
        api_key=payload.api_key,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to create provider config.",
        context={"tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id)},
    )
    return _provider_config_response(service, tenant_id=auth.tenant_id, provider=provider)


@router.get(
    "/catalog/supported-types",
    response_model=ProviderCatalogResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_supported_provider_types(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderCatalogResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderManagementService(db)
    return ProviderCatalogResponse(
        items=[ProviderCatalogEntry.model_validate(item) for item in service.list_supported_types()]
    )


@router.post(
    "/models/preview",
    response_model=ProviderModelListResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def preview_models(
    payload: ProviderModelPreviewRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    provider = ProviderConfig(
        tenant_id=auth.tenant_id,
        owner_user_id=auth.user_id,
        workspace_id=payload.workspace_id,
        provider_type=payload.provider_type,
        display_name=payload.provider_type,
        api_base_url=payload.api_base_url,
        auth_mode=payload.auth_mode,
        enabled=True,
        is_local=payload.auth_mode == "local_no_key"
        or payload.provider_type in {"ollama", "lmstudio"},
        supports_chat=payload.supports_chat,
        supports_embeddings=payload.supports_embeddings,
        supports_reranking=payload.supports_reranking,
        supports_model_listing=payload.supports_model_listing,
        supports_model_install=False,
        default_chat_model=None,
        default_embedding_model=None,
        default_reranker_model=None,
        timeout_seconds=30,
        priority=100,
        metadata_json=dict(payload.metadata_json or {}),
    )
    registry = ProviderRegistry(settings)
    acquire_model_discovery_slot("preview")
    try:
        from app.providers.services.adapters.voice_api_provider import (
            VOICE_PROVIDER_TYPES,
            VoiceApiProvider,
        )

        if payload.provider_type in VOICE_PROVIDER_TYPES:
            voice_provider = VoiceApiProvider(
                provider_type=payload.provider_type,
                base_url=payload.api_base_url,
                api_key=payload.api_key,
            )
            infos = voice_provider.list_voice_models()
        else:
            discovery_api_key = (
                None if payload.provider_type.strip().lower() == "cline" else payload.api_key
            )
            discovery = registry.get_model_discovery_provider_from_config(
                provider, api_key=discovery_api_key
            )
            logger.info(
                f"Model discovery for {payload.provider_type}: base_url={getattr(discovery, 'base_url', 'N/A')}"
            )
            listing_available = bool(
                provider_model_listing_enabled(
                    payload.provider_type,
                    payload.supports_model_listing,
                )
                and getattr(discovery, "supports_model_listing", True)
            )
            infos = (
                list(discovery.list_models()) if listing_available and payload.supports_chat else []
            )
            logger.info(f"Found {len(infos)} chat models, supports_chat={payload.supports_chat}")
            if listing_available and payload.supports_embeddings:
                infos.extend(list(discovery.list_embedding_models()))
            if listing_available and payload.supports_reranking:
                infos.extend(list(discovery.list_reranker_models()))
            if payload.provider_type == "groq" and payload.api_key:
                infos.extend(
                    VoiceApiProvider(
                        provider_type=payload.provider_type,
                        base_url=payload.api_base_url,
                        api_key=payload.api_key,
                    ).list_voice_models()
                )
    except ProviderCapabilityError as exc:
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message=str(exc),
            status_code=400,
        ) from exc
    except ProviderRequestError as exc:
        logger.error(f"ProviderRequestError: {exc}")
        raise provider_request_error_to_api_error(exc, operation="preview") from exc
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Exception in model preview: {exc}", exc_info=True)
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message="Provider model preview failed.",
            status_code=502,
        ) from exc
    finally:
        release_model_discovery_slot()

    items: list[ProviderModelResponse] = []
    seen: set[tuple[str, str]] = set()
    for info in infos:
        key = (info.name, info.kind)
        if key in seen:
            continue
        seen.add(key)
        context_window = info.context_window
        context_source = info.context_window_source
        if not isinstance(context_window, int) or context_window <= 0:
            verified = resolve_verified_context_window(
                info.name,
                provider_type=payload.provider_type,
            )
            context_window = verified.context_window
            context_source = context_source or verified.source
        capabilities = dict(info.capabilities)
        capabilities.update(
            merge_reasoning_capabilities(
                payload.provider_type,
                info.name,
                base_url=payload.api_base_url,
                advertised=capabilities,
            )
        )
        if context_source:
            capabilities["context_window_source"] = context_source
        items.append(
            ProviderModelResponse(
                id=None,
                provider_config_id=None,
                model_name=info.name,
                model_kind=info.kind,
                display_name=info.display_name,
                context_window=context_window,
                capabilities_json=capabilities,
                is_available=True,
                last_seen_at=None,
            )
        )
    return ProviderModelListResponse(items=items)


@router.get(
    "/{provider_id}/voice-options",
    response_model=ProviderVoiceOptionsResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_provider_voice_options(
    provider_id: uuid.UUID,
    model_name: str | None = Query(default=None, max_length=200),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderVoiceOptionsResponse:
    """Return the provider's available speech personas without exposing its key."""
    _enforce_tenant_scope(request_tenant_id, auth)
    provider = ProviderManagementService(db).get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    if not provider.enabled:
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message="Enable this provider before loading its voice personas.",
            status_code=400,
        )
    from app.providers.services.adapters.voice_api_provider import VOICE_PROVIDER_TYPES

    if provider.provider_type not in VOICE_PROVIDER_TYPES | {
        "gemini",
        "openai",
        "groq",
        "lmstudio",
        "ollama",
    }:
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message="The selected provider does not expose voice personas.",
            status_code=400,
        )
    api_key = ProviderSecretService(db).get_secret_value(
        tenant_id=auth.tenant_id,
        provider_config_id=provider.id,
        secret_type="api_key",
    )
    if not api_key and provider.provider_type not in {"lmstudio", "ollama"}:
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message="The selected voice provider is missing an API key.",
            status_code=400,
        )

    try:
        options = _load_cached_voice_options(
            provider_id=provider.id,
            provider_type=provider.provider_type,
            base_url=provider.api_base_url,
            api_key=api_key,
            timeout_seconds=provider.timeout_seconds,
            model_name=model_name,
        )
    except ProviderCapabilityError as exc:
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message=str(exc),
            status_code=400,
        ) from exc
    except ProviderRequestError as exc:
        raise provider_request_error_to_api_error(exc, operation="preview") from exc

    return ProviderVoiceOptionsResponse(
        provider_config_id=provider.id,
        provider_type=provider.provider_type,
        model_name=model_name,
        items=[ProviderVoiceOption(**item) for item in options],
    )


@router.post(
    "/assignments",
    response_model=ProviderAssignmentResponse,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def create_assignment(
    payload: ProviderAssignmentCreateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderAssignmentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = ProviderManagementService(db).create_assignment(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        workspace_id=payload.workspace_id,
        feature_scope=payload.feature_scope,
        provider_config_id=payload.provider_config_id,
        model_name=payload.model_name,
        enabled=payload.enabled,
        priority=payload.priority,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to create provider assignment.",
        context={
            "tenant_id": str(auth.tenant_id),
            "provider_id": str(payload.provider_config_id),
        },
    )
    return _assignment_response(row)


@router.get(
    "/assignments",
    response_model=ProviderAssignmentListResponse,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def list_assignments(
    workspace_id: uuid.UUID | None = OPTIONAL_WORKSPACE_QUERY,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderAssignmentListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    rows = ProviderManagementService(db).list_assignments(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
    )
    return ProviderAssignmentListResponse(items=[_assignment_response(row) for row in rows])


@router.patch(
    "/assignments/{assignment_id}",
    response_model=ProviderAssignmentResponse,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def update_assignment(
    assignment_id: uuid.UUID,
    payload: ProviderAssignmentUpdateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderAssignmentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    values = payload.model_dump(exclude_none=True)
    row = ProviderManagementService(db).update_assignment(
        tenant_id=auth.tenant_id,
        assignment_id=assignment_id,
        actor_user_id=auth.user_id,
        values=values,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to update provider assignment.",
        context={"tenant_id": str(auth.tenant_id), "assignment_id": str(assignment_id)},
    )
    return _assignment_response(row)


@router.delete(
    "/assignments/{assignment_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def delete_assignment(
    assignment_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    deleted = ProviderManagementService(db).delete_assignment(
        tenant_id=auth.tenant_id,
        assignment_id=assignment_id,
        actor_user_id=auth.user_id,
    )
    if not deleted:
        raise ApiError(
            code="PROVIDER_ASSIGNMENT_INVALID",
            message="Provider assignment not found.",
            status_code=404,
        )
    _commit_or_rollback(
        db=db,
        message="Failed to delete provider assignment.",
        context={"tenant_id": str(auth.tenant_id), "assignment_id": str(assignment_id)},
    )
    return Response(status_code=204)
