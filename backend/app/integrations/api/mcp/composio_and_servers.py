"""MCP API — routes part 1 (10 endpoints)."""

from __future__ import annotations

from fastapi import Depends, Query

from app.integrations.api.mcp.shared import (
    AuthContext,
    ComposioConfigurationError,
    HTTPException,
    MCPComposioAuthCompleteRead,
    MCPComposioAuthCompleteRequest,
    MCPComposioConnectResponse,
    MCPComposioCredentialWrite,
    MCPComposioStatusRead,
    MCPComposioToolkitDetailRead,
    MCPComposioToolkitPageRead,
    MCPConnectionPolicyRead,
    MCPConnectionRead,
    MCPServer,
    Response,
    Session,
    _composio_error,
    _composio_service,
    _connection_payload,
    _get_policy,
    _owned_server,
    _publish_mcp_event,
    composio_callback_url,
    get_auth_context,
    get_db,
    get_settings,
    is_composio_server,
    logger,
    refresh_server_catalog,
    router,
    select,
    set_db_tenant_context,
    set_db_user_context,
    status,
    uuid,
)


@router.get("/composio/status", response_model=MCPComposioStatusRead)
def composio_status(
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> MCPComposioStatusRead:
    settings = get_settings()
    return MCPComposioStatusRead(
        configured=_composio_service(session).credential_exists(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        ),
        oauth_callback_ready=(
            composio_callback_url(settings.averqel_public_origin, "callback-check") is not None
        ),
    )


@router.put("/composio/credential", response_model=MCPComposioStatusRead)
def save_composio_credential(
    payload: MCPComposioCredentialWrite,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> MCPComposioStatusRead:
    """Validate and save the authenticated user's encrypted Composio project key."""
    settings = get_settings()
    service = _composio_service(session)
    try:
        service.configure_key(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            api_key=payload.api_key.get_secret_value(),
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    session.commit()
    return MCPComposioStatusRead(
        configured=True,
        oauth_callback_ready=(
            composio_callback_url(settings.averqel_public_origin, "callback-check") is not None
        ),
    )


@router.delete("/composio/credential", status_code=status.HTTP_204_NO_CONTENT)
def delete_composio_credential(
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> Response:
    """Remove only the authenticated user's key and hosted Composio sessions."""
    _composio_service(session).remove_key(tenant_id=auth.tenant_id, user_id=auth.user_id)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/composio/toolkits", response_model=MCPComposioToolkitPageRead)
def composio_toolkits(
    q: str | None = Query(default=None, max_length=200),
    category: str | None = Query(default=None, max_length=120),
    cursor: str | None = Query(default=None, max_length=2048),
    limit: int = Query(default=100, ge=1, le=100),
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> MCPComposioToolkitPageRead:
    try:
        result = _composio_service(session).list_toolkits(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            cursor=cursor,
            category=category,
            query=q,
            limit=limit,
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    return MCPComposioToolkitPageRead.model_validate(result)


@router.get("/composio/toolkits/{toolkit_slug}", response_model=MCPComposioToolkitDetailRead)
def composio_toolkit_details(
    toolkit_slug: str,
    cursor: str | None = Query(default=None, max_length=2048),
    limit: int = Query(default=100, ge=1, le=100),
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> MCPComposioToolkitDetailRead:
    try:
        result = _composio_service(session).toolkit_details(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            toolkit_slug=toolkit_slug,
            cursor=cursor,
            limit=limit,
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    return MCPComposioToolkitDetailRead.model_validate(result)


@router.post(
    "/composio/toolkits/{toolkit_slug}/connect",
    response_model=MCPComposioConnectResponse,
    status_code=status.HTTP_201_CREATED,
)
def connect_composio_toolkit(
    toolkit_slug: str,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> MCPComposioConnectResponse:
    settings = get_settings()
    callback_url = composio_callback_url(settings.averqel_public_origin, toolkit_slug)
    try:
        result = _composio_service(session).start_connection(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            toolkit_slug=toolkit_slug,
            callback_url=callback_url,
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    set_db_tenant_context(session, auth.tenant_id)
    set_db_user_context(session, auth.user_id)
    policy_was_missing = _get_policy(session, result.server, create=False) is None
    policy = _get_policy(session, result.server, create=True)
    if policy_was_missing and policy is not None and is_composio_server(result.server):
        # Give connected Composio apps useful actions while keeping every
        # side-effecting call behind DeepSpace's per-call approval card.
        policy.read_only = False
        policy.risk_ceiling = "external_message"
        policy.default_enabled = True
        # Reads may run automatically. The runtime still requires explicit
        # user approval for every write, deletion, and external message.
        policy.default_tool_mode = "always_allow"
        policy.approval_rules = {
            "write": "needs_approval",
            "delete": "needs_approval",
            "external_message": "needs_approval",
        }
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    set_db_user_context(session, auth.user_id)
    server = session.get(MCPServer, result.server.id)
    if server is None:
        raise HTTPException(status_code=500, detail="Composio connection could not be saved.")
    if not result.authorization_required and not result.already_connected:
        try:
            refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
        except Exception:  # noqa: BLE001
            logger.warning("Composio MCP catalog refresh could not be queued for %s", server.id)
    _publish_mcp_event(auth, "mcp.server.connecting", server.id)
    return MCPComposioConnectResponse(
        server=_connection_payload(session, server),
        authorization_url=result.authorization_url,
        already_connected=result.already_connected,
        authorization_required=result.authorization_required,
    )


@router.post("/composio/oauth/complete", response_model=MCPComposioAuthCompleteRead)
def complete_composio_oauth(
    payload: MCPComposioAuthCompleteRequest,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> MCPComposioAuthCompleteRead:
    try:
        server = _composio_service(session).complete_auth(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            toolkit_slug=payload.toolkit_slug,
            connected_account_id=payload.connected_account_id,
            status=payload.status,
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    if server.status == "connecting":
        try:
            refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
        except Exception:  # noqa: BLE001
            logger.warning("Composio MCP catalog refresh could not be queued for %s", server.id)
        _publish_mcp_event(auth, "mcp.server.connecting", server.id)
        return MCPComposioAuthCompleteRead(status="connecting", server_id=server.id)
    return MCPComposioAuthCompleteRead(status="failed", server_id=server.id)


@router.get("/servers", response_model=list[MCPConnectionRead])
def list_servers(session: Session = Depends(get_db), auth: AuthContext = Depends(get_auth_context)):
    set_db_tenant_context(session, auth.tenant_id)
    servers = list(
        session.execute(
            select(MCPServer)
            .where(
                MCPServer.tenant_id == auth.tenant_id,
                MCPServer.user_id == auth.user_id,
            )
            .order_by(MCPServer.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_connection_payload(session, server) for server in servers]


@router.get("/servers/{server_id}", response_model=MCPConnectionRead)
def get_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _connection_payload(session, _owned_server(session, auth, server_id))


@router.get("/servers/{server_id}/policy", response_model=MCPConnectionPolicyRead)
def get_server_policy(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=True)
    session.commit()
    # Tenant context is transaction-local; restore it before refreshing or
    # serializing ORM state after the commit.
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(policy)
    return policy
