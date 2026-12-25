"""ComposioService trigger catalog, webhooks, and tool execution (15 methods)."""

from __future__ import annotations

from app.integrations.services.composio.composio_service._base import ComposioServiceMixinBase
from app.integrations.services.composio.composio_service.constants import (
    COMPOSIO_API_HOST,
    Any,
    ComposioConfigurationError,
    ComposioWebhookSubscription,
    MCPServer,
    _dump,
    _field,
    _schema_property,
    composio_provider_slug,
    composio_user_id,
    hmac,
    logger,
    select,
    set_db_tenant_context,
    set_db_user_context,
    urlsplit,
    uuid,
    validate_remote_endpoint,
)


class TriggersAndToolsMixin(ComposioServiceMixinBase):
    def complete_auth(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        toolkit_slug: str,
        connected_account_id: str,
        status: str,
    ) -> MCPServer:
        """Verify a standard Composio redirect against its owner-scoped pending request."""
        self._validate_slug(toolkit_slug)
        account_id = connected_account_id.strip()
        if not account_id or len(account_id) > 256 or any(ord(char) < 33 for char in account_id):
            raise ComposioConfigurationError("The Composio authorization response is invalid.")
        if status not in {"success", "failed"}:
            raise ComposioConfigurationError("The Composio authorization response is invalid.")
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        server = self.db.execute(
            select(MCPServer)
            .where(
                MCPServer.tenant_id == tenant_id,
                MCPServer.user_id == user_id,
                MCPServer.provider_slug == composio_provider_slug(toolkit_slug),
                MCPServer.status == "needs_auth",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if server is None:
            raise ComposioConfigurationError(
                "No matching Composio app connection was started.", status_code=409
            )
        config = dict(server.config or {})
        if (
            config.get("composio_pending_connected_account_id") != account_id
            or config.get("composio_toolkit_slug") != toolkit_slug
            or not config.get("composio_session_ciphertext")
            or not self._decrypt_session_id(
                config,
                tenant_id=tenant_id,
                user_id=user_id,
                server_id=server.id,
            )
        ):
            raise ComposioConfigurationError(
                "The Composio session does not match this app.", status_code=409
            )

        if status == "failed":
            config.pop("composio_pending_connected_account_id", None)
            server.config = config
            server.status = "disconnected"
            server.enabled = False
            server.last_error = None
            self.db.commit()
            set_db_tenant_context(self.db, tenant_id)
            set_db_user_context(self.db, user_id)
            self.db.refresh(server)
            return server

        expected_composio_user_id = composio_user_id(tenant_id, user_id)
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            account = client.connected_accounts.wait_for_connection(account_id, timeout=5)
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError(
                "Composio could not verify this connection. Return to the same signed-in AverQel account and retry."
            ) from exc
        account_toolkit = _field(account, "toolkit")
        returned_toolkit_slug = str(_field(account_toolkit, "slug", "") or "").strip().lower()
        returned_account_id = str(_field(account, "id", "") or "").strip()
        returned_user_id = str(_field(account, "user_id", "") or "").strip()
        if (
            returned_account_id != account_id
            or returned_toolkit_slug != toolkit_slug
            or str(_field(account, "status", "")).upper() != "ACTIVE"
            or (
                returned_user_id
                and not hmac.compare_digest(returned_user_id, expected_composio_user_id)
            )
        ):
            raise ComposioConfigurationError(
                "The Composio account does not match this AverQel user and app.",
                status_code=409,
            )

        server.account_identity = {"account_id": account_id, "identity_source": "composio"}
        config["composio_connected_account_id"] = account_id
        config.pop("composio_pending_connected_account_id", None)
        server.config = config
        server.status = "connecting"
        server.last_error = None
        self.db.commit()
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        self.db.refresh(server)
        return server

    def mcp_endpoint_config(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, server: MCPServer
    ) -> dict[str, Any]:
        config = server.config if isinstance(server.config, dict) else {}
        toolkit_slug = str(config.get("composio_toolkit_slug") or "").strip().lower()
        if not toolkit_slug or server.provider_slug != composio_provider_slug(toolkit_slug):
            raise ComposioConfigurationError("The Composio MCP session is unavailable.")
        session_id = self._decrypt_session_id(
            config,
            tenant_id=tenant_id,
            user_id=user_id,
            server_id=server.id,
        )
        if not session_id:
            raise ComposioConfigurationError("The Composio MCP session is unavailable.")
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            session = client.use(session_id, mcp=True)
            endpoint = str(session.mcp.url)
            headers = session.mcp.headers
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError(
                "The Composio MCP session could not be loaded."
            ) from exc
        try:
            endpoint = validate_remote_endpoint(endpoint)
        except ValueError as exc:
            raise ComposioConfigurationError("Composio returned an unsafe MCP endpoint.") from exc
        host = (urlsplit(endpoint).hostname or "").lower()
        if host != COMPOSIO_API_HOST:
            raise ComposioConfigurationError("Composio returned an unrecognized MCP endpoint.")
        if not isinstance(headers, dict) or not headers:
            raise ComposioConfigurationError("Composio did not provide MCP session authorization.")
        safe_headers: dict[str, str] = {}
        for key, value in headers.items():
            normalized = str(key).lower()
            if normalized not in {"x-api-key", "x-user-api-key", "x-org-id", "x-project-id"}:
                raise ComposioConfigurationError("Composio returned an unsupported MCP header.")
            if isinstance(value, str) and value:
                safe_headers[normalized] = value
        if not safe_headers:
            raise ComposioConfigurationError("Composio did not provide MCP session authorization.")
        return {
            "auth_mode": "mcp",
            "credentials": {
                "server_url": endpoint,
                "transport": "streamable_http",
                "oauth_mode": "none",
                "headers": safe_headers,
            },
        }

    def list_trigger_types(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        toolkit_slugs: list[str] | None = None,
        toolkit_versions: str | dict[str, str] | None = None,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """List available Composio trigger types for the owner."""
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        parameters: dict[str, Any] = {
            "limit": min(max(limit, 1), 1000),
        }
        if toolkit_slugs:
            parameters["toolkit_slugs"] = toolkit_slugs[:50]
        if toolkit_versions is not None:
            parameters["toolkit_versions"] = toolkit_versions
        if cursor:
            parameters["cursor"] = cursor
        try:
            response = client._client.triggers_types.list(**parameters)
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError(
                "Unable to load the Composio trigger catalog."
            ) from exc
        items = _field(response, "items", [])
        normalized = [self._normalize_trigger_type(item) for item in items if item is not None]
        return {
            "items": normalized,
            "next_cursor": str(_field(response, "next_cursor") or None),
            "current_page": int(_field(response, "current_page", 1) or 1),
            "total_items": int(_field(response, "total_items", len(normalized)) or len(normalized)),
            "total_pages": int(_field(response, "total_pages", 1) or 1),
        }

    def get_trigger_type(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        slug: str,
        toolkit_versions: str | dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Return a single Composio trigger type detail."""
        self._validate_slug(slug)
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            response = client.triggers.get_type(slug)
        except ComposioConfigurationError:
            raise
        except Exception as exc:  # noqa: BLE001
            status_code = getattr(getattr(exc, "response", None), "status_code", None) or getattr(
                exc, "status_code", None
            )
            if isinstance(status_code, int) and status_code in (400, 404):
                raise ComposioConfigurationError(
                    f"Composio trigger type {slug} not found.", status_code=404
                ) from exc
            raise ComposioConfigurationError("Unable to load this Composio trigger type.") from exc
        return self._normalize_trigger_type(response)

    @staticmethod
    def _normalize_trigger_type(item: Any) -> dict[str, Any]:
        raw = _dump(item)
        toolkit = raw.get("toolkit") or {}
        if not isinstance(toolkit, dict):
            toolkit = {}
        config = raw.get("config") or {}
        payload = raw.get("payload") or {}
        if not isinstance(config, dict):
            config = {}
        if not isinstance(payload, dict):
            payload = {}
        return {
            "slug": str(raw.get("slug") or ""),
            "name": str(raw.get("name") or ""),
            "description": str(raw.get("description") or ""),
            "instructions": str(raw.get("instructions") or ""),
            "type": str(raw.get("type") or "webhook"),
            "version": str(raw.get("version") or ""),
            "requires_webhook_endpoint_setup": bool(
                raw.get("requires_webhook_endpoint_setup") or False
            ),
            "config": _schema_property(config),
            "payload": _schema_property(payload),
            "toolkit": {
                "slug": str(toolkit.get("slug") or ""),
                "name": str(toolkit.get("name") or ""),
                "logo": str(toolkit.get("logo") or ""),
            },
        }

    def list_connected_accounts(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        toolkit_slugs: list[str] | None = None,
        statuses: list[str] | None = None,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """List Composio connected accounts for the owner."""
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        parameters: dict[str, Any] = {
            "user_ids": [composio_user_id(tenant_id, user_id)],
            "limit": min(max(limit, 1), 1000),
        }
        if toolkit_slugs:
            parameters["toolkit_slugs"] = toolkit_slugs[:50]
        if statuses:
            parameters["statuses"] = [str(s).upper() for s in statuses[:50]]
        if cursor:
            parameters["cursor"] = cursor
        try:
            response = client._client.connected_accounts.list(**parameters)
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to load Composio connected accounts.") from exc
        items = _field(response, "items", [])
        normalized = [self._normalize_connected_account(item) for item in items if item is not None]
        return {
            "items": normalized,
            "next_cursor": str(_field(response, "next_cursor") or None),
            "current_page": int(_field(response, "current_page", 1) or 1),
            "total_items": int(_field(response, "total_items", len(normalized)) or len(normalized)),
        }

    @staticmethod
    def _normalize_connected_account(item: Any) -> dict[str, Any]:
        raw = _dump(item)
        toolkit = raw.get("toolkit") or {}
        if not isinstance(toolkit, dict):
            toolkit = {}
        auth_config = raw.get("auth_config") or {}
        if not isinstance(auth_config, dict):
            auth_config = {}
        return {
            "connected_account_id": str(raw.get("connected_account_id") or raw.get("id") or ""),
            "toolkit_slug": str(toolkit.get("slug") or ""),
            "toolkit_name": str(toolkit.get("name") or ""),
            "status": str(raw.get("status") or ""),
            "account_id": str(raw.get("account_id") or ""),
            "auth_config_id": str(auth_config.get("id") or ""),
            "auth_scheme": str(auth_config.get("auth_scheme") or ""),
            "created_at": raw.get("created_at"),
            "updated_at": raw.get("updated_at"),
        }

    def create_trigger(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        slug: str,
        trigger_config: dict[str, Any] | None = None,
        connected_account_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a Composio trigger instance for the owner."""
        self._validate_slug(slug)
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            response = client.triggers.create(
                slug=slug,
                user_id=composio_user_id(tenant_id, user_id),
                connected_account_id=connected_account_id,
                trigger_config=trigger_config,
            )
        except ComposioConfigurationError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to register this Composio trigger.") from exc
        return self._normalize_trigger_instance(response)

    def delete_trigger(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        trigger_id: str,
    ) -> dict[str, Any]:
        """Delete a Composio trigger instance for the owner."""
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            response = client.triggers.delete(trigger_id)
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to delete this Composio trigger.") from exc
        return {"trigger_id": trigger_id, "deleted": True, "raw": _dump(response)}

    def list_active_triggers(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> dict[str, Any]:
        """List active Composio trigger instances for the owner."""
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            response = client.triggers.list_active(user_id=composio_user_id(tenant_id, user_id))
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError("Unable to list active Composio triggers.") from exc
        items = _field(response, "items", [])
        normalized = [self._normalize_trigger_instance(item) for item in items if item is not None]
        return {"items": normalized}

    @staticmethod
    def _normalize_trigger_instance(item: Any) -> dict[str, Any]:
        raw = _dump(item)
        return {
            "trigger_id": str(raw.get("trigger_id") or raw.get("id") or ""),
            "slug": str(raw.get("slug") or ""),
            "toolkit_slug": str(raw.get("toolkit_slug") or raw.get("toolkit") or ""),
            "connected_account_id": str(raw.get("connected_account_id") or ""),
            "user_id": str(raw.get("user_id") or ""),
            "status": str(raw.get("status") or "active"),
            "trigger_config": raw.get("trigger_config") or {},
            "created_at": raw.get("created_at"),
            "updated_at": raw.get("updated_at"),
            "deprecated": bool(raw.get("deprecated") or False),
        }

    @staticmethod
    def _webhook_secret_aad(*, tenant_id: uuid.UUID, user_id: uuid.UUID) -> bytes:
        return f"composio:webhook:{tenant_id}:{user_id}".encode()

    def get_webhook_subscription(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> dict[str, Any] | None:
        """Get the owner's Composio webhook subscription including decrypted secret."""
        record = (
            self.db.execute(
                select(ComposioWebhookSubscription).where(
                    ComposioWebhookSubscription.tenant_id == tenant_id,
                    ComposioWebhookSubscription.user_id == user_id,
                )
            )
            .scalars()
            .first()
        )
        if record is None:
            return None
        try:
            secret = self.crypto.decrypt(
                ciphertext=record.secret_ciphertext,
                nonce=record.secret_nonce,
                kid=record.secret_kid,
                aad=self._webhook_secret_aad(tenant_id=tenant_id, user_id=user_id),
            ).decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            logger.error("Composio webhook secret decryption failed")
            raise ComposioConfigurationError(
                "The saved webhook signing secret could not be opened."
            ) from exc
        return {
            "external_subscription_id": record.external_subscription_id,
            "webhook_url": record.webhook_url,
            "secret": secret,
            "enabled_events": record.enabled_events or [],
            "created_at": record.created_at.isoformat() if record.created_at else None,
            "updated_at": record.updated_at.isoformat() if record.updated_at else None,
        }

    def set_webhook_subscription(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        webhook_url: str,
        enabled_events: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create or update the owner's Composio webhook subscription and persist its secret."""
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        try:
            subscription = client.webhooks.subscriptions.set(
                webhook_url=webhook_url,
                enabled_events=enabled_events,
                version="V3",
            )
        except Exception as exc:  # noqa: BLE001
            raise ComposioConfigurationError(
                "Unable to register the Composio webhook subscription."
            ) from exc

        external_id = str(subscription.get("id") or "")
        secret = str(subscription.get("secret") or "")
        if not external_id or not secret:
            raise ComposioConfigurationError(
                "Composio did not return a webhook subscription id or secret."
            )

        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)
        record = (
            self.db.execute(
                select(ComposioWebhookSubscription).where(
                    ComposioWebhookSubscription.tenant_id == tenant_id,
                    ComposioWebhookSubscription.user_id == user_id,
                )
            )
            .scalars()
            .first()
        )
        encrypted = self.crypto.encrypt(
            secret,
            aad=self._webhook_secret_aad(tenant_id=tenant_id, user_id=user_id),
        )
        events = enabled_events or ["composio.trigger.message"]
        if record is None:
            record = ComposioWebhookSubscription(
                tenant_id=tenant_id,
                user_id=user_id,
                external_subscription_id=external_id,
                webhook_url=webhook_url,
                secret_ciphertext=encrypted.ciphertext,
                secret_nonce=encrypted.nonce,
                secret_kid=encrypted.kid,
                enabled_events=events,
            )
            self.db.add(record)
        else:
            record.external_subscription_id = external_id
            record.webhook_url = webhook_url
            record.secret_ciphertext = encrypted.ciphertext
            record.secret_nonce = encrypted.nonce
            record.secret_kid = encrypted.kid
            record.enabled_events = events
        self.db.flush()
        return {
            "external_subscription_id": record.external_subscription_id,
            "webhook_url": record.webhook_url,
            "enabled_events": record.enabled_events,
        }

    def delete_webhook_subscription(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Delete the owner's Composio webhook subscription and clear the stored secret."""
        record = (
            self.db.execute(
                select(ComposioWebhookSubscription).where(
                    ComposioWebhookSubscription.tenant_id == tenant_id,
                    ComposioWebhookSubscription.user_id == user_id,
                )
            )
            .scalars()
            .first()
        )
        external_id = record.external_subscription_id if record is not None else None
        client = self._client(tenant_id=tenant_id, user_id=user_id)
        if external_id:
            try:
                client.webhooks.subscriptions.delete(external_id)
            except Exception as exc:  # noqa: BLE001
                raise ComposioConfigurationError(
                    "Unable to delete the Composio webhook subscription."
                ) from exc
        if record is not None:
            self.db.delete(record)
            self.db.flush()
        return {"deleted": bool(external_id)}
