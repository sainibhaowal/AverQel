# integrations/services - Integration service sub-domains

Index for all service subfolders under `backend/app/integrations/services/`:

| Subfolder | Modules | Responsibility |
| --- | --- | --- |
| `common/` | `config_utils.py`, `health_utils.py` | Shared integration configuration and health-check helpers |
| `composio/` | `composio_service.py` | Composio SDK and webhook integration service |
| `connectors/` | `connector_oauth_service.py`, `connector_orchestrator.py`, `connector_secret_crypto.py`, `connector_service.py` | Connector lifecycle, OAuth, orchestration, and secret encryption |
| `mcp/` | `mcp_catalog_service.py`, `mcp_endpoint_security.py`, `mcp_http_client.py`, `mcp_oauth_service.py`, `mcp_provider_auth.py`, `mcp_runtime.py` | MCP catalog, SSRF/endpoint security, HTTP transport, OAuth, provider auth, and runtime |
| `web/` | (existing) | Web integration services |

See [integrations/README.md](../README.md) for API routes, data models, workers, dependencies,
security notes, and tests.
