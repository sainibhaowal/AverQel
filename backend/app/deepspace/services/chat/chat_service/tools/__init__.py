"""ChatToolsMixin package (split from monolithic tools.py)."""

from app.deepspace.services.chat.chat_service.tools.execution import ChatToolsExecutionMixin
from app.deepspace.services.chat.chat_service.tools.lifecycle import ChatToolsLifecycleMixin
from app.deepspace.services.chat.chat_service.tools.mcp_web import ChatToolsMcpWebMixin
from app.deepspace.services.chat.chat_service.tools.parsing import ChatToolsParsingMixin
from app.deepspace.services.chat.chat_service.tools.productivity import ChatToolsProductivityMixin


class ChatToolsMixin(
    ChatToolsProductivityMixin,
    ChatToolsExecutionMixin,
    ChatToolsLifecycleMixin,
    ChatToolsParsingMixin,
    ChatToolsMcpWebMixin,
):
    """Aggregates all DeepSpace chat tool mixins."""


__all__ = ["ChatToolsMixin"]
