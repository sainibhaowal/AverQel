"""UniversalMCPConnector extracted from mcp_runtime.py."""

from __future__ import annotations

from app.integrations.services.mcp.mcp_runtime.shared import (
    Any,
    ConnectorService,
    anyio,
    build_health_report,
    build_mcp_runtime,
    logger,
    sync_github,
    sync_gmail,
    sync_google_calendar,
    sync_google_drive,
    sync_notion,
    sync_slack,
    validate_mcp_runtime,
)


class UniversalMCPConnector(ConnectorService):
    """
    Universal MCP-backed connector that routes to specialized sync helpers.
    """

    def sync(self) -> dict[str, Any]:
        config = self.connector.config or {}
        runtime = build_mcp_runtime(config)
        if not runtime:
            return {
                "status": "error",
                "message": "Failed to initialize MCP runtime.",
            }

        # Determine integration slug for routing
        from app.integrations.models.integration import Integration

        integration = self.session.get(Integration, self.connector.integration_id)
        slug = integration.slug if integration else "unknown"

        # Mapping table for MCP sync functions
        sync_map = {
            "google-drive": sync_google_drive,
            "gmail": sync_gmail,
            "google-calendar": sync_google_calendar,
            "github": sync_github,
            "slack": sync_slack,
            "notion": sync_notion,
        }

        sync_fn = sync_map.get(slug)
        if not sync_fn:
            return {
                "status": "error",
                "message": f"MCP sync not implemented for integration: {slug}",
            }

        try:
            return anyio.run(sync_fn, runtime, config)
        except Exception as exc:
            logger.exception("MCP sync failed for %s: %s", slug, exc)
            return {
                "status": "error",
                "message": str(exc),
            }

    def validate_config(self) -> bool:
        runtime = build_mcp_runtime(self.connector.config or {})
        return runtime is not None

    def validate_health(self) -> dict[str, Any]:
        runtime = build_mcp_runtime(self.connector.config or {})
        if not runtime:
            return build_health_report(
                status="degraded",
                healthy=False,
                message="Failed to build MCP runtime",
                error_code="mcp_runtime_init_failed",
            )

        from app.integrations.models.integration import Integration

        integration = self.session.get(Integration, self.connector.integration_id)
        slug = integration.slug if integration else "unknown"

        # Heuristic for expected tools
        tool_map = {
            "google-drive": ["search_files"],
            "gmail": ["search_threads"],
            "google-calendar": ["list_events"],
            "github": ["search"],
            "slack": ["slack_read_channel"],
            "notion": ["fetch"],
        }
        expected_tools = tool_map.get(slug, [])

        try:

            async def _validate() -> dict[str, Any]:
                return await validate_mcp_runtime(
                    runtime,
                    provider=slug,
                    expected_tools=expected_tools,
                )

            return anyio.run(_validate)
        except Exception as exc:
            return build_health_report(
                status="degraded",
                healthy=False,
                message=f"MCP health check failed: {exc}",
                error_code="mcp_health_check_failed",
            )
