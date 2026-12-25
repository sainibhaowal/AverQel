# integrations - Data connectors, MCP servers/marketplace and Composio hosted MCP

## Purpose
Two related features: (1) tenant data **connectors** (OAuth/web sources with sync and health
reporting) exposed under `/integrations`, and (2) **MCP** (Model Context Protocol) remote server
connections, OAuth, official catalog/marketplace, per-connection tool policies and Composio-hosted
MCP, exposed under `/mcp`.

## Layout
```
integrations/
  __init__.py       package docstring only
  api/
    integrations.py   router, prefix /integrations (connectors CRUD, sync, OAuth callback, summaries)
    mcp.py            router, prefix /mcp (servers, OAuth, policies, catalog, marketplace, Composio)
  catalog/
    mcp_official_providers.py   data-only, code-reviewed official MCP provider metadata
  models/             integration, connector, connector_secret, mcp_server (several MCP tables),
                      mcp_connection_policy, composio_credential
  repositories/       integrations.py, mcp_events.py
  schemas/            Pydantic schemas
  services/           See services/README.md
    common/           config_utils.py, health_utils.py
    composio/         composio_service.py
    connectors/       connector_service, connector_orchestrator, connector_oauth_service,
                      connector_secret_crypto
    mcp/              mcp_catalog_service, mcp_endpoint_security, mcp_http_client,
                      mcp_oauth_service, mcp_provider_auth, mcp_runtime
    web/              web_connector.py
  workers/            Celery tasks: tasks_connectors, tasks_mcp, tasks_mcp_catalog
```

## Public API / entry points
Registered in `app/main.py` (`from app.integrations.api import integrations, mcp`):
`app.include_router(integrations.router, prefix=settings.api_prefix)` and
`app.include_router(mcp.router, prefix=settings.api_prefix)`.

`/integrations`: `GET ""`, `GET|POST /connectors`, `GET /connectors/summary`,
`POST /connectors/oauth/...` (start), `GET /connectors/oauth/callback`,
`PATCH|DELETE /connectors/{connector_id}`, `POST /connectors/{connector_id}/sync`,
`GET /connectors/{connector_id}/summary` plus further per-connector GET routes (see `api/integrations.py`).

`/mcp`:
- Composio: `GET /composio/status`, `PUT|DELETE /composio/credential`, `GET /composio/toolkits[/{toolkit_slug}]`,
  `POST /composio/oauth/complete` (and a POST at `/composio/...` for authorization start)
- Servers: `GET /servers`, `GET|DELETE /servers/{server_id}`, `POST /servers/{server_id}/refresh`,
  `GET /servers/{server_id}/inspector`, `GET|PUT /servers/{server_id}/policy`,
  `GET /servers/{server_id}/tools`, `PUT /servers/{server_id}/tools/{tool_name}/policy`
- OAuth: `POST /servers/{server_id}/oauth/start`, `GET /servers/{server_id}/oauth/callback`,
  `GET /oauth/callback`, `DELETE /servers/{server_id}/oauth`
- Deepspace scoping: `GET|PUT /deepspaces/{deepspace_id}/connections...`
- Catalog: `GET /catalog`, `GET /marketplace`, `GET /marketplace/facets`, `GET /marketplace/{entry_id}`,
  plus a POST (catalog sync/management) guarded by `mcp:catalog:manage`.

## Data models
Tables: `integrations`, `connectors`, `connector_secrets`, `composio_credentials`, `mcp_servers`,
`mcp_registry_entries`, `mcp_oauth_transactions`, `mcp_events`, `mcp_oauth_tokens`,
`mcp_connection_policies`.

## Background jobs / workers
Celery tasks (registered via `includes` in `app/infra/worker/celery_app.py`):
- `app.integrations.workers.tasks_connectors.sync_all_connectors` - beat `connector-sync-all`, hourly;
  `...run_connector_sync` runs one connector sync. Routed to queue `maintenance`.
- `mcp.refresh_server_catalog` - queue `mcp_catalog`.
- `mcp.refresh_enabled_servers` - beat `mcp-refresh-enabled-servers`, every 2 min (queue `maintenance` via `mcp.*`).
- `mcp.monitor_server_lifecycle` - lifecycle monitor with retries (`tasks_mcp.py`).
- `mcp.sync_official_catalog` - beat `mcp-sync-official-catalog`, daily 03:17 (queue `maintenance`).

## Dependencies
- Imports from: `app.core`, `app.auth`, `app.infra`, `app.system`, `app.deepspace`, `app.documents`,
  `app.ingestion`, `app.automations`, `app.query`, `app.realtime`.
- Imported by: `main.py`, `auth`, `automations`, `deepspace` (e.g. `services/mcp_bridge.py` uses
  `tasks_mcp.refresh_server_catalog`), `documents`, `platform` (celery app), `system`, `workspace`.
- External: `httpx`, `beautifulsoup4` (web connector), `boto3` + `cryptography` (secret crypto), Composio SDK,
  `celery`.
- Settings: `connector_oauth_redirect_uri`, `connector_oauth_frontend_redirect_uri`,
  `connector_{google,github,slack,notion}_oauth_client_{id,secret}`,
  `mcp_{google,github,slack}_oauth_client_{id,secret}`, `mcp_oauth_redirect_uri`,
  `mcp_catalog_max_age_seconds`, `composio_callback_verifier_enabled`, `deepspace_mcp_max_*`.

## Security & tenancy notes
- Endpoints depend on `get_auth_context`; rows carry `tenant_id` (and `user_id` for MCP/connectors);
  repositories filter by tenant; the MCP API sets DB tenant/user context (`set_db_tenant_context`,
  `set_db_user_context`). Catalog management requires `mcp:catalog:manage`.
- Remote MCP endpoints are validated by `mcp_endpoint_security` and fetched through the SSRF-safe
  `mcp_http_client`.
- Connector secrets are encrypted (`connector_secret_crypto.py`, AES-GCM keyring/KMS); the official
  catalog module holds no credentials.

## Tests
`backend/tests/unit/test_mcp_*.py`, `test_composio_service.py`, `test_connector_*.py`,
`test_deepspace_mcp_bridge.py`; `backend/tests/integration/test_mcp_*.py`, `test_composio_*.py`,
`test_connector_*.py`; `backend/tests/security/test_mcp_*.py`, `test_connector_tenant_isolation.py`.

## Related docs
- [../../docs/capabilities/mcp/README.md](../../docs/capabilities/mcp/README.md)
- [../../docs/capabilities/mcp/02-mcp-architecture-and-implementation-map.md](../../docs/capabilities/mcp/02-mcp-architecture-and-implementation-map.md)
- [../../docs/capabilities/mcp/03-composio-hosted-mcp.md](../../docs/capabilities/mcp/03-composio-hosted-mcp.md)
- [../../docs/capabilities/06-mcp-connections.md](../../docs/capabilities/06-mcp-connections.md)
