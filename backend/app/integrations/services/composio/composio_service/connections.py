"""ComposioService OAuth connections, accounts, and sessions (15 methods)."""

from __future__ import annotations

from app.integrations.services.composio.composio_service._base import ComposioServiceMixinBase
from app.integrations.services.composio.composio_service.constants import (
    COMPOSIO_PROVIDER_PREFIX,
    COMPOSIO_TOOL_PAGE_LIMIT,
    COMPOSIO_TOOLKIT_SLUG_PATTERN,
    Any,
    ComposioConfigurationError,
    ComposioConnectionStart,
    ComposioCredential,
    MCPServer,
    _credential_query,
    _dump,
    _field,
    _input_schema,
    _key_validation_error,
    _sdk,
    base64,
    classify_composio_tool,
    composio_provider_slug,
    composio_user_id,
    hmac,
    logger,
    parse_qs,
    select,
    set_db_tenant_context,
    set_db_user_context,
    urlsplit,
    uuid,
)


class ConnectionsMixin(ComposioServiceMixinBase):
    def credential_exists(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        return _credential_query(self.db, tenant_id=tenant_id, user_id=user_id) is not None

    def _api_key(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
        record = _credential_query(self.db, tenant_id=tenant_id, user_id=user_id)
        if record is None:
            raise ComposioConfigurationError("Add your Composio project API key to continue.")
        try:
            plaintext = self.crypto.decrypt(
                ciphertext=record.secret_ciphertext,
                nonce=record.secret_nonce,
                kid=record.secret_kid,
                aad=self._credential_aad(tenant_id=tenant_id, user_id=user_id),
            )
            value = plaintext.decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            logger.error("Composio user credential decryption failed")
            raise ComposioConfigurationError("The saved Composio key could not be opened.") from exc
        if not value:
            raise ComposioConfigurationError("The saved Composio key is empty.")
        return value

    def _client(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> Any:
        return _sdk(self._api_key(tenant_id=tenant_id, user_id=user_id))

    @staticmethod
    def _credential_aad(*, tenant_id: uuid.UUID, user_id: uuid.UUID) -> bytes:
        return f"composio:{tenant_id}:{user_id}".encode()

    @staticmethod
    def _session_aad(*, tenant_id: uuid.UUID, user_id: uuid.UUID, server_id: uuid.UUID) -> bytes:
        return f"composio-session:{tenant_id}:{user_id}:{server_id}".encode()

    def _encrypt_session_id(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        server_id: uuid.UUID,
    ) -> dict[str, str]:
        encrypted = self.crypto.encrypt(
            session_id,
            aad=self._session_aad(
                tenant_id=tenant_id,
                user_id=user_id,
                server_id=server_id,
            ),
        )
        return {
            "composio_session_ciphertext": base64.urlsafe_b64encode(encrypted.ciphertext).decode(
                "ascii"
            ),
            "composio_session_nonce": base64.urlsafe_b64encode(encrypted.nonce).decode("ascii"),
            "composio_session_kid": encrypted.kid,
        }

    def _decrypt_session_id(
        self,
        config: dict[str, Any],
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        server_id: uuid.UUID,
    ) -> str | None:
        ciphertext = config.get("composio_session_ciphertext")
        nonce = config.get("composio_session_nonce")
        kid = config.get("composio_session_kid")
        if not (
            isinstance(ciphertext, str)
            and ciphertext
            and isinstance(nonce, str)
            and nonce
            and isinstance(kid, str)
            and kid
        ):
            return None
        try:
            decrypted = self.crypto.decrypt(
                ciphertext=base64.b64decode(ciphertext, altchars=b"-_", validate=True),
                nonce=base64.b64decode(nonce, altchars=b"-_", validate=True),
                kid=kid,
                aad=self._session_aad(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    server_id=server_id,
                ),
            )
            session_id = decrypted.decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            logger.error("Composio MCP session credential could not be decrypted")
            raise ComposioConfigurationError(
                "The Composio MCP session credential could not be opened. Reconnect this app."
            ) from exc
        return session_id or None

    def configure_key(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, api_key: str) -> None:
        normalized = api_key.strip()
        if (
            len(normalized) < 12
            or len(normalized) > 4096
            or any(ord(char) < 32 for char in normalized)
        ):
            raise ComposioConfigurationError("Enter a valid Composio project API key.")
        if normalized.startswith("uak_"):
            raise ComposioConfigurationError(
                "This is a Composio User API key. AverQel requires a Project API key; copy it from Composio Settings → Project Settings → API Keys."
            )
        try:
            _sdk(normalized)._client.toolkits.list(limit=1, type="native")
        except Exception as exc:  # noqa: BLE001
            # SDK exception bodies can contain provider details; expose only a safe classification.
            raise _key_validation_error(exc) from exc

        existing = _credential_query(self.db, tenant_id=tenant_id, user_id=user_id)
        had_existing = existing is not None
        old_key = None
        if existing is not None:
            try:
                old_key = self.crypto.decrypt(
                    ciphertext=existing.secret_ciphertext,
                    nonce=existing.secret_nonce,
                    kid=existing.secret_kid,
                    aad=self._credential_aad(tenant_id=tenant_id, user_id=user_id),
                ).decode("utf-8")
            except Exception:
                old_key = None

        encrypted = self.crypto.encrypt(
            normalized, aad=self._credential_aad(tenant_id=tenant_id, user_id=user_id)
        )
        if existing is None:
            existing = ComposioCredential(
                tenant_id=tenant_id,
                user_id=user_id,
                secret_ciphertext=encrypted.ciphertext,
                secret_nonce=encrypted.nonce,
                secret_kid=encrypted.kid,
            )
            self.db.add(existing)
        else:
            existing.secret_ciphertext = encrypted.ciphertext
            existing.secret_nonce = encrypted.nonce
            existing.secret_kid = encrypted.kid
        if had_existing and (old_key is None or not hmac.compare_digest(old_key, normalized)):
            self._disable_owner_sessions(tenant_id=tenant_id, user_id=user_id)
        self.db.flush()

    def _disable_owner_sessions(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        servers = (
            self.db.execute(
                select(MCPServer).where(
                    MCPServer.tenant_id == tenant_id,
                    MCPServer.user_id == user_id,
                    MCPServer.provider_slug.like(f"{COMPOSIO_PROVIDER_PREFIX}%"),
                )
            )
            .scalars()
            .all()
        )
        for server in servers:
            config = dict(server.config or {})
            for key in (
                "composio_session_id",
                "composio_session_ciphertext",
                "composio_session_nonce",
                "composio_session_kid",
                "composio_connected_account_id",
                "composio_pending_connected_account_id",
                "mcp_tools_cache",
                "mcp_catalog_tool_count",
                "mcp_catalog_last_sync_at",
            ):
                config.pop(key, None)
            server.config = config
            server.enabled = False
            server.status = "disconnected"
            server.last_error = None

    def remove_key(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        record = _credential_query(self.db, tenant_id=tenant_id, user_id=user_id)
        if record is not None:
            self.db.delete(record)
        self._disable_owner_sessions(tenant_id=tenant_id, user_id=user_id)
        self.db.flush()

    def list_toolkits(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        cursor: str | None,
        category: str | None,
        query: str | None,
        limit: int,
    ) -> dict[str, Any]:
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            # Use the generated resource exposed by the pinned Composio SDK so
            # cursor and total metadata are retained.  The convenience
            # ``toolkits.get(query=...)`` wrapper drops that pagination data.
            parameters: dict[str, Any] = {
                "limit": limit,
                "sort_by": "alphabetically",
                "type": "native",
                "include_deprecated": False,
            }
            if category:
                parameters["category"] = category
            if cursor:
                parameters["cursor"] = cursor
            if query:
                parameters["search"] = query[:200]
            response = client._client.toolkits.list(**parameters)
            items = _field(response, "items", [])
            next_cursor = _field(response, "next_cursor")
            current_page = _field(response, "current_page", 1)
            total_items = _field(response, "total_items", len(items))
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to load the Composio app catalog.") from exc

        normalized = [self._normalize_toolkit(item) for item in items if item is not None]
        return {
            "items": normalized,
            "next_cursor": str(next_cursor) if next_cursor else None,
            "current_page": int(current_page or 1),
            "total_items": int(total_items or len(normalized)),
        }

    @staticmethod
    def _normalize_toolkit(item: Any) -> dict[str, Any]:
        raw = _dump(item)
        meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else _dump(_field(item, "meta"))
        if not isinstance(meta, dict):
            meta = {}
        slug = str(raw.get("slug") or _field(item, "slug") or "")
        categories = meta.get("categories") or []
        normalized_categories: list[str] = []
        for category in categories:
            if isinstance(category, dict):
                name = category.get("name") or category.get("id")
            else:
                name = category
            if isinstance(name, str) and name.strip():
                normalized_categories.append(name.strip())
        schemes = raw.get("auth_schemes") or _field(item, "auth_schemes", []) or []
        normalized_schemes: list[str] = []
        for scheme in schemes:
            if isinstance(scheme, str) and scheme.strip():
                normalized_schemes.append(scheme.strip())
            elif isinstance(scheme, dict):
                name = scheme.get("name") or scheme.get("type") or scheme.get("auth_scheme")
                if isinstance(name, str) and name.strip():
                    normalized_schemes.append(name.strip())
        return {
            "slug": slug,
            "name": str(raw.get("name") or _field(item, "name") or ""),
            "description": str(meta.get("description") or ""),
            # Toolkit metadata can point to app-owned image hosts, and some
            # of those URLs are stale. Use Composio's maintained toolkit logo
            # CDN with the catalog slug instead of exposing arbitrary hosts.
            "logo_url": (
                f"https://logos.composio.dev/api/{slug}"
                if COMPOSIO_TOOLKIT_SLUG_PATTERN.fullmatch(slug)
                else None
            ),
            "app_url": meta.get("app_url") if isinstance(meta.get("app_url"), str) else None,
            "auth_guide_url": (
                raw.get("auth_guide_url") if isinstance(raw.get("auth_guide_url"), str) else None
            ),
            "version": meta.get("version") if isinstance(meta.get("version"), str) else None,
            "created_at": (
                meta.get("created_at") if isinstance(meta.get("created_at"), str) else None
            ),
            "updated_at": (
                meta.get("updated_at") if isinstance(meta.get("updated_at"), str) else None
            ),
            "categories": normalized_categories,
            "tool_count": int(meta.get("tools_count") or 0),
            "auth_schemes": normalized_schemes,
            "no_auth": bool(raw.get("no_auth", False)),
        }

    def toolkit_details(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        toolkit_slug: str,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        self._validate_slug(toolkit_slug)
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            toolkit = client.toolkits.get(toolkit_slug)
            parameters: dict[str, Any] = {
                "toolkit_slug": toolkit_slug,
                "limit": min(max(limit, 1), COMPOSIO_TOOL_PAGE_LIMIT),
                "toolkit_versions": "latest",
                "include_deprecated": False,
            }
            if cursor:
                parameters["cursor"] = cursor
            response = client._client.tools.list(**parameters)
            tools = _field(response, "items", [])
            next_cursor = _field(response, "next_cursor")
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to load this Composio app's tools.") from exc
        item = self._normalize_toolkit(toolkit)
        normalized_tools = []
        for tool in tools:
            raw = _dump(tool)
            name = str(raw.get("slug") or _field(tool, "slug") or "").strip()
            if not name:
                continue
            description = str(raw.get("description") or _field(tool, "description") or "")
            risk = classify_composio_tool(name)
            normalized_tools.append(
                {
                    "name": name,
                    "description": description,
                    "input_schema": _input_schema(
                        raw.get("input_parameters") or _field(tool, "input_parameters")
                    ),
                    "risk_labels": [risk],
                    "version": raw.get("version") or _field(tool, "version"),
                }
            )
        return {
            **item,
            "tools": normalized_tools,
            "tools_loaded": len(normalized_tools),
            "tools_next_cursor": str(next_cursor) if next_cursor else None,
        }

    def start_connection(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        toolkit_slug: str,
        callback_url: str | None,
    ) -> ComposioConnectionStart:
        self._validate_slug(toolkit_slug)
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            details = self._normalize_toolkit(client.toolkits.get(toolkit_slug))
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to load this Composio app.") from exc
        if not details["slug"] or not details["name"]:
            raise ComposioConfigurationError("Composio did not return this app's metadata.")
        authorization_required = not details["no_auth"]
        if authorization_required:
            parsed_callback_url = urlsplit(callback_url or "")
            callback_hostname = (parsed_callback_url.hostname or "").lower()
            callback_port = parsed_callback_url.port
            local_http = parsed_callback_url.scheme == "http" and callback_hostname in {
                "localhost",
                "127.0.0.1",
                "::1",
            }
            callback_toolkits = parse_qs(parsed_callback_url.query).get("toolkit_slug", [])
            if (
                (parsed_callback_url.scheme != "https" and not local_http)
                or not callback_hostname
                or parsed_callback_url.username
                or parsed_callback_url.password
                or callback_port == 0
                or parsed_callback_url.path != "/dashboard/mcp/composio/callback"
                or callback_toolkits != [toolkit_slug]
            ):
                raise ComposioConfigurationError(
                    "Set AverQel's public HTTPS URL before connecting this Composio app."
                )

        provider_slug = composio_provider_slug(toolkit_slug)
        if details["slug"].casefold() != toolkit_slug.casefold():
            raise ComposioConfigurationError("Composio returned a different app than requested.")
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        server = self.db.execute(
            select(MCPServer).where(
                MCPServer.tenant_id == tenant_id,
                MCPServer.user_id == user_id,
                MCPServer.provider_slug == provider_slug,
            )
        ).scalar_one_or_none()
        if server is not None and server.status == "connected" and server.enabled:
            return ComposioConnectionStart(
                server=server, authorization_url=None, already_connected=True
            )

        try:
            saved_session_id = (
                self._decrypt_session_id(
                    server.config if isinstance(server.config, dict) else {},
                    tenant_id=tenant_id,
                    user_id=user_id,
                    server_id=server.id,
                )
                if server is not None
                else None
            )
            if saved_session_id:
                session = client.use(saved_session_id, mcp=True)
            else:
                from composio import SESSION_PRESET_DIRECT_TOOLS

                session = client.sessions.create(
                    user_id=composio_user_id(tenant_id, user_id),
                    toolkits=[toolkit_slug],
                    session_preset=SESSION_PRESET_DIRECT_TOOLS,
                    mcp=True,
                )
            authorization_url = None
            pending_account_id = None
            if authorization_required:
                request = session.authorize(toolkit_slug, callback_url=callback_url)
                authorization_url = str(request.redirect_url)
                pending_account_id = str(_field(request, "id", "") or "").strip()
                if not pending_account_id or len(pending_account_id) > 256:
                    raise ComposioConfigurationError(
                        "Composio did not return a valid connection request."
                    )
                parsed_authorization_url = urlsplit(authorization_url)
                authorization_host = (parsed_authorization_url.hostname or "").lower()
                if (
                    parsed_authorization_url.scheme != "https"
                    or not authorization_host
                    or parsed_authorization_url.username
                    or parsed_authorization_url.password
                    or parsed_authorization_url.port not in (None, 443)
                    or not (
                        authorization_host == "composio.dev"
                        or authorization_host.endswith(".composio.dev")
                    )
                ):
                    raise ComposioConfigurationError(
                        "Composio returned an unsafe authorization link."
                    )
            session_id = str(session.session_id)
        except ComposioConfigurationError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError(
                "Unable to start Composio authorization for this app."
            ) from exc

        if server is None:
            server = MCPServer(
                tenant_id=tenant_id,
                user_id=user_id,
                registry_entry_id=None,
                provider_slug=provider_slug,
                name=details["name"],
                transport="streamable_http",
                config={},
                account_identity={},
                catalog_revision=0,
                enabled=True,
                status="needs_auth",
            )
            self.db.add(server)
            self.db.flush()
        config = dict(server.config or {})
        config.pop("composio_session_id", None)
        config.update(
            self._encrypt_session_id(
                session_id,
                tenant_id=tenant_id,
                user_id=user_id,
                server_id=server.id,
            )
        )
        config.update(
            {
                "composio_toolkit_slug": toolkit_slug,
                "source": "composio",
                "categories": details["categories"],
            }
        )
        if pending_account_id:
            # Bind the redirect to the exact owner-scoped request created above.
            # A callback query value alone is never accepted as proof of ownership.
            config["composio_pending_connected_account_id"] = pending_account_id
        else:
            config.pop("composio_pending_connected_account_id", None)
        server.name = details["name"]
        server.transport = "streamable_http"
        server.enabled = True
        server.status = "needs_auth" if authorization_required else "connecting"
        server.last_error = None
        server.account_identity = {}
        server.config = config
        self.db.commit()
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        self.db.refresh(server)
        return ComposioConnectionStart(
            server=server,
            authorization_url=authorization_url,
            authorization_required=authorization_required,
        )

    @staticmethod
    def _validate_slug(slug: str) -> None:
        if not COMPOSIO_TOOLKIT_SLUG_PATTERN.fullmatch(slug):
            raise ComposioConfigurationError("The Composio app identifier is invalid.")
