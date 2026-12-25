"""ChatToolsProductivityMixin package (split from monolithic productivity.py)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service.constants import (
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
    WORKSPACE_TOOL_NAMES,
    Any,
    AuthContext,
    DeepSpaceMCPTool,
    uuid,
)
from app.deepspace.services.chat.chat_service.tools.execution import ChatToolsExecutionMixin
from app.deepspace.services.chat.chat_service.tools.mcp_web import ChatToolsMcpWebMixin
from app.deepspace.services.chat.chat_service.tools.productivity.discovery_and_mcp import (
    handle_discovery_and_mcp,
)
from app.deepspace.services.chat.chat_service.tools.productivity.documents import (
    handle_document_tool,
)
from app.deepspace.services.chat.chat_service.tools.productivity.web_and_media import (
    handle_web_and_media_tool,
)
from app.deepspace.services.chat.chat_service.tools.productivity.workspace_files import (
    handle_workspace_file_tool,
)

_DISCOVERY_AND_MCP_TOOLS = frozenset(
    {
        "discover_tools",
        "get_tool_result",
        MCP_SEARCH_TOOLS,
        MCP_GET_TOOL_SCHEMA,
        MCP_GET_RESULT,
        "browser_task",
        "sandbox_execute",
    }
)
_DOCUMENT_TOOLS = frozenset({"document_read", "document_compare", "document_query"})
_WORKSPACE_FILE_TOOLS = WORKSPACE_TOOL_NAMES | frozenset(
    {"artifact_create", "todo_write", "find", "edit", "delete"}
)
_WEB_AND_MEDIA_TOOLS = frozenset({"web_search", "url_read", "image_read", "ask_user"})


class ChatToolsProductivityMixin(ChatToolsExecutionMixin, ChatToolsMcpWebMixin):
    """Dispatches DeepSpace productivity tools to focused domain handler modules."""

    async def _execute_productivity_tool(
        self,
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
        kwargs: dict[str, Any] = {
            "tool_name": tool_name,
            "arguments": arguments,
            "auth": auth,
            "conversation_id": conversation_id,
            "web_provider": web_provider,
            "web_candidate": web_candidate,
            "request": request,
            "mcp_binding": mcp_binding,
            "mcp_bindings": mcp_bindings,
            "mcp_approval_granted": mcp_approval_granted,
            "assistant_message_id": assistant_message_id,
            "ignore_existing_tasks": ignore_existing_tasks,
            "user_prompt": user_prompt,
            "native_tool_names": native_tool_names,
        }
        if (
            tool_name in _DISCOVERY_AND_MCP_TOOLS
            or (tool_name == "read" and str(arguments.get("target") or "") == "library")
            or (tool_name == "analyze" and arguments.get("operation") == "compare_documents")
        ):
            return await handle_discovery_and_mcp(self, **kwargs)
        if tool_name in _DOCUMENT_TOOLS:
            return await handle_document_tool(self, **kwargs)
        if tool_name in _WORKSPACE_FILE_TOOLS or (
            tool_name in {"read", "write"} and arguments.get("target")
        ):
            return await handle_workspace_file_tool(self, **kwargs)
        if tool_name in _WEB_AND_MEDIA_TOOLS:
            return await handle_web_and_media_tool(self, **kwargs)
        return None


__all__ = ["ChatToolsProductivityMixin"]
