"""MCPConnectorRuntime extracted from mcp_runtime.py."""

from __future__ import annotations

from typing import Any

from app.integrations.services.mcp.mcp_runtime.shared import (
    MAX_TOOL_CATALOG_PAGES,
    UTC,
    AsyncIterator,
    Iterable,
    MCPRuntimeError,
    _InMemoryTokenStorage,
    anyio,
    asynccontextmanager,
    build_health_report,
    build_safe_async_client,
    dataclass,
    datetime,
    field,
    hashlib,
    json,
    logger,
    resolve_config_dict,
    resolve_config_value,
)

try:
    from mcp.client.auth.oauth2 import OAuthClientProvider
    from mcp.client.session import ClientSession
    from mcp.client.sse import sse_client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared.auth import (
        OAuthClientInformationFull,
        OAuthClientMetadata,
        OAuthMetadata,
        OAuthToken,
        ProtectedResourceMetadata,
    )

    MCP_SDK_AVAILABLE = True
except Exception:  # noqa: BLE001
    OAuthClientProvider = Any  # type: ignore[assignment,misc]
    ClientSession = Any  # type: ignore[assignment,misc]
    sse_client = None  # type: ignore[assignment]
    streamable_http_client = None  # type: ignore[assignment]
    OAuthClientInformationFull = Any  # type: ignore[assignment,misc]
    OAuthClientMetadata = Any  # type: ignore[assignment,misc]
    OAuthMetadata = Any  # type: ignore[assignment,misc]
    OAuthToken = Any  # type: ignore[assignment,misc]
    ProtectedResourceMetadata = Any  # type: ignore[assignment,misc]
    MCP_SDK_AVAILABLE = False


@dataclass(slots=True)
class MCPConnectorRuntime:
    server_url: str
    client_metadata: OAuthClientMetadata | None
    storage: _InMemoryTokenStorage
    oauth_metadata: OAuthMetadata | None
    resource_metadata: ProtectedResourceMetadata | None
    declared_tools: tuple[str, ...]
    timeout: float = 30.0
    transport: str = "streamable_http"
    fallback_transport: str | None = None
    message_handler: Any | None = None
    notification_handler: Any | None = None
    anonymous: bool = False
    headers: dict[str, str] = field(default_factory=dict)
    token_expiry_time: float | None = None

    @classmethod
    def from_config(
        cls,
        config: dict[str, Any],
        *,
        on_tokens_updated: Any | None = None,
        message_handler: Any | None = None,
        notification_handler: Any | None = None,
    ) -> MCPConnectorRuntime | None:
        if not MCP_SDK_AVAILABLE:
            return None

        auth_mode = str(resolve_config_value(config, "auth_mode") or "").strip().lower()
        if auth_mode != "mcp":
            return None

        bundle = resolve_config_dict(config, "credentials")
        if not bundle:
            return None

        server_url = str(bundle.get("server_url") or config.get("mcp_server_url") or "").strip()
        transport = (
            str(bundle.get("transport") or config.get("mcp_transport") or "streamable_http")
            .strip()
            .lower()
        )
        fallback_transport = (
            str(
                bundle.get("fallback_transport")
                or config.get("mcp_fallback_transport")
                or ("sse" if config.get("mcp_sse_fallback", transport == "streamable_http") else "")
            )
            .strip()
            .lower()
            or None
        )
        if transport not in {"streamable_http", "sse"}:
            raise MCPRuntimeError(f"Unsupported MCP transport: {transport}")
        if fallback_transport == transport:
            fallback_transport = None
        if fallback_transport not in {None, "sse", "streamable_http"}:
            raise MCPRuntimeError(f"Unsupported MCP fallback transport: {fallback_transport}")
        if not server_url:
            return None

        anonymous = (
            str(bundle.get("oauth_mode") or config.get("oauth_mode") or "").lower() == "none"
        )
        client_info = None
        tokens = None
        client_metadata = None
        client_info_data = bundle.get("client_info")
        if anonymous:
            client_metadata = None
        elif not isinstance(client_info_data, dict):
            return None
        else:
            try:
                client_info = OAuthClientInformationFull.model_validate(client_info_data)
            except Exception as exc:  # noqa: BLE001
                raise MCPRuntimeError(f"Invalid MCP client info bundle: {exc}") from exc
            tokens = cls._tokens_from_bundle(bundle)
            if tokens is None:
                return None
            client_metadata = cls._client_metadata_from_client_info(client_info)
        oauth_metadata = cls._metadata_from_bundle(bundle.get("oauth_metadata"), OAuthMetadata)
        resource_metadata = cls._metadata_from_bundle(
            bundle.get("resource_metadata"), ProtectedResourceMetadata
        )
        declared_tools = tuple(
            str(tool).strip()
            for tool in (bundle.get("mcp_tools") or config.get("mcp_tools") or [])
            if str(tool).strip()
        )
        api_key = str(bundle.get("api_key") or "").strip()
        api_key_header = str(bundle.get("api_key_header") or "").strip()
        headers = {api_key_header: api_key} if api_key and api_key_header else {}
        extra_headers = bundle.get("headers")
        if isinstance(extra_headers, dict):
            headers.update(
                {
                    str(key): str(value)
                    for key, value in extra_headers.items()
                    if isinstance(key, str) and isinstance(value, str) and key.strip()
                }
            )
        token_expiry_time = cls._token_expiry_time_from_bundle(bundle)

        return cls(
            server_url=server_url,
            client_metadata=client_metadata,
            storage=_InMemoryTokenStorage(
                tokens=tokens,
                client_info=client_info,
                on_tokens_updated=on_tokens_updated,
            ),
            oauth_metadata=oauth_metadata,
            resource_metadata=resource_metadata,
            declared_tools=declared_tools,
            transport=transport,
            fallback_transport=fallback_transport,
            message_handler=message_handler,
            notification_handler=notification_handler,
            anonymous=anonymous,
            headers=headers,
            token_expiry_time=token_expiry_time,
        )

    @staticmethod
    def _token_expiry_time_from_bundle(bundle: dict[str, Any]) -> float | None:
        """Return the persisted OAuth expiry as a Unix timestamp, if available.

        The MCP SDK only calculates expiry when it receives a token during the
        current process. Worker runtimes load an already-issued encrypted token,
        so they must restore that timestamp to refresh an expired token before
        making a remote request.
        """
        raw_expiry = bundle.get("token_expires_at")
        if raw_expiry is None:
            return None
        try:
            if isinstance(raw_expiry, datetime):
                expires_at = raw_expiry
            else:
                expires_at = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            return expires_at.timestamp()
        except (TypeError, ValueError):
            logger.warning("Ignoring invalid persisted MCP OAuth token expiry")
            return None

    @staticmethod
    def _client_metadata_from_client_info(
        client_info: OAuthClientInformationFull,
    ) -> OAuthClientMetadata:
        payload = client_info.model_dump(mode="json", exclude_none=True)
        for key in (
            "client_id",
            "client_secret",
            "client_id_issued_at",
            "client_secret_expires_at",
        ):
            payload.pop(key, None)
        if not payload.get("token_endpoint_auth_method"):
            payload["token_endpoint_auth_method"] = "none"  # nosec B105
        return OAuthClientMetadata.model_validate(payload)

    @staticmethod
    def _tokens_from_bundle(bundle: dict[str, Any]) -> OAuthToken | None:
        access_token = str(bundle.get("access_token") or bundle.get("token") or "").strip()
        refresh_token = str(bundle.get("refresh_token") or "").strip() or None
        if not access_token and not refresh_token:
            return None
        payload: dict[str, Any] = {
            "access_token": access_token or bundle.get("token") or "",
            "token_type": str(bundle.get("token_type") or "Bearer"),
            "refresh_token": refresh_token,
        }
        if bundle.get("expires_in") is not None:
            payload["expires_in"] = bundle.get("expires_in")
        scope = bundle.get("scope")
        if isinstance(scope, str) and scope.strip():
            payload["scope"] = scope.strip()
        elif isinstance(bundle.get("scopes"), list):
            scopes = [str(item).strip() for item in bundle["scopes"] if str(item).strip()]
            if scopes:
                payload["scope"] = " ".join(scopes)
        return OAuthToken.model_validate(payload)

    @staticmethod
    def _metadata_from_bundle(
        raw: Any,
        model: Any,
    ) -> Any | None:
        if not isinstance(raw, dict):
            return None
        try:
            return model.model_validate(raw)
        except Exception as exc:  # noqa: BLE001
            raise MCPRuntimeError(f"Invalid MCP metadata bundle: {exc}") from exc

    @staticmethod
    def _text_from_content(content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, dict | list):
            try:
                return json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False)
            except Exception:  # noqa: BLE001
                return str(content)
        return str(content).strip()

    @staticmethod
    def _result_content_to_text(result: Any) -> str:
        parts: list[str] = []
        structured = getattr(result, "structuredContent", None)
        if structured is not None:
            text = MCPConnectorRuntime._text_from_content(structured)
            if text:
                parts.append(text)

        for item in getattr(result, "content", []) or []:
            if isinstance(item, dict):
                item_type_raw = item.get("type", "")
            else:
                item_type_raw = getattr(item, "type", "")
            item_type = str(item_type_raw or "").lower()
            if item_type == "text":
                if isinstance(item, dict):
                    text_value: Any = item.get("text")
                else:
                    text_value = getattr(item, "text", None)
                rendered = MCPConnectorRuntime._text_from_content(text_value)
                if rendered:
                    parts.append(rendered)
                continue
            if item_type == "resource":
                resource = getattr(item, "resource", None)
                if resource is None and isinstance(item, dict):
                    resource = item.get("resource")
                resource_payload = MCPConnectorRuntime._dump_json_value(resource)
                rendered = MCPConnectorRuntime._text_from_content(resource_payload)
                if rendered:
                    parts.append(rendered)
                continue

            rendered = MCPConnectorRuntime._text_from_content(item)
            if rendered:
                parts.append(rendered)

        return "\n\n".join(part for part in parts if part.strip()).strip()

    @staticmethod
    def _dump_json_value(value: Any) -> Any:
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            return model_dump(mode="json", exclude_none=True)
        return value

    @staticmethod
    def _extract_records(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            for key in (
                "items",
                "results",
                "messages",
                "threads",
                "files",
                "events",
                "pages",
                "documents",
                "entries",
                "blocks",
            ):
                value = payload.get(key)
                if isinstance(value, list):
                    return [item for item in value if isinstance(item, dict)]
            return [payload]
        return []

    @staticmethod
    def _record_identifier(record: dict[str, Any]) -> str | None:
        for key in (
            "id",
            "file_id",
            "threadId",
            "thread_id",
            "message_id",
            "messageId",
            "page_id",
            "pageId",
            "channel_id",
            "channelId",
            "path",
            "url",
        ):
            value = record.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def _session_client(self) -> OAuthClientProvider | None:
        if not MCP_SDK_AVAILABLE:
            raise MCPRuntimeError("MCP SDK is not installed.")
        if self.anonymous:
            return None
        provider = OAuthClientProvider(
            server_url=self.server_url,
            client_metadata=self.client_metadata,
            storage=self.storage,
            timeout=self.timeout,
        )
        # The SDK's token storage does not retain an absolute expiry timestamp.
        # Restore the trusted database value so a worker refreshes expired
        # OAuth credentials before its first MCP request instead of starting an
        # interactive authorization flow that has no browser callback handler.
        provider.context.token_expiry_time = self.token_expiry_time
        provider.context.oauth_metadata = self.oauth_metadata
        provider.context.protected_resource_metadata = self.resource_metadata
        return provider

    @asynccontextmanager
    async def _session_for_transport(self, transport: str) -> AsyncIterator[ClientSession]:
        if not MCP_SDK_AVAILABLE:
            raise MCPRuntimeError("MCP SDK is not installed.")

        async def _handle_message(message: Any) -> None:
            raw = getattr(getattr(message, "message", message), "root", None)
            raw = raw or getattr(message, "message", message)
            method = getattr(raw, "method", None)
            if self.notification_handler is not None and method:
                result = self.notification_handler(
                    str(method),
                    getattr(raw, "params", None),
                )
                if hasattr(result, "__await__"):
                    await result
            from mcp.client.session import _default_message_handler

            await _default_message_handler(message)

        if transport == "sse":
            auth = self._session_client()

            # MCP SDK versions expose different SSE constructor contracts.
            # Current versions accept an ``httpx_client_factory`` rather than
            # the ``http_client`` object accepted by streamable HTTP. Keep the
            # SSRF-safe client while using the installed SDK's supported hook.
            def _safe_sse_client_factory(
                headers: dict[str, str] | None = None,
                timeout: Any | None = None,
                auth: Any | None = None,
            ) -> Any:
                return build_safe_async_client(
                    headers={**(self.headers or {}), **(headers or {})} or None,
                    timeout=timeout or self.timeout,
                    auth=auth,
                )

            async with sse_client(
                self.server_url,
                headers=self.headers or None,
                timeout=self.timeout,
                auth=auth,
                httpx_client_factory=_safe_sse_client_factory,
            ) as streams:
                read_stream, write_stream = streams
                async with ClientSession(
                    read_stream,
                    write_stream,
                    message_handler=self.message_handler or _handle_message,
                ) as session:
                    await session.initialize()
                    yield session
            return

        auth = self._session_client()
        async with build_safe_async_client(headers=self.headers or None, auth=auth) as http_client:
            async with streamable_http_client(self.server_url, http_client=http_client) as streams:
                read_stream, write_stream, _session_id = streams
                async with ClientSession(
                    read_stream,
                    write_stream,
                    message_handler=self.message_handler or _handle_message,
                ) as session:
                    await session.initialize()
                    yield session

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ClientSession]:
        """Open the configured transport, falling back only on initialization.

        A fallback is never attempted after a session has been yielded. This
        prevents retrying a potentially side-effecting tool call over another
        transport after the primary connection was already usable.
        """
        transports = [self.transport]
        if self.fallback_transport and self.fallback_transport not in transports:
            transports.append(self.fallback_transport)
        last_error: Exception | None = None
        for transport in transports:
            yielded = False
            try:
                async with self._session_for_transport(transport) as session:
                    yielded = True
                    if transport != self.transport:
                        logger.warning(
                            "MCP transport fallback activated: %s -> %s",
                            self.transport,
                            transport,
                        )
                    yield session
                    return
            except Exception as exc:  # noqa: BLE001
                if yielded or transport == transports[-1]:
                    raise
                last_error = exc
                logger.warning(
                    "MCP transport %s failed during initialization; trying %s: %s",
                    transport,
                    transports[transports.index(transport) + 1],
                    exc,
                )
        if last_error is not None:
            raise last_error

    async def list_tools(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            items: list[dict[str, Any]] = []
            cursor = None
            seen_cursors: set[str] = set()
            for _ in range(MAX_TOOL_CATALOG_PAGES):
                result = await session.list_tools(cursor=cursor)
                items.extend(MCPConnectorRuntime._dump_json_value(tool) for tool in result.tools)
                next_cursor = getattr(result, "nextCursor", None)
                if not next_cursor:
                    return items
                cursor_key = str(next_cursor)
                if cursor_key in seen_cursors:
                    raise MCPRuntimeError("MCP server repeated a tool catalog cursor.")
                seen_cursors.add(cursor_key)
                cursor = next_cursor
            raise MCPRuntimeError("MCP tool catalog exceeded the maximum pagination depth.")

    async def list_prompts(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            if not getattr(session, "list_prompts", None):
                return []
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await session.list_prompts(cursor=cursor)
                items.extend(MCPConnectorRuntime._dump_json_value(item) for item in result.prompts)
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def list_resources(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            if not getattr(session, "list_resources", None):
                return []
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await session.list_resources(cursor=cursor)
                items.extend(
                    MCPConnectorRuntime._dump_json_value(item) for item in result.resources
                )
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def list_resource_templates(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            if not getattr(session, "list_resource_templates", None):
                return []
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await session.list_resource_templates(cursor=cursor)
                items.extend(
                    MCPConnectorRuntime._dump_json_value(item) for item in result.resourceTemplates
                )
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        allow_retry: bool = False,
    ) -> Any:
        last_error: Exception | None = None
        attempts = 3 if allow_retry else 1
        for attempt in range(attempts):
            try:
                async with self.session() as session:
                    return await session.call_tool(name, arguments or {})
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt == attempts - 1:
                    break
                await anyio.sleep(0.25 * (2**attempt))
        suffix = " after reconnect attempts" if allow_retry else ""
        raise MCPRuntimeError(f"MCP tool {name} failed{suffix}: {last_error}") from last_error

    async def validate_tools(
        self, *, provider: str, expected_tools: Iterable[str]
    ) -> dict[str, Any]:
        tool_catalog = await self.list_tools()
        available = sorted(
            {
                str(tool.get("name") or "").strip()
                for tool in tool_catalog
                if str(tool.get("name") or "").strip()
            }
        )
        missing = [tool for tool in expected_tools if tool not in available]
        if missing:
            return build_health_report(
                status="degraded",
                healthy=False,
                message=f"MCP server is missing expected tools: {', '.join(missing)}.",
                error_code="missing_tools",
                metadata={
                    "provider": provider,
                    "mcp_server_url": self.server_url,
                    "available_tools": available,
                    "missing_tools": missing,
                },
            )
        return build_health_report(
            status="healthy",
            healthy=True,
            metadata={
                "provider": provider,
                "mcp_server_url": self.server_url,
                "available_tools": available,
            },
        )

    async def snapshot_from_tool_call(
        self,
        *,
        provider: str,
        tool_name: str,
        arguments: dict[str, Any],
        title: str,
        scope_label: str,
        filename: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = await self.call_tool(tool_name, arguments, allow_retry=True)
        if bool(getattr(result, "isError", False)):
            rendered = self._result_content_to_text(result)
            raise MCPRuntimeError(rendered or f"MCP tool call failed: {tool_name}")

        rendered = self._result_content_to_text(result)
        if not rendered:
            return {
                "status": "skipped",
                "message": f"{provider} MCP tool {tool_name} returned no content.",
                "metadata": {
                    "provider": provider,
                    "tool": tool_name,
                    "scope": scope_label,
                    **(metadata or {}),
                },
            }

        markdown_content = (
            f"# {title}\n\n**Scope:** {scope_label}\n**Tool:** {tool_name}\n\n{rendered}"
        )
        content_hash = hashlib.sha256(markdown_content.encode("utf-8")).hexdigest()
        return {
            "status": "success",
            "title": title,
            "payload": markdown_content,
            "filename": filename,
            "hash": content_hash,
            "metadata": {
                "provider": provider,
                "tool": tool_name,
                "scope": scope_label,
                "mcp_server_url": self.server_url,
                **(metadata or {}),
            },
        }
