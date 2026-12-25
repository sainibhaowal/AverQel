# mcp - MCP API

Split from monolithic `mcp.py` while preserving `from app.integrations.api.mcp import router` and all URLs/tags.

| File | Endpoints | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Imports route modules and re-exports `router` + shared symbols |
| `shared.py` | — | Shared `router`, imports, schemas, helpers |
| `composio_and_servers.py` | 10 | Route group |
| `policies_and_connections.py` | 10 | Route group |
| `oauth_and_marketplace.py` | 10 | Route group |
