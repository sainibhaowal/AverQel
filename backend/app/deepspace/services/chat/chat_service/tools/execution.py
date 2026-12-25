"""ChatToolsMixin execution sub-mixin (2 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service._base import ChatServiceMixinBase
from app.deepspace.services.chat.chat_service.constants import (
    MCP_CATALOG_CHANGED_REASON,
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
    Any,
    AuthContext,
    DeepSpaceMCPTool,
    MCPToolPolicyDecision,
    asyncio,
    logger,
    time,
    uuid,
)


class ChatToolsExecutionMixin(ChatServiceMixinBase):
    @staticmethod
    def _image_read_unavailable(
        requested_url: str,
        detail: str,
        *,
        retrieval_status: str,
    ) -> dict[str, Any]:
        return {
            "url": requested_url,
            "content_type": None,
            "format": None,
            "width": None,
            "height": None,
            "bytes": 0,
            "retrieval_status": retrieval_status,
            "error_category": "source_unavailable",
            "message": (
                "The requested public image was not inspected. "
                f"{detail} Continue with another verified image URL; do not claim visual details."
            ),
            "citations": [
                {
                    "title": "Image unavailable",
                    "url": requested_url,
                    "snippet": "The URL was not verified as a readable image.",
                    "source": "image_read",
                    "retrieval_status": retrieval_status,
                }
            ],
        }

    async def _run_tool_call(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None,
        web_candidate: Any | None,
        request: Any | None,
        loop_deadline: float,
        run_id: uuid.UUID | None,
        read_semaphore: asyncio.Semaphore,
        write_lock: asyncio.Lock,
        mcp_binding: DeepSpaceMCPTool | None = None,
        mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
        mcp_approval_granted: bool = False,
        assistant_message_id: uuid.UUID | None = None,
        ignore_existing_tasks: bool = False,
        user_prompt: str | None = None,
        native_tool_names: set[str] | None = None,
    ) -> dict[str, Any]:
        decision: Any
        if tool_name in {
            MCP_SEARCH_TOOLS,
            MCP_GET_TOOL_SCHEMA,
            MCP_GET_RESULT,
            "get_tool_result",
        }:
            decision = MCPToolPolicyDecision(
                True,
                mode="always_allow",
                risk_level="read",
                approval_requirement="auto",
                reason="DeepSpace MCP broker metadata operation.",
            )
        else:
            decision = (
                self.mcp_bridge.policy_for_tool(
                    auth=auth,
                    conversation_id=conversation_id,
                    binding=mcp_binding,
                )
                if mcp_binding is not None
                else self.tool_policy.before_tool(tool_name, arguments)
            )
        if (
            mcp_binding is not None
            and not decision.allowed
            and decision.reason == MCP_CATALOG_CHANGED_REASON
            and not mcp_approval_granted
        ):
            mcp_binding, rebind_error = self._refresh_mcp_binding_after_catalog_change(
                auth=auth,
                conversation_id=conversation_id,
                binding=mcp_binding,
                bindings=mcp_bindings,
            )
            if mcp_binding is None:
                return {
                    "success": False,
                    "error": rebind_error or "The MCP tool is no longer available.",
                }
            decision = self.mcp_bridge.policy_for_tool(
                auth=auth,
                conversation_id=conversation_id,
                binding=mcp_binding,
            )
        if not decision.allowed:
            return {
                "success": False,
                "error": decision.reason or "Tool blocked by policy.",
            }
        if mcp_binding is not None and decision.requires_approval and not mcp_approval_granted:
            return {
                "success": False,
                "error": (
                    "The MCP action now requires a fresh approval after its catalog or policy changed. "
                    "No remote action was performed; submit the request again to review it."
                ),
            }

        gate = read_semaphore if getattr(decision, "mode", None) == "read" else write_lock
        async with gate:
            if time.monotonic() >= loop_deadline:
                return {
                    "success": False,
                    "error": "Tool execution stopped by the runtime policy timeout.",
                }
            if run_id is not None and self.runtime.is_cancel_requested(run_id=run_id):
                return {
                    "success": False,
                    "error": "Tool execution cancelled by the user.",
                }
            try:
                payload = await asyncio.wait_for(
                    self._execute_productivity_tool(
                        tool_name=tool_name,
                        arguments=arguments,
                        auth=auth,
                        conversation_id=conversation_id,
                        web_provider=web_provider,
                        web_candidate=web_candidate,
                        request=request,
                        mcp_binding=mcp_binding,
                        mcp_bindings=mcp_bindings,
                        mcp_approval_granted=mcp_approval_granted,
                        assistant_message_id=assistant_message_id,
                        ignore_existing_tasks=ignore_existing_tasks,
                        user_prompt=user_prompt,
                        native_tool_names=native_tool_names,
                    ),
                    timeout=max(5, min(30, loop_deadline - time.monotonic())),
                )
                return {"success": True, "payload": payload}
            except Exception as exc:  # noqa: BLE001
                logger.warning("DeepSpace tool failed: %s", tool_name, exc_info=True)
                # Roll back session state, then let the model inspect this
                # failure result and choose whether a different approach is
                # safe. Never repeat a tool action automatically: it may have
                # performed a side effect before the failure was observed.
                rollback = getattr(self.db, "rollback", None)
                if callable(rollback):
                    try:
                        rollback()
                    except Exception:  # noqa: BLE001
                        logger.warning("DeepSpace tool rollback failed", exc_info=True)
                result: dict[str, Any] = {
                    "success": False,
                    "error": f"{tool_name} failed safely: {exc}",
                    "error_category": "tool",
                }
                if tool_name == "url_read":
                    result["recovery"] = (
                        "The URL could not be read safely. Continue with web_search "
                        "using the URL host/title, or ask the user for another source; "
                        "do not retry the same blocked URL repeatedly."
                    )
                return result
