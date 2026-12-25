"""Narrow bridge from DeepSpace tool calling to the existing MCP runtime.

This module deliberately owns no OAuth or transport logic. MCP connection
ownership, catalog freshness, policy, and remote execution remain in the MCP
integration service; DeepSpace discovers tools from the user's connected MCP
accounts and forwards approved calls through that service.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import Settings
from app.integrations.models.mcp_connection_policy import MCPConnectionPolicy
from app.integrations.models.mcp_server import MCPServer
from app.integrations.services.composio.composio_service import is_composio_server
from app.integrations.services.mcp.mcp_runtime import (
    MCPToolPolicyDecision,
    evaluate_mcp_tool_policy,
    execute_mcp_server_tool,
    mcp_catalog_is_fresh,
    mcp_server_provider_available,
)

logger = logging.getLogger(__name__)


def _request_catalog_refresh(server: MCPServer, tenant_id: uuid.UUID) -> None:
    """Ask the maintenance worker to refresh a stale MCP catalog.

    Discovery must remain non-blocking: a temporarily slow remote MCP server
    must not prevent ordinary chat from starting.  The current cached catalog
    is still usable for this request while the worker refreshes it.
    """
    try:
        from app.integrations.workers.tasks_mcp import refresh_server_catalog

        refresh_server_catalog.delay(str(server.id), str(tenant_id))
    except Exception:  # noqa: BLE001
        # Queue availability must never make connected tools disappear.
        logger.warning("Unable to schedule MCP catalog refresh for %s", server.id, exc_info=True)


def _safe_function_name(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_") or "tool"
    return normalized[:48]


def normalize_mcp_result_for_agent(result: dict[str, Any]) -> dict[str, Any]:
    """Expose one authoritative representation of a remote MCP result to models.

    MCP servers may return the same payload as structured content and rendered
    text. Keep the structured payload when available, otherwise prefer the
    rendered text and use raw content only as a last resort. The raw runtime
    result remains unchanged for API callers and audit handling.
    """
    if result.get("status") == "error":
        return result

    is_error = bool(result.get("is_error") or result.get("isError"))
    structured = result.get("structuredContent")
    if structured is None:
        structured = result.get("structured_content")
    if structured is not None:
        return {"data": structured, "is_error": is_error}

    rendered_text = result.get("rendered_text")
    if isinstance(rendered_text, str) and rendered_text.strip():
        return {"text": rendered_text.strip(), "is_error": is_error}

    content = result.get("content")
    if content is not None:
        return {"content": content, "is_error": is_error}

    return result


@dataclass(frozen=True, slots=True)
class DeepSpaceMCPTool:
    """One namespaced, conversation-scoped MCP tool binding."""

    exposed_name: str
    server: MCPServer
    raw_name: str
    catalog: dict[str, Any]
    # Capture this while the discovery query is still live.  MCP execution
    # commits its own audit/policy work, which may expire the ORM server
    # instance.  Policy checks must not lazily refresh that instance later.
    catalog_revision: int
    server_name: str


class DeepSpaceMCPBridge:
    """Discover and execute tools from the user's connected MCP accounts."""

    MAX_SERVERS = 50
    # MCP's model-facing surface is a compact search broker, so the private
    # catalogue can stay complete without injecting every schema into prompts.
    MAX_TOOLS_PER_SERVER = 1000

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    @staticmethod
    def _exposed_name(server: MCPServer, raw_name: str) -> str:
        # The short server id prevents collisions between two providers that
        # publish the same tool name while keeping the model-facing name small.
        return f"mcp_{server.id.hex[:10]}_{_safe_function_name(raw_name)}"[:64]

    @classmethod
    def _bindings_for_server(
        cls,
        server: MCPServer,
        cached_tools: object,
    ) -> dict[str, DeepSpaceMCPTool]:
        if not isinstance(cached_tools, list):
            return {}
        server_tools = (
            cached_tools if is_composio_server(server) else cached_tools[: cls.MAX_TOOLS_PER_SERVER]
        )
        bindings: dict[str, DeepSpaceMCPTool] = {}
        for raw_tool in server_tools:
            if not isinstance(raw_tool, dict):
                continue
            raw_name = str(raw_tool.get("name") or "").strip()
            if not raw_name:
                continue
            exposed_name = cls._exposed_name(server, raw_name)
            bindings[exposed_name] = DeepSpaceMCPTool(
                exposed_name=exposed_name,
                server=server,
                raw_name=raw_name,
                catalog=dict(raw_tool),
                catalog_revision=int(server.catalog_revision or 0),
                server_name=str(server.name),
            )
        return bindings

    def tools_for_conversation(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
    ) -> dict[str, DeepSpaceMCPTool]:
        # Lightweight provider/service test doubles do not expose a database
        # execute method; MCP remains simply unavailable in that environment.
        if not callable(getattr(self.db, "execute", None)):
            return {}
        servers = (
            self.db.execute(
                select(MCPServer)
                .join(
                    MCPConnectionPolicy,
                    and_(
                        MCPConnectionPolicy.server_id == MCPServer.id,
                        MCPConnectionPolicy.tenant_id == MCPServer.tenant_id,
                        MCPConnectionPolicy.user_id == MCPServer.user_id,
                    ),
                )
                .where(
                    MCPServer.tenant_id == auth.tenant_id,
                    MCPServer.user_id == auth.user_id,
                    MCPServer.enabled.is_(True),
                    MCPServer.status == "connected",
                    MCPConnectionPolicy.default_enabled.is_(True),
                )
                .order_by(MCPServer.created_at.desc())
                .limit(self.MAX_SERVERS)
            )
            .scalars()
            .all()
        )

        bindings: dict[str, DeepSpaceMCPTool] = {}
        max_age = int(getattr(self.settings, "mcp_catalog_max_age_seconds", 3600))
        for server in servers:
            provider_available, _reason = mcp_server_provider_available(self.db, server)
            if not provider_available:
                continue

            config = server.config if isinstance(server.config, dict) else {}
            cached_tools = config.get("mcp_tools_cache")
            if not isinstance(cached_tools, list):
                continue
            if not mcp_catalog_is_fresh(server, max_age_seconds=max_age):
                # Keep the last known catalog available to DeepSpace while a
                # worker refreshes it.  Previously this branch silently hid a
                # connected Gmail/GitHub/etc. server after the cache aged out.
                # The execution policy still verifies ownership, connection,
                # risk, and approval before every call.
                _request_catalog_refresh(server, auth.tenant_id)

            bindings.update(self._bindings_for_server(server, cached_tools))
        return bindings

    def refresh_server_bindings(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        binding: DeepSpaceMCPTool,
    ) -> dict[str, DeepSpaceMCPTool] | None:
        """Reload one server's current cached tools after a revision mismatch.

        This stays database-local: it does not add remote catalog latency to an
        ordinary call. The caller must still re-run policy and schema validation.
        ``None`` means the refresh could not be read; an empty mapping means the
        server/tool is no longer available to this account.
        """
        del conversation_id  # MCP accounts are user-scoped; policy is rechecked below.
        try:
            server = self.db.execute(
                select(MCPServer)
                .execution_options(populate_existing=True)
                .where(
                    MCPServer.id == binding.server.id,
                    MCPServer.tenant_id == auth.tenant_id,
                    MCPServer.user_id == auth.user_id,
                    MCPServer.enabled.is_(True),
                    MCPServer.status == "connected",
                )
            ).scalar_one_or_none()
            if server is None:
                return {}
            provider_available, _reason = mcp_server_provider_available(self.db, server)
            if not provider_available:
                return {}
            policy = self.db.execute(
                select(MCPConnectionPolicy).where(
                    MCPConnectionPolicy.server_id == server.id,
                    MCPConnectionPolicy.tenant_id == auth.tenant_id,
                    MCPConnectionPolicy.user_id == auth.user_id,
                )
            ).scalar_one_or_none()
            if policy is None or not policy.default_enabled:
                return {}
        except SQLAlchemyError:
            self.db.rollback()
            logger.exception("MCP catalog rebind lookup failed for %s", binding.exposed_name)
            return None

        config = server.config if isinstance(server.config, dict) else {}
        if not mcp_catalog_is_fresh(
            server,
            max_age_seconds=int(getattr(self.settings, "mcp_catalog_max_age_seconds", 3600)),
        ):
            _request_catalog_refresh(server, auth.tenant_id)
        return self._bindings_for_server(server, config.get("mcp_tools_cache"))

    def policy_for_tool(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        binding: DeepSpaceMCPTool,
    ) -> MCPToolPolicyDecision:
        # Always use a fresh, tenant-owned row.  A previous MCP call may have
        # committed on this Session and expired ``binding.server``; touching
        # an expired attribute would issue an implicit refresh in the middle
        # of the stream and can poison the transaction.
        try:
            server = self.db.execute(
                select(MCPServer)
                .execution_options(populate_existing=True)
                .where(
                    MCPServer.id == binding.server.id,
                    MCPServer.tenant_id == auth.tenant_id,
                    MCPServer.user_id == auth.user_id,
                )
            ).scalar_one_or_none()
        except SQLAlchemyError:
            self.db.rollback()
            logger.exception("MCP policy lookup failed for %s", binding.exposed_name)
            return MCPToolPolicyDecision(False, reason="MCP connection database check failed.")
        if server is None:
            return MCPToolPolicyDecision(False, reason="MCP connection is no longer available.")
        return evaluate_mcp_tool_policy(
            db=self.db,
            server=server,
            tool_name=binding.raw_name,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            tool=binding.catalog,
            expected_catalog_revision=binding.catalog_revision,
            # Catalog freshness is handled with stale-while-revalidate during
            # discovery.  Do not reject a connected tool between refreshes.
            max_age_seconds=None,
        )

    async def execute(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        binding: DeepSpaceMCPTool,
        arguments: dict[str, Any],
        approval_granted: bool = False,
    ) -> dict[str, Any]:
        # Do not execute against an expired ORM object after a prior tool
        # commit.  The runtime receives the same tenant/user-owned row that
        # policy evaluation verified.
        server = self.db.execute(
            select(MCPServer)
            .execution_options(populate_existing=True)
            .where(
                MCPServer.id == binding.server.id,
                MCPServer.tenant_id == auth.tenant_id,
                MCPServer.user_id == auth.user_id,
            )
        ).scalar_one_or_none()
        if server is None:
            raise RuntimeError("MCP connection is no longer available.")
        result = await execute_mcp_server_tool(
            db=self.db,
            settings=self.settings,
            server=server,
            tool_name=binding.raw_name,
            arguments=arguments,
            conversation_id=conversation_id,
            approval_granted=approval_granted,
        )
        return normalize_mcp_result_for_agent(result)
