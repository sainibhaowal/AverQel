# mcp_runtime - MCP runtime package

Split from monolithic `mcp_runtime.py` while preserving `app.integrations.services.mcp.mcp_runtime` exports.

| File | Responsibility |
| --- | --- |
| `__init__.py` | Public re-exports |
| `shared.py` | Helpers, exceptions, `_InMemoryTokenStorage`, `MCPToolPolicyDecision` |
| `catalog.py` | `MCPCatalog` |
| `connector_runtime.py` | `MCPConnectorRuntime` |
| `universal_connector.py` | `UniversalMCPConnector` |
