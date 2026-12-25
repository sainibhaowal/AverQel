# deepspace/services/chat/chat_service/tools - Split ChatToolsMixin package

Split from the 2,268-line `tools.py` module into 5 focused sub-mixins while preserving
`from app.deepspace.services.chat.chat_service.tools import ChatToolsMixin`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Composes `ChatToolsMixin` from all 5 sub-mixins |
| `parsing.py` | 7 | Tool call accumulation, JSON parsing/repair, tool names, and execution batching |
| `lifecycle.py` | 10 | Task lifecycle, implicit web tool, clarification detection, MCP target detection, chart/memory helpers |
| `mcp_web.py` | 9 | MCP binding refresh/approval checks, domain allowlist, web search, citations, browser preflight/continuation |
| `execution.py` | 2 | `_run_tool_call` and `_image_read_unavailable` |
| `productivity/` | 1 | `ChatToolsProductivityMixin` package dispatching to 4 domain handler modules (see `productivity/README.md`) |

See [chat_service/README.md](../README.md).
