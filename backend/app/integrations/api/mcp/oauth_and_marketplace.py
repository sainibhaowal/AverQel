"""MCP API — routes part 3 (10 endpoints)."""

from __future__ import annotations

from typing import Literal

from fastapi import Depends

from app.integrations.api.mcp.shared import (
    CURATED_MCP_CATALOG_SOURCE,
    UTC,
    AuthContext,
    HTTPException,
    MCPCatalogReviewRead,
    MCPCatalogReviewRequest,
    MCPInspectorRead,
    MCPMarketplaceEntryRead,
    MCPMarketplaceFacetsRead,
    MCPMarketplacePageRead,
    MCPOAuthStartResponse,
    MCPRegistryEntry,
    MCPServer,
    MCPServerOAuthService,
    MCPServerRead,
    RedirectResponse,
    Response,
    Session,
    _marketplace_auth_type,
    _marketplace_entry_payload,
    _safe_oauth_setup_error,
    datetime,
    get_auth_context,
    get_db,
    get_settings,
    logger,
    refresh_server_catalog,
    require_permissions,
    router,
    select,
    set_db_tenant_context,
    status,
    urlencode,
    uuid,
)


@router.post("/servers/{server_id}/oauth/start", response_model=MCPOAuthStartResponse)
def start_oauth(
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
    try:
        url = MCPServerOAuthService(session, get_settings()).start(
            server=server, user_id=auth.user_id
        )
    except Exception as exc:
        logger.exception("MCP OAuth start request failed for server %s", server_id)
        raise HTTPException(status_code=400, detail=_safe_oauth_setup_error(exc)) from exc
    return MCPOAuthStartResponse(authorization_url=url)


@router.get("/servers/{server_id}/oauth/callback")
def oauth_callback(server_id: uuid.UUID, code: str, state: str, session: Session = Depends(get_db)):
    service = MCPServerOAuthService(session, get_settings())
    try:
        state_payload = service.verify_state(state)
        if state_payload.get("mcp_server_id") != str(server_id):
            raise ValueError("OAuth state does not belong to this MCP server")
        tenant_id = uuid.UUID(str(state_payload["tenant_id"]))
        set_db_tenant_context(session, tenant_id)
    except Exception as exc:
        logger.exception("MCP OAuth callback failed for server %s", server_id)
        raise HTTPException(status_code=400, detail="MCP OAuth callback failed") from exc
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == tenant_id,
            MCPServer.user_id == uuid.UUID(str(state_payload["user_id"])),
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    try:
        service.finish(server=server, code=code, state=state)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
    origin = (get_settings().averqel_public_origin or "").strip().rstrip("/")
    if origin:
        query = urlencode({"mcp_status": "connected", "server_id": str(server.id)})
        return RedirectResponse(url=f"{origin}/dashboard/mcp?{query}", status_code=303)
    return {"status": "connected", "server_id": str(server.id)}


@router.get("/oauth/callback")
def stable_oauth_callback(code: str, state: str, session: Session = Depends(get_db)):
    """Stable provider callback; server identity comes only from signed state."""
    service = MCPServerOAuthService(session, get_settings())
    try:
        state_payload = service.verify_state(state)
        server_id = uuid.UUID(str(state_payload["mcp_server_id"]))
        tenant_id = uuid.UUID(str(state_payload["tenant_id"]))
        user_id = uuid.UUID(str(state_payload["user_id"]))
        set_db_tenant_context(session, tenant_id)
        server = session.execute(
            select(MCPServer).where(
                MCPServer.id == server_id,
                MCPServer.tenant_id == tenant_id,
                MCPServer.user_id == user_id,
            )
        ).scalar_one_or_none()
        if server is None:
            raise ValueError("MCP server not found")
        service.finish(server=server, code=code, state=state)
    except Exception as exc:
        logger.exception("MCP OAuth callback failed")
        raise HTTPException(status_code=400, detail="MCP OAuth callback failed") from exc
    refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
    origin = (get_settings().averqel_public_origin or "").strip().rstrip("/")
    if origin:
        query = urlencode({"mcp_status": "connected", "server_id": str(server.id)})
        return RedirectResponse(url=f"{origin}/dashboard/mcp?{query}", status_code=303)
    return {"status": "connected", "server_id": str(server.id)}


@router.delete("/servers/{server_id}/oauth", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_oauth(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> Response:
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
    try:
        MCPServerOAuthService(session, get_settings()).disconnect(
            server=server,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="MCP OAuth disconnect failed") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/catalog", response_model=list[MCPMarketplaceEntryRead])
def catalog(session: Session = Depends(get_db), auth: AuthContext = Depends(get_auth_context)):
    """Return the synchronized registry catalog, never a hardcoded vendor list."""
    set_db_tenant_context(session, auth.tenant_id)
    rows = (
        session.execute(
            select(MCPRegistryEntry)
            .where(
                MCPRegistryEntry.remote_url.is_not(None),
                MCPRegistryEntry.trust_status == "approved",
                MCPRegistryEntry.source != CURATED_MCP_CATALOG_SOURCE,
            )
            .order_by(MCPRegistryEntry.display_name)
        )
        .scalars()
        .all()
    )
    return [_marketplace_entry_payload(row) for row in rows]


@router.get("/marketplace/facets", response_model=MCPMarketplaceFacetsRead)
def marketplace_facets(
    session: Session = Depends(get_db), auth: AuthContext = Depends(get_auth_context)
):
    """Return filter values from catalog data, never from a vendor allowlist."""
    set_db_tenant_context(session, auth.tenant_id)
    rows = (
        session.execute(
            select(MCPRegistryEntry).where(
                MCPRegistryEntry.remote_url.is_not(None),
                MCPRegistryEntry.trust_status == "approved",
                MCPRegistryEntry.source != CURATED_MCP_CATALOG_SOURCE,
            )
        )
        .scalars()
        .all()
    )
    categories = sorted(
        {
            str(category)
            for row in rows
            for category in (row.categories or [])
            if str(category).strip()
        }
    )
    transports = sorted({row.transport for row in rows if row.transport})
    auth_types = sorted({_marketplace_auth_type(row) for row in rows})
    trust_statuses = sorted({row.trust_status for row in rows if row.trust_status})
    return MCPMarketplaceFacetsRead(
        categories=categories,
        transports=transports,
        auth_types=auth_types,
        trust_statuses=trust_statuses,
    )


@router.get("/marketplace/{entry_id}", response_model=MCPMarketplaceEntryRead)
def marketplace_detail(
    entry_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    entry = session.execute(
        select(MCPRegistryEntry).where(
            MCPRegistryEntry.id == entry_id,
            MCPRegistryEntry.remote_url.is_not(None),
            MCPRegistryEntry.trust_status == "approved",
            MCPRegistryEntry.source != CURATED_MCP_CATALOG_SOURCE,
        )
    ).scalar_one_or_none()
    if entry is None:
        raise HTTPException(status_code=404, detail="MCP marketplace entry not found")
    return _marketplace_entry_payload(entry)


@router.get("/marketplace", response_model=MCPMarketplacePageRead)
def marketplace(
    q: str | None = None,
    category: str | None = None,
    transport: str | None = None,
    official: bool | None = None,
    verified: bool | None = None,
    auth_type: str | None = None,
    trust_status: str | None = None,
    sort: Literal["default", "popular", "trending", "new", "alphabetical"] = "default",
    page: int = 1,
    page_size: int = 24,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    page, page_size = max(1, page), min(100, max(1, page_size))
    # Public users see only records approved by AverQel. Registry intake rows
    # remain internal until source, ownership, endpoint, and auth are checked.
    query = select(MCPRegistryEntry).where(
        MCPRegistryEntry.remote_url.is_not(None),
        MCPRegistryEntry.trust_status == "approved",
        MCPRegistryEntry.source != CURATED_MCP_CATALOG_SOURCE,
    )
    if q:
        query = query.where(
            MCPRegistryEntry.display_name.ilike(f"%{q}%")
            | MCPRegistryEntry.description.ilike(f"%{q}%")
        )
    if transport:
        query = query.where(MCPRegistryEntry.transport == transport)
    if official is not None:
        query = query.where(MCPRegistryEntry.official.is_(official))
    if verified is not None:
        query = query.where(MCPRegistryEntry.verified.is_(verified))
    rows = session.execute(query.order_by(MCPRegistryEntry.display_name)).scalars().all()
    if category:
        rows = [
            r for r in rows if category.lower() in [str(x).lower() for x in (r.categories or [])]
        ]
    if auth_type:
        rows = [r for r in rows if _marketplace_auth_type(r) == auth_type]
    if trust_status:
        rows = [r for r in rows if r.trust_status == trust_status]
    if sort == "alphabetical":
        rows.sort(key=lambda row: row.display_name.casefold())
    elif sort == "popular":
        rows.sort(
            key=lambda row: (
                row.popularity_rank is None,
                row.popularity_rank or 1_000_000,
                row.display_name.casefold(),
            )
        )
    elif sort in {"trending", "new"}:
        rows.sort(key=lambda row: (row.last_seen_at is None, row.last_seen_at), reverse=True)
    else:
        rows.sort(
            key=lambda row: (
                row.popularity_rank is None,
                row.popularity_rank or 1_000_000,
                row.display_name.casefold(),
            )
        )
    total = len(rows)
    rows = rows[(page - 1) * page_size : page * page_size]
    return MCPMarketplacePageRead(
        items=[_marketplace_entry_payload(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.post(
    "/catalog/{entry_id}/review",
    response_model=MCPCatalogReviewRead,
    dependencies=[Depends(require_permissions("mcp:catalog:manage"))],
)
def review_catalog_entry(
    entry_id: uuid.UUID,
    payload: MCPCatalogReviewRequest,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Approve only after AverQel has verified the vendor and endpoint."""
    set_db_tenant_context(session, auth.tenant_id)
    entry = session.get(MCPRegistryEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="MCP catalog entry not found")
    entry.trust_status = payload.status
    entry.verification_source = payload.verification_source
    entry.popularity_rank = payload.popularity_rank
    entry.verified_at = datetime.now(UTC) if payload.status == "approved" else None
    session.commit()
    return MCPCatalogReviewRead(
        id=entry.id,
        trust_status=entry.trust_status,
        verification_source=entry.verification_source,
    )


@router.get("/servers/{server_id}/inspector", response_model=MCPInspectorRead)
def inspector(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    from collections import Counter

    from app.integrations.models.mcp_server import MCPEvent, MCPOAuthToken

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
    events = (
        session.execute(
            select(MCPEvent)
            .where(MCPEvent.server_id == server.id)
            .order_by(MCPEvent.sequence.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    safe_payload_keys = {
        "tool",
        "argument_keys",
        "error_code",
        "content_item_count",
        "content_types",
        "has_structured_content",
        "rendered_length",
        "is_error",
        "has_refresh_token",
        "expires_in",
        "provider",
    }
    event_items = []
    for event in events:
        payload = event.payload if isinstance(event.payload, dict) else {}
        event_items.append(
            {key: payload[key] for key in safe_payload_keys if key in payload}
            | {
                "event_type": event.event_type,
                "sequence": event.sequence,
                "created_at": event.created_at.isoformat(),
            }
        )
    config = server.config if isinstance(server.config, dict) else {}
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    return {
        "server": MCPServerRead.model_validate(server).model_dump(mode="json"),
        "diagnostics": {
            "credential_configured": session.execute(
                select(MCPOAuthToken.id).where(
                    MCPOAuthToken.server_id == server.id,
                    MCPOAuthToken.tenant_id == auth.tenant_id,
                    MCPOAuthToken.user_id == auth.user_id,
                )
            ).scalar_one_or_none()
            is not None,
            "oauth_configured": str(config.get("oauth_mode") or "none").lower() != "none"
            and session.execute(
                select(MCPOAuthToken.id).where(
                    MCPOAuthToken.server_id == server.id,
                    MCPOAuthToken.tenant_id == auth.tenant_id,
                    MCPOAuthToken.user_id == auth.user_id,
                )
            ).scalar_one_or_none()
            is not None,
            "catalog_counts": {
                key.removeprefix("mcp_").removesuffix("_cache"): len(value)
                for key, value in config.items()
                if key.startswith("mcp_") and key.endswith("_cache") and isinstance(value, list)
            },
            "event_counts": dict(Counter(event.event_type for event in events)),
            "latest_event": event_items[0] if event_items else None,
            "reconnect_attempts": int(server.reconnect_attempts or 0),
            "last_error": "MCP connection failed" if server.last_error else None,
            "last_catalog_sync_at": config.get("mcp_catalog_last_sync_at"),
            "active_tools": [
                {
                    "name": item.get("name"),
                    "description": item.get("description"),
                    "input_schema": item.get("inputSchema"),
                }
                for item in cached_tools
                if isinstance(item, dict) and item.get("name")
            ],
        },
        "events": event_items,
    }
