"""ChatToolsMixin mcp_web sub-mixin (9 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service._base import ChatServiceMixinBase
from app.deepspace.services.chat.chat_service.constants import (
    UTC,
    Any,
    AuthContext,
    BrowserAutomationService,
    DeepSpaceMCPTool,
    SQLAlchemyError,
    WebSearchRequest,
    WebSearchResponse,
    asyncio,
    browser_available,
    datetime,
    logger,
    re,
    uuid,
)


class ChatToolsMcpWebMixin(ChatServiceMixinBase):
    def _refresh_mcp_binding_after_catalog_change(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        binding: DeepSpaceMCPTool,
        bindings: dict[str, DeepSpaceMCPTool] | None,
    ) -> tuple[DeepSpaceMCPTool | None, str | None]:
        """Rebind one server from its latest cached catalog without remote I/O."""
        refreshed = self.mcp_bridge.refresh_server_bindings(
            auth=auth,
            conversation_id=conversation_id,
            binding=binding,
        )
        if refreshed is None:
            return (
                None,
                "The latest MCP catalog could not be loaded. No action was performed; retry the tool search.",
            )

        target_server_id = binding.server.id
        if bindings is not None:
            for exposed_name, current in list(bindings.items()):
                if current.server.id == target_server_id:
                    bindings.pop(exposed_name, None)
            bindings.update(refreshed)

        current_binding = refreshed.get(binding.exposed_name)
        if current_binding is None:
            return (
                None,
                "This tool was removed or renamed in the latest MCP catalog. No action was performed. "
                "Search the updated catalog and load the current tool schema before trying again.",
            )
        return current_binding, None

    def _refresh_mcp_bindings_for_discovery(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        bindings: dict[str, DeepSpaceMCPTool] | None,
    ) -> dict[str, DeepSpaceMCPTool]:
        """Use the latest persisted catalogs whenever the model searches tools."""
        active_bindings = bindings if bindings is not None else {}
        try:
            latest = self.mcp_bridge.tools_for_conversation(
                auth=auth,
                conversation_id=conversation_id,
            )
        except SQLAlchemyError:
            self.db.rollback()
            logger.exception("MCP tool discovery refresh failed; keeping the last known catalog")
            return active_bindings
        active_bindings.clear()
        active_bindings.update(latest)
        return active_bindings

    @staticmethod
    def _pending_mcp_approval_matches_catalog(
        pending: dict[str, Any],
        binding: DeepSpaceMCPTool | None,
    ) -> bool:
        approved_revision = pending.get("catalog_revision")
        return (
            binding is not None
            and isinstance(approved_revision, int)
            and not isinstance(approved_revision, bool)
            and approved_revision == binding.catalog_revision
        )

    @staticmethod
    def _domain_allowed_by_config(domain: str, configured: object) -> bool:
        if not isinstance(configured, list) or not configured:
            return True
        host = domain.lower().lstrip(".")
        return any(
            isinstance(item, str)
            and (
                host == item.strip().lower().lstrip(".")
                or host.endswith(f".{item.strip().lower().lstrip('.')}")
            )
            for item in configured
        )

    async def _run_web_search(
        self,
        *,
        provider: Any,
        candidate: Any,
        arguments: dict[str, Any],
        auth: AuthContext,
        request: Any | None,
    ) -> tuple[WebSearchResponse, dict[str, Any]]:
        query = str(arguments.get("query") or "").strip()[:512]
        max_results_raw = arguments.get("max_results", 5)
        try:
            max_results = max(1, min(int(max_results_raw), 10))
        except (TypeError, ValueError):
            max_results = 5
        configured_allowed = candidate.metadata.get("allowed_domains")
        requested_domains = arguments.get("domains")
        if isinstance(requested_domains, list) and requested_domains:
            allowed_domains = [
                str(item).strip().lower()
                for item in requested_domains
                if isinstance(item, str)
                and str(item).strip()
                and self._domain_allowed_by_config(str(item), configured_allowed)
            ][:20]
        else:
            allowed_domains = configured_allowed
        metadata: dict[str, Any] = {
            **dict(candidate.metadata),
            "allowed_domains": allowed_domains,
            "time_range": arguments.get("time_range"),
            "current_date": datetime.now(UTC).date().isoformat(),
            "date_policy": "Prefer results published within the requested time range and verify publication dates.",
            "tenant_id": str(auth.tenant_id),
            "user_id": str(auth.user_id),
        }
        if request is not None:
            metadata["rate_limit_request"] = request
        search_request = WebSearchRequest(
            query=query,
            max_results=max_results,
            timeout_seconds=15,
            include_answer=False,
            include_raw_content=False,
            provider_name=candidate.provider_type,
            metadata=metadata,
        )
        response = await asyncio.to_thread(provider.search, search_request)
        citations = [
            {
                "id": index,
                "title": item.title,
                "url": item.url,
                "snippet": item.content[:800],
                "favicon": item.favicon,
                "published_date": item.published_date,
                "source": item.source,
            }
            for index, item in enumerate(response.results, start=1)
        ]
        return response, {
            "query": response.query,
            "citations": citations,
            "results": citations,
        }

    @staticmethod
    def _append_citations(answer: str, citations: list[dict[str, Any]]) -> str:
        if not citations:
            return answer
        cleaned = re.sub(r"(?m)^```[ \t]*\n+```[ \t]*$", "```", answer.rstrip())
        cleaned = re.sub(r"(?m)\n+``[ \t]*$", "", cleaned)
        fence_count = len(re.findall(r"(?m)^```", cleaned))
        if fence_count % 2 == 1:
            cleaned = cleaned.rstrip() + "\n```"
        lines = ["", "### Sources"]
        for item in citations[:8]:
            title = str(item.get("title") or "Source").replace("[", "(").replace("]", ")")
            url = str(item.get("url") or "").strip()
            if url.startswith(("http://", "https://")):
                status = str(item.get("retrieval_status") or "")
                note = {
                    "read_full": " — read in full",
                    "search_snippet_only": " — search snippet only",
                    "blocked": " — blocked; not read",
                    "unavailable": " — unavailable; not read",
                }.get(status, "")
                lines.append(f"[R{item.get('id', '?')}] [{title}]({url}){note}")
        return cleaned.rstrip() + "\n" + "\n".join(lines) if len(lines) > 2 else cleaned

    @staticmethod
    def _native_research_summary(stats: dict[str, int]) -> str:
        """Describe completed native research calls without executing anything."""
        parts: list[str] = []
        for key, singular, plural in (
            ("searches", "search", "searches"),
            ("results", "result considered", "results considered"),
            ("pages", "page fetched", "pages fetched"),
            ("blocked_pages", "page blocked", "pages blocked"),
            ("images", "image inspected", "images inspected"),
        ):
            count = stats.get(key, 0)
            if count:
                label = singular if count == 1 else plural
                parts.append(f"{count} {label}")
        if not parts:
            return ""
        return f"> *Native web research · {' · '.join(parts)}*"

    async def _preflight_browser_task(
        self,
        *,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
    ) -> dict[str, Any] | None:
        if not browser_available(self.settings):
            return {
                "status": "error",
                "error": "The isolated browser is not enabled on this deployment.",
                "error_code": "browser_unavailable",
            }
        service = BrowserAutomationService(self.db, self.settings)
        return await service.preflight(
            arguments,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product="deepspace",
            conversation_id=conversation_id,
        )

    async def _continue_browser_approval(
        self,
        *,
        approval_id: str,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        original_arguments: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if not browser_available(self.settings):
            return {
                "status": "error",
                "error": "The isolated browser is not enabled on this deployment.",
                "error_code": "browser_unavailable",
            }
        service = BrowserAutomationService(self.db, self.settings)
        return await service.continue_after_approval(
            approval_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            product="deepspace",
            conversation_id=conversation_id,
            original_arguments=original_arguments,
        )
