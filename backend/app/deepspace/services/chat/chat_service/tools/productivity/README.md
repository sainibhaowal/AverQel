# deepspace/services/chat/chat_service/tools/productivity

Split from the 1,232-line `productivity.py` module into 4 focused domain handler modules
while preserving `ChatToolsProductivityMixin._execute_productivity_tool`.

| File | Responsibility |
| --- | --- |
| `__init__.py` | `ChatToolsProductivityMixin` dispatcher routing tool names to domain handlers |
| `discovery_and_mcp.py` | `discover_tools`, library `read`, `analyze` (`compare_documents`), `get_tool_result`, MCP proxy tools, `browser_task`, `sandbox_execute` |
| `documents.py` | `document_read`, `document_compare`, `document_query` |
| `workspace_files.py` | `WORKSPACE_TOOL_NAMES`, `artifact_create`, `todo_write`, `read`, `find`, `write`, `edit`, `delete` |
| `web_and_media.py` | `web_search`, `url_read`, `image_read`, `ask_user` |

See [tools/README.md](../README.md).
