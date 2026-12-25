"""Tool handlers for discovery, MCP proxy, browser_task, and sandbox_execute."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.deepspace.services.chat.chat_service.tools.productivity import (
        ChatToolsProductivityMixin,
    )

from app.deepspace.services.chat.chat_service.constants import (
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
    NATIVE_TOOL_REGISTRY,
    Any,
    AuthContext,
    BrowserAutomationService,
    DeepSpaceMCPTool,
    SandboxExecutorError,
    base64,
    browser_available,
    execute_sandbox,
    uuid,
)


async def handle_discovery_and_mcp(
    self: ChatToolsProductivityMixin,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    auth: AuthContext,
    conversation_id: uuid.UUID,
    web_provider: Any | None,
    web_candidate: Any | None,
    request: Any | None,
    mcp_binding: DeepSpaceMCPTool | None = None,
    mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
    mcp_approval_granted: bool = False,
    assistant_message_id: uuid.UUID | None = None,
    ignore_existing_tasks: bool = False,
    user_prompt: str | None = None,
    native_tool_names: set[str] | None = None,
) -> dict[str, Any] | None:
    if tool_name == "discover_tools":
        return self.native_tool_broker.discover(
            query=str(arguments.get("query") or ""),
            registry=NATIVE_TOOL_REGISTRY,
            allowed_names=native_tool_names or set(),
            tool_names=(
                [str(name) for name in arguments.get("tool_names", [])]
                if isinstance(arguments.get("tool_names"), list)
                else None
            ),
        )
    if tool_name == "read" and str(arguments.get("target") or "") == "library":
        operation = str(arguments.get("operation") or "read")
        if operation == "query":
            return await self._execute_productivity_tool(
                tool_name="document_query",
                arguments={
                    key: arguments[key] for key in ("query", "file_id", "limit") if key in arguments
                },
                auth=auth,
                conversation_id=conversation_id,
                web_provider=web_provider,
                web_candidate=web_candidate,
                request=request,
                assistant_message_id=assistant_message_id,
                user_prompt=user_prompt,
            )
        if arguments.get("file_id") or arguments.get("filename"):
            return await self._execute_productivity_tool(
                tool_name="document_read",
                arguments={
                    key: arguments[key]
                    for key in ("file_id", "filename", "max_characters")
                    if key in arguments
                },
                auth=auth,
                conversation_id=conversation_id,
                web_provider=web_provider,
                web_candidate=web_candidate,
                request=request,
                assistant_message_id=assistant_message_id,
                user_prompt=user_prompt,
            )
    if tool_name == "analyze" and arguments.get("operation") == "compare_documents":
        return await self._execute_productivity_tool(
            tool_name="document_compare",
            arguments={
                key: arguments[key]
                for key in (
                    "file_ids",
                    "left_file_id",
                    "right_file_id",
                    "max_characters",
                )
                if key in arguments
            },
            auth=auth,
            conversation_id=conversation_id,
            web_provider=web_provider,
            web_candidate=web_candidate,
            request=request,
            assistant_message_id=assistant_message_id,
            user_prompt=user_prompt,
        )
    if tool_name == "get_tool_result":
        value = self.tool_result_store.get(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            ref=str(arguments.get("result_ref") or ""),
        )
        return (
            value
            if value is not None
            else {
                "status": "error",
                "message": "The native tool result reference is missing or expired.",
            }
        )
    if tool_name == MCP_SEARCH_TOOLS:
        active_bindings = self._refresh_mcp_bindings_for_discovery(
            auth=auth,
            conversation_id=conversation_id,
            bindings=mcp_bindings,
        )
        return self.mcp_broker.search(
            active_bindings,
            str(arguments.get("query") or ""),
            cursor=str(arguments.get("cursor") or "") or None,
        )
    if tool_name == MCP_GET_TOOL_SCHEMA:
        tool_ref = str(arguments.get("tool_ref") or "")
        active_bindings = mcp_bindings or {}
        binding = self.mcp_broker.resolve(active_bindings, tool_ref)
        if binding is not None:
            refreshed, refresh_error = self._refresh_mcp_binding_after_catalog_change(
                auth=auth,
                conversation_id=conversation_id,
                binding=binding,
                bindings=mcp_bindings,
            )
            if refreshed is None:
                return {
                    "status": "error",
                    "message": refresh_error or "The current MCP tool schema could not be loaded.",
                }
        return self.mcp_broker.get_schema(mcp_bindings or {}, tool_ref)
    if tool_name == MCP_GET_RESULT:
        value = self.mcp_result_store.get(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            ref=str(arguments.get("result_ref") or ""),
        )
        return (
            value
            if value is not None
            else {
                "status": "error",
                "message": "The MCP result reference is missing or expired.",
            }
        )
    if mcp_binding is not None:
        result = await self.mcp_bridge.execute(
            auth=auth,
            conversation_id=conversation_id,
            binding=mcp_binding,
            arguments=arguments,
            approval_granted=mcp_approval_granted,
        )
        if result.get("is_error") or result.get("status") == "error":
            raise ValueError(str(result.get("message") or "MCP tool execution failed."))
        bounded_result = self.mcp_broker.bound_result(
            {
                # Use the discovery snapshot; the MCP runtime commits audit
                # data and may expire the ORM server instance.
                "mcp_server": mcp_binding.server_name,
                "mcp_tool": mcp_binding.raw_name,
                **result,
            }
        )
        return bounded_result if isinstance(bounded_result, dict) else {"result": bounded_result}
    if tool_name == "browser_task":
        if not browser_available(self.settings):
            return {
                "status": "error",
                "error": "The isolated browser is not enabled on this deployment.",
                "error_code": "browser_unavailable",
            }
        service = BrowserAutomationService(self.db, self.settings)
        return await service.execute(
            arguments,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product="deepspace",
            conversation_id=conversation_id,
        )
    if tool_name == "sandbox_execute":
        try:
            sandbox_files: list[dict[str, Any]] = []
            requested_file_ids = arguments.get("file_ids")
            if requested_file_ids is not None and not isinstance(requested_file_ids, list):
                raise SandboxExecutorError("file_ids must be an array.")
            for raw_file_id in (requested_file_ids or [])[:5]:
                file = self.task_store.read_workspace_file_for_sandbox(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    file_id=str(raw_file_id),
                    settings=self.settings,
                )
                sandbox_files.append(
                    {
                        "name": file["name"],
                        "content_type": file["content_type"],
                        "data_base64": base64.b64encode(file["payload"]).decode("ascii"),
                        # Existing ingestion/OCR is the authoritative first
                        # pass; Python receives it without re-running OCR.
                        "extracted_text": file["extracted_text"],
                    }
                )
            return await execute_sandbox(
                code=str(arguments.get("code") or ""),
                language=str(arguments.get("language") or ""),
                settings=self.settings,
                input_data=(
                    arguments.get("input") if isinstance(arguments.get("input"), dict) else None
                ),
                timeout_seconds=int(
                    arguments.get("timeout_seconds")
                    or self.settings.deepspace_sandbox_timeout_seconds
                ),
                files=sandbox_files,
            )
        except SandboxExecutorError as exc:
            return {
                "status": "unavailable",
                "execution": "isolated_sandbox",
                "message": str(exc),
            }
    return None
