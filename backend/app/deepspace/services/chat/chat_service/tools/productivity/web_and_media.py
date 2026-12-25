"""Tool handlers for web_search, url_read, image_read, and ask_user."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.deepspace.services.chat.chat_service.tools.productivity import (
        ChatToolsProductivityMixin,
    )

from app.deepspace.services.chat.chat_service.constants import (
    Any,
    AuthContext,
    DeepSpaceMCPTool,
    ProviderRequestError,
    asyncio,
    read_image,
    read_url_with_browser_fallback,
    urlparse,
    uuid,
)
from app.deepspace.services.chat.chat_service.helpers import normalize_ask_user_payload


async def handle_web_and_media_tool(
    self: ChatToolsProductivityMixin,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    auth: AuthContext,
    conversation_id: uuid.UUID,
    web_provider: Any | None,
    web_candidate: Any | None,
    request: Any | None,
    mcp_binding: DeepSpaceMCPTool | None = None,
    mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
    mcp_approval_granted: bool = False,
    assistant_message_id: uuid.UUID | None = None,
    ignore_existing_tasks: bool = False,
    user_prompt: str | None = None,
    native_tool_names: set[str] | None = None,
) -> dict[str, Any] | None:
    if tool_name == "web_search":
        if web_provider is None or web_candidate is None:
            raise ValueError("No web search provider is configured.")
        _response, payload = await self._run_web_search(
            provider=web_provider,
            candidate=web_candidate,
            arguments=arguments,
            auth=auth,
            request=request,
        )
        return payload
    if tool_name == "url_read":
        requested_domains = arguments.get("allowed_domains")
        configured_domains = getattr(self.settings, "deepspace_url_allowed_domains", [])
        allowed_domains = (
            requested_domains
            if isinstance(requested_domains, list) and requested_domains
            else configured_domains
        )
        requested_url = str(arguments.get("url") or "").strip()
        try:
            url_result = await asyncio.to_thread(
                read_url_with_browser_fallback,
                requested_url,
                settings=self.settings,
                timeout_seconds=min(
                    30,
                    int(getattr(self.settings, "deepspace_url_read_timeout_seconds", 15)),
                ),
                max_bytes=int(getattr(self.settings, "deepspace_url_read_max_bytes", 2_000_000)),
                allowed_domains=allowed_domains,
            )
        except ProviderRequestError as exc:
            # A public site may reject server-side or automated access even
            # after the static reader and isolated browser have tried. Keep
            # this a structured research result so the model can use the
            # preceding search snippets or choose another source instead of
            # repeatedly treating an external 403 as a runtime crash.
            retrieval_status = "blocked" if exc.status_code in {400, 401, 403} else "unavailable"
            return {
                "url": requested_url,
                "title": None,
                "content_type": None,
                "text": "",
                "truncated": False,
                "links": [],
                "retrieval_status": retrieval_status,
                "message": (
                    "The public page could not be fetched by the safe static reader or "
                    "isolated browser. Use the preceding web_search snippet or another "
                    "public source; do not claim this page was opened."
                ),
                "error_category": "source_unavailable",
                "citations": [
                    {
                        "title": (
                            "Blocked source"
                            if retrieval_status == "blocked"
                            else "Unavailable source"
                        ),
                        "url": requested_url,
                        "snippet": (
                            "Page was not read; the source blocked automated access."
                            if retrieval_status == "blocked"
                            else "Page was not read; the source was unavailable."
                        ),
                        "source": "url_read",
                        "retrieval_status": retrieval_status,
                    }
                ],
            }
        max_model_chars = int(getattr(self.settings, "deepspace_url_read_max_chars", 48_000))
        model_text = url_result.text[:max_model_chars]
        was_model_truncated = len(url_result.text) > max_model_chars
        if was_model_truncated:
            model_text = model_text.rstrip() + "\n[Source text truncated to protect model context.]"
        return {
            "url": url_result.url,
            "title": url_result.title,
            "content_type": url_result.content_type,
            "text": model_text,
            "truncated": url_result.truncated or was_model_truncated,
            "links": url_result.links,
            "image_urls": url_result.image_urls or [],
            "citations": [
                {
                    "title": url_result.title or url_result.url,
                    "url": url_result.url,
                    "snippet": model_text[:800],
                    "source": "url_read",
                    "retrieval_method": url_result.retrieval_method,
                    "retrieval_status": "read_full",
                }
            ],
            "retrieval_method": url_result.retrieval_method,
        }
    if tool_name == "image_read":
        requested_domains = arguments.get("allowed_domains")
        configured_domains = getattr(self.settings, "deepspace_url_allowed_domains", [])
        allowed_domains = (
            requested_domains
            if isinstance(requested_domains, list) and requested_domains
            else configured_domains
        )
        requested_url = str(arguments.get("url") or "").strip()
        parsed_path = urlparse(requested_url).path.casefold()
        # Models occasionally send a CSV, JSON, or text source to the
        # vision reader after a broad web search. Avoid downloading those
        # payloads and return a normal tool result so the model can switch
        # to url_read/sandbox_execute without killing the whole turn.
        if parsed_path.endswith((".csv", ".tsv", ".json", ".txt", ".md", ".html", ".htm")):
            return self._image_read_unavailable(
                requested_url,
                "This URL looks like a document or data file, not an image. Use url_read or sandbox_execute instead.",
                retrieval_status="not_an_image",
            )
        try:
            return await asyncio.to_thread(
                read_image,
                requested_url,
                timeout_seconds=min(
                    30,
                    int(getattr(self.settings, "deepspace_url_read_timeout_seconds", 15)),
                ),
                max_bytes=int(getattr(self.settings, "deepspace_url_read_max_bytes", 2_000_000)),
                allowed_domains=allowed_domains,
            )
        except ProviderRequestError as exc:
            return self._image_read_unavailable(
                requested_url,
                str(exc),
                retrieval_status=("not_an_image" if exc.status_code == 415 else "unavailable"),
            )
    if tool_name == "ask_user":
        return normalize_ask_user_payload(arguments)
    raise ValueError(f"Tool '{tool_name}' is not available in DeepSpace.")
