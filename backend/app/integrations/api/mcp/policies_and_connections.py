"""MCP API — routes part 2 (10 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.integrations.api.mcp.shared import (
    CURATED_MCP_CATALOG_SOURCE,
    UTC,
    AuthContext,
    HTTPException,
    MCPActionResponse,
    MCPConnectionCreateResponse,
    MCPConnectionOverrideRead,
    MCPConnectionOverrideUpdate,
    MCPConnectionPolicyRead,
    MCPConnectionPolicyUpdate,
    MCPEndpointRejectedError,
    MCPRegistryEntry,
    MCPScopedConnectionListRead,
    MCPServer,
    MCPServerOAuthService,
    MCPToolCatalogRead,
    MCPToolPolicyUpdate,
    MCPToolRead,
    Response,
    Session,
    StorageQuotaService,
    _apply_policy_update,
    _connection_payload,
    _get_policy,
    _marketplace_auth_type,
    _marketplace_connectability,
    _owned_server,
    _publish_mcp_event,
    _safe_oauth_setup_error,
    _scoped_connections,
    _set_scoped_connection,
    _tool_mode,
    _tool_payload,
    datetime,
    get_auth_context,
    get_db,
    get_settings,
    logger,
    refresh_server_catalog,
    router,
    select,
    set_db_tenant_context,
    status,
    uuid,
    validate_remote_endpoint,
)


@router.put("/servers/{server_id}/policy", response_model=MCPConnectionPolicyRead)
def update_server_policy(
    server_id: uuid.UUID,
    payload: MCPConnectionPolicyUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=True)
    _apply_policy_update(policy, payload)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(policy)
    return policy


@router.get("/servers/{server_id}/tools", response_model=MCPToolCatalogRead)
def list_server_tools(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=False)
    config = server.config if isinstance(server.config, dict) else {}
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    tools = [
        _tool_payload(server, str(item["name"]), _tool_mode(policy, str(item["name"])))
        for item in cached_tools
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]
    return MCPToolCatalogRead(
        server_id=server.id,
        catalog_revision=int(server.catalog_revision or 0),
        tools=tools,
    )


@router.put("/servers/{server_id}/tools/{tool_name}/policy", response_model=MCPToolRead)
def update_server_tool_policy(
    server_id: uuid.UUID,
    tool_name: str,
    payload: MCPToolPolicyUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    normalized_tool_name = tool_name.strip()
    if not normalized_tool_name or len(normalized_tool_name) > 240:
        raise HTTPException(status_code=422, detail="Invalid MCP tool name")
    config = server.config if isinstance(server.config, dict) else {}
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    known_tools = {
        str(item.get("name"))
        for item in cached_tools
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    }
    if normalized_tool_name not in known_tools:
        raise HTTPException(
            status_code=404, detail="MCP tool is not present in the current catalog"
        )
    policy = _get_policy(session, server, create=True)
    modes = dict(policy.tool_modes or {})
    modes[normalized_tool_name] = payload.mode
    policy.tool_modes = modes
    policy.updated_at = datetime.now(UTC)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    return _tool_payload(server, normalized_tool_name, payload.mode)


@router.get("/deepspaces/{deepspace_id}/connections", response_model=MCPScopedConnectionListRead)
def list_deepspace_connections(
    deepspace_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _scoped_connections(session, auth, scope="deepspace", scope_id=deepspace_id)


@router.put(
    "/deepspaces/{deepspace_id}/connections/{server_id}",
    response_model=MCPConnectionOverrideRead,
)
def update_deepspace_connection(
    deepspace_id: uuid.UUID,
    server_id: uuid.UUID,
    payload: MCPConnectionOverrideUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _set_scoped_connection(
        session,
        auth,
        scope="deepspace",
        scope_id=deepspace_id,
        server_id=server_id,
        payload=payload,
    )


@router.get(
    "/conversations/{conversation_id}/connections",
    response_model=MCPScopedConnectionListRead,
)
def list_conversation_connections(
    conversation_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _scoped_connections(session, auth, scope="conversation", scope_id=conversation_id)


@router.put(
    "/conversations/{conversation_id}/connections/{server_id}",
    response_model=MCPConnectionOverrideRead,
)
def update_conversation_connection(
    conversation_id: uuid.UUID,
    server_id: uuid.UUID,
    payload: MCPConnectionOverrideUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _set_scoped_connection(
        session,
        auth,
        scope="conversation",
        scope_id=conversation_id,
        server_id=server_id,
        payload=payload,
    )


@router.post(
    "/marketplace/{entry_id}/connect",
    response_model=MCPConnectionCreateResponse,
    status_code=201,
)
def connect_marketplace_entry(
    entry_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Create a tenant connection only from a trusted marketplace entry."""
    set_db_tenant_context(session, auth.tenant_id)
    entry = session.get(MCPRegistryEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="MCP marketplace entry not found")
    if entry.source == CURATED_MCP_CATALOG_SOURCE:
        raise HTTPException(
            status_code=404, detail="This native connector is no longer in Marketplace"
        )
    if entry.trust_status != "approved":
        raise HTTPException(
            status_code=403, detail="Only AverQel-approved MCP entries can be connected"
        )
    if not entry.remote_url:
        raise HTTPException(
            status_code=409, detail="This MCP entry does not publish a remote endpoint"
        )
    connectable, connectability_reason = _marketplace_connectability(entry)
    if not connectable:
        raise HTTPException(
            status_code=409,
            detail=connectability_reason or "This MCP entry is not ready to connect",
        )
    try:
        endpoint = validate_remote_endpoint(entry.remote_url)
    except MCPEndpointRejectedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    auth_type = _marketplace_auth_type(entry)
    if auth_type not in {"anonymous", "oauth"}:
        raise HTTPException(
            status_code=409,
            detail="This Google Workspace MCP entry is not ready for a supported connection",
        )
    oauth_mode = "mcp_oauth" if auth_type == "oauth" else "none"
    config = {
        "server_url": endpoint,
        "oauth_mode": oauth_mode,
        "auth_type": auth_type,
        "registry_entry_id": str(entry.id),
        "provider_slug": entry.provider_slug,
        "vendor_slug": entry.provider_slug,
        "source": entry.source,
        "categories": entry.categories or [],
    }
    server = MCPServer(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        registry_entry_id=entry.id,
        provider_slug=entry.provider_slug,
        name=entry.display_name,
        transport="streamable_http",
        config=config,
        account_identity={},
        catalog_revision=0,
        enabled=True,
        status="needs_auth" if auth_type == "oauth" else "disconnected",
    )
    StorageQuotaService(session).ensure_capacity(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        additional_bytes=StorageQuotaService.estimate_bytes(
            server.name,
            server.transport,
            server.config,
            server.account_identity,
        ),
    )
    session.add(server)
    session.flush()
    _get_policy(session, server, create=True)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(server)
    result = MCPConnectionCreateResponse(
        server=_connection_payload(session, server),
    )
    if oauth_mode == "none":
        refresh_server_catalog.delay(str(server.id), str(auth.tenant_id))
    else:
        try:
            result.authorization_url = MCPServerOAuthService(session, get_settings()).start(
                server=server,
                user_id=auth.user_id,
            )
        except Exception as exc:
            logger.exception("MCP OAuth start failed for server %s", server.id)
            server.status = "needs_auth"
            server.last_error = _safe_oauth_setup_error(exc)
            session.commit()
            set_db_tenant_context(session, auth.tenant_id)
            result.setup_required = True
    # OAuth setup writes its transaction and lifecycle event in one or more
    # commits.  ``set_config(..., true)`` is transaction-local, so every
    # commit clears the RLS tenant context.  Rebind it before serializing the
    # response; otherwise the policy query is evaluated with an empty UUID and
    # PostgreSQL returns ``invalid input syntax for type uuid: \"\"``.
    set_db_tenant_context(session, auth.tenant_id)
    result.server = _connection_payload(session, server)
    return result


@router.post("/servers/{server_id}/refresh", response_model=MCPActionResponse)
def refresh_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == auth.tenant_id,
            MCPServer.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    refresh_server_catalog.delay(str(server.id), str(auth.tenant_id))
    _publish_mcp_event(auth, "mcp.catalog.refresh.requested", server.id)
    return MCPActionResponse(status="scheduled", server_id=server.id)


@router.delete("/servers/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def uninstall_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> Response:
    """Disconnect and permanently remove a tenant/user-owned MCP server."""
    set_db_tenant_context(session, auth.tenant_id)
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == auth.tenant_id,
            MCPServer.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    session.delete(server)
    session.commit()
    _publish_mcp_event(auth, "mcp.server.deleted", server_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
