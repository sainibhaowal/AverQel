"""Autonomous read, web, document, and MCP tool execution for Aevora."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import select

from app.auth.dependencies import AuthContext
from app.browser.services.actions import browser_action_summary, public_browser_arguments
from app.browser.services.policy import browser_available
from app.browser.services.service import BrowserAutomationService
from app.core.config import Settings
from app.deepspace.services.research.browser_reader import (
    read_url_with_browser_fallback as _read_public_url,
)
from app.deepspace.services.tools.mcp_bridge import DeepSpaceMCPBridge
from app.documents.models.document_chunk import DocumentChunk
from app.documents.repositories.documents import DocumentsRepository
from app.infra.database.session import (
    SessionLocal,
    managed_db_session,
    set_db_tenant_context,
    set_db_user_context,
)
from app.providers.services.adapters.google_provider import GoogleProvider
from app.providers.services.core.types import WebSearchRequest
from app.providers.services.management.selection_service import ProviderSelectionService
from app.voice.services.aevora_workspace import AevoraWorkspaceService
from app.workspace.agent_tools import (
    WORKSPACE_TOOL_DEFINITIONS,
    WORKSPACE_TOOL_NAMES,
    execute_workspace_tool,
)

_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "web_search",
        "phase": "searching",
        "description": (
            "Search the live web for current facts, news, documentation, prices, or answers."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The web search query."},
                "max_results": {
                    "type": "integer",
                    "description": "Optional results per query (1-8); omit to request up to 8.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_url",
        "phase": "searching",
        "description": (
            "Fetch and read the text content of a public HTTPS web page. Use after web_search "
            "when you need details from a specific result."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The public https:// URL to read.",
                },
            },
            "required": ["url"],
        },
    },
    {
        "name": "web_fetch",
        "phase": "searching",
        "description": (
            "Fetch and extract readable content from a public HTTPS URL, including JavaScript-"
            "rendered pages when the isolated browser reader is enabled."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The public https:// URL to fetch.",
                },
            },
            "required": ["url"],
        },
    },
    {
        "name": "browser_task",
        "phase": "executing",
        "description": (
            "Interact with public websites in AverQel's isolated sandbox browser. Use open with an "
            "HTTPS URL first (the user must approve each site), then observe/click/fill/press/select/"
            "scroll/back/wait using element refs from the latest observation. Fill values are never "
            "shown or stored. Use handoff when a human must take over (CAPTCHA, MFA, payment, or "
            "anything requiring the user), and close when finished."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "open",
                        "observe",
                        "click",
                        "fill",
                        "press",
                        "select",
                        "scroll",
                        "back",
                        "wait",
                        "handoff",
                        "close",
                    ],
                    "description": "Browser action to perform.",
                },
                "url": {
                    "type": "string",
                    "description": "Public HTTPS URL for action=open.",
                },
                "ref": {
                    "type": "string",
                    "description": "Element ref from the latest observation (for example e3).",
                },
                "value": {
                    "type": "string",
                    "description": "Value for fill or select (fill values are never displayed or stored).",
                },
                "key": {
                    "type": "string",
                    "description": "Keyboard key for action=press.",
                },
                "direction": {
                    "type": "string",
                    "enum": ["up", "down", "top", "bottom"],
                    "description": "Scroll direction.",
                },
                "amount": {
                    "type": "integer",
                    "description": "Scroll amount in pixels (50-5000).",
                },
                "seconds": {
                    "type": "number",
                    "description": "Wait seconds (0.2-5).",
                },
                "message": {
                    "type": "string",
                    "description": "Reason for human handoff.",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "list_documents",
        "phase": "searching",
        "description": (
            "List or search the user's uploaded workspace documents (PDFs, notes, files)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional filename or keyword filter.",
                },
            },
        },
    },
    {
        "name": "read_document",
        "phase": "searching",
        "description": "Read extracted text content from one of the user's uploaded documents.",
        "parameters": {
            "type": "object",
            "properties": {
                "document_id": {
                    "type": "string",
                    "description": "UUID of the document returned by list_documents.",
                },
            },
            "required": ["document_id"],
        },
    },
    {
        "name": "mcp_search_tools",
        "phase": "searching",
        "description": (
            "Discover tools on the user's connected MCP servers (e.g. Gmail, GitHub, Calendar, Slack)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Keywords describing the app or action (e.g. 'gmail', 'github', 'send email').",
                },
            },
        },
    },
    {
        "name": "mcp_call_tool",
        "phase": "executing",
        "description": (
            "Execute a connected MCP tool found via mcp_search_tools (for example reading, sending, "
            "or deleting Gmail messages, or checking GitHub)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "tool_name": {
                    "type": "string",
                    "description": "Exact tool_name returned by mcp_search_tools.",
                },
                "arguments_json": {
                    "type": "string",
                    "description": "JSON object string of arguments required by the MCP tool.",
                },
            },
            "required": ["tool_name"],
        },
    },
    {
        "name": "aevora_list_files",
        "phase": "searching",
        "description": "List all folders and files saved inside Aevora's own workspace.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "aevora_read_file",
        "phase": "searching",
        "description": "Read a text/code/CSV/Markdown file from Aevora's own workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": "Relative path inside Aevora workspace (e.g. 'notes.md' or 'reports/q4.csv').",
                },
            },
            "required": ["filename"],
        },
    },
    {
        "name": "aevora_save_file",
        "phase": "coding",
        "description": (
            "Create or overwrite a file or artifact (Markdown, CSV, HTML, Python/JS/TS code, JSON, TXT) "
            "inside Aevora's workspace (nested folders allowed like 'reports/summary.md')."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": "Relative path such as 'summary.md' or 'charts/sales.csv'.",
                },
                "content": {
                    "type": "string",
                    "description": "Full text content to write to the file.",
                },
            },
            "required": ["filename", "content"],
        },
    },
    {
        "name": "aevora_edit_file",
        "phase": "coding",
        "description": "Edit an existing file in Aevora's workspace by replacing an exact target snippet.",
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": "Relative file path inside Aevora workspace.",
                },
                "target": {
                    "type": "string",
                    "description": "Exact existing text to replace.",
                },
                "replacement": {
                    "type": "string",
                    "description": "New text to replace target with.",
                },
            },
            "required": ["filename", "target", "replacement"],
        },
    },
    {
        "name": "aevora_create_folder",
        "phase": "coding",
        "description": "Create a folder inside Aevora's workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Folder path such as 'reports/2026'.",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "aevora_rename_path",
        "phase": "coding",
        "description": "Rename or move a file or folder inside Aevora's workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "src": {"type": "string", "description": "Current relative path."},
                "dst": {"type": "string", "description": "New relative path."},
            },
            "required": ["src", "dst"],
        },
    },
    {
        "name": "aevora_copy_path",
        "phase": "coding",
        "description": "Copy a file or folder inside Aevora's workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "src": {"type": "string", "description": "Source relative path."},
                "dst": {"type": "string", "description": "Destination relative path."},
            },
            "required": ["src", "dst"],
        },
    },
    {
        "name": "aevora_delete_path",
        "phase": "coding",
        "description": "Delete a file or folder inside Aevora's workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to delete."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "aevora_extract_text",
        "phase": "searching",
        "description": "Extract text or run OCR on any PDF, image, Word (.docx), or Excel (.xlsx) file in Aevora's workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": "Relative path in Aevora workspace.",
                },
                "ocr": {
                    "type": "boolean",
                    "description": "Set true to force OCR on images or scanned PDFs.",
                },
            },
            "required": ["filename"],
        },
    },
    {
        "name": "aevora_remember",
        "phase": "thinking",
        "description": "Persist a durable user preference, project detail, or session fact in PostgreSQL memory so Aevora remembers it across reloads and future sessions.",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "description": "Short fact key, e.g. 'preferred_stack'.",
                },
                "value": {"type": "string", "description": "Fact value to remember."},
                "scope": {
                    "type": "string",
                    "description": "Optional scope: 'user' (cross-session) or 'session' (current session only).",
                },
            },
            "required": ["key", "value"],
        },
    },
    *[
        {
            "name": item["function"]["name"],
            "phase": (
                "thinking"
                if item["function"]["name"]
                in {"workspace_briefing", "workspace_memory", "workspace_personas"}
                else "coding"
            ),
            "description": item["function"]["description"],
            "parameters": item["function"]["parameters"],
        }
        for item in WORKSPACE_TOOL_DEFINITIONS
    ],
]


def tool_phase_for_name(name: str) -> str:
    for spec in _TOOL_SPECS:
        if spec["name"] == name:
            return str(spec["phase"])
    return "executing"


def _visible_tool_specs(settings: Any | None = None) -> list[dict[str, Any]]:
    if settings is None or browser_available(settings):
        return _TOOL_SPECS
    return [spec for spec in _TOOL_SPECS if spec["name"] != "browser_task"]


def gemini_tool_declarations(
    *, non_blocking: bool = False, settings: Any | None = None
) -> list[dict[str, Any]]:
    return [
        {
            "functionDeclarations": [
                {
                    "name": spec["name"],
                    "description": spec["description"],
                    "parameters": GoogleProvider._gemini_schema(spec["parameters"]),
                    **({"behavior": "NON_BLOCKING"} if non_blocking else {}),
                }
                for spec in _visible_tool_specs(settings)
            ]
        }
    ]


def openai_tool_declarations(*, settings: Any | None = None) -> list[dict[str, Any]]:
    """Return OpenAI Realtime function declarations (flat realtime schema)."""
    return [
        {
            "type": "function",
            "name": spec["name"],
            "description": spec["description"],
            "parameters": spec["parameters"],
        }
        for spec in _visible_tool_specs(settings)
    ]


def chat_completion_tool_declarations(*, settings: Any | None = None) -> list[dict[str, Any]]:
    """Return nested function definitions used by the provider chat interface."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        }
        for spec in _visible_tool_specs(settings)
    ]


def safe_aevora_tool_arguments(name: str, arguments: Any) -> Any:
    """Return a request-safe copy of tool arguments with browser fill values hidden."""
    if name == "browser_task":
        return public_browser_arguments(arguments)
    return arguments


def browser_pending_payload(result: Any) -> dict[str, Any] | None:
    """Extract a sanitized browser pending-approval payload from a tool result."""
    if not isinstance(result, dict) or result.get("status") != "pending_approval":
        return None
    return {
        "status": "pending_approval",
        "approval_id": str(result.get("approval_id") or ""),
        "approval_kind": str(result.get("approval_kind") or result.get("kind") or "browser_site"),
        "site": str(result.get("site") or ""),
        "action": str(result.get("action") or "open"),
        "message": str(result.get("message") or "")[:500],
        "expires_at": result.get("expires_at"),
        "tool_input": public_browser_arguments(result.get("tool_input") or {}),
    }


def aevora_tool_result_status(name: str, result: Any) -> str:
    if isinstance(result, dict):
        if result.get("status") == "pending_approval":
            return "pending_approval"
        if result.get("error"):
            return "error"
        if name == "browser_task" and result.get("status") in {"error", "blocked_site"}:
            return "error"
    return "done"


def browser_tool_request_summary(arguments: Any) -> str:
    return browser_action_summary(arguments)[:240]


@contextmanager
def _scoped_session(auth: AuthContext) -> Iterator[Any]:
    """Yield a DB session bound to the authenticated tenant and user RLS context."""
    with SessionLocal() as db:
        set_db_tenant_context(db, auth.tenant_id)
        set_db_user_context(db, auth.user_id)
        yield db


def _run_web_search(
    *,
    query: str,
    max_results: int,
    auth: AuthContext,
    settings: Settings,
) -> dict[str, Any]:
    with _scoped_session(auth) as db:
        selection_service = ProviderSelectionService(db, settings)
        selection = selection_service.resolve_web_search(
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
        )
        candidate = selection.candidates[0] if selection.candidates else None
        if candidate is None:
            return {
                "error": "No web search provider is available. Configure a web search provider or SearXNG."
            }
        runtime = selection_service.registry.get_web_search_provider_from_selection(candidate)
        resp = runtime.search(
            WebSearchRequest(
                query=query,
                max_results=max(1, min(max_results, 8)),
                timeout_seconds=15,
                include_answer=False,
                provider_name=candidate.provider_type,
                metadata=dict(candidate.metadata),
            )
        )
        return {
            "query": resp.query,
            "answer": resp.answer,
            "results": [
                {
                    "title": item.title,
                    "url": item.url,
                    "snippet": item.content[:600],
                    "source": item.source,
                    "published_date": item.published_date,
                }
                for item in resp.results[:8]
            ],
        }


def _run_list_documents(*, query: str | None, auth: AuthContext) -> dict[str, Any]:
    with _scoped_session(auth) as db:
        repo = DocumentsRepository(db)
        if query and query.strip():
            docs, _total = repo.search_accessible_for_user(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                query_text=query.strip(),
                limit=15,
            )
        else:
            docs = repo.list_accessible_for_user(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                limit=15,
            )
        return {
            "documents": [
                {
                    "id": str(doc.id),
                    "filename": doc.filename,
                    "status": doc.status,
                    "content_type": doc.content_type,
                }
                for doc in docs
            ]
        }


def _run_read_document(*, document_id: str, auth: AuthContext) -> dict[str, Any]:
    try:
        doc_uuid = uuid.UUID(document_id.strip())
    except ValueError:
        return {"error": "Invalid document_id UUID."}

    with _scoped_session(auth) as db:
        doc = DocumentsRepository(db).get_accessible_by_id(
            tenant_id=auth.tenant_id,
            document_id=doc_uuid,
            user_id=auth.user_id,
        )
        if doc is None:
            return {"error": "Document not found or not accessible."}
        chunks = (
            db.execute(
                select(DocumentChunk)
                .where(
                    DocumentChunk.tenant_id == auth.tenant_id,
                    DocumentChunk.document_id == doc.id,
                )
                .order_by(DocumentChunk.chunk_index.asc())
                .limit(24)
            )
            .scalars()
            .all()
        )
        combined = "\n\n".join(chunk.content for chunk in chunks if chunk.content)[:9000]
        return {
            "document_id": str(doc.id),
            "filename": doc.filename,
            "content": combined or "(Document has no extracted text yet.)",
        }


def _run_mcp_search_tools(
    *,
    query: str,
    auth: AuthContext,
    settings: Settings,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    with _scoped_session(auth) as db:
        bridge = DeepSpaceMCPBridge(db, settings)
        bindings = bridge.tools_for_conversation(auth=auth, conversation_id=session_id)
        if not bindings:
            return {"tools": [], "message": "No connected MCP servers found."}
        tokens = [tok for tok in query.lower().split() if tok]
        matches: list[dict[str, Any]] = []
        for binding in bindings.values():
            desc = str(binding.catalog.get("description") or "")
            haystack = (
                f"{binding.exposed_name} {binding.server_name} {binding.raw_name} {desc}".lower()
            )
            if tokens and not all(tok in haystack for tok in tokens):
                continue
            matches.append(
                {
                    "tool_name": binding.exposed_name,
                    "server": binding.server_name,
                    "description": desc[:240],
                    "parameters": binding.catalog.get("inputSchema") or {},
                }
            )
            if len(matches) >= 15:
                break
        if not matches and tokens:
            # Fallback to any partial token match.
            for binding in bindings.values():
                desc = str(binding.catalog.get("description") or "")
                haystack = f"{binding.exposed_name} {binding.server_name} {binding.raw_name} {desc}".lower()
                if any(tok in haystack for tok in tokens):
                    matches.append(
                        {
                            "tool_name": binding.exposed_name,
                            "server": binding.server_name,
                            "description": desc[:240],
                            "parameters": binding.catalog.get("inputSchema") or {},
                        }
                    )
                    if len(matches) >= 15:
                        break
        return {"tools": matches, "total_connected": len(bindings)}


async def execute_aevora_tool(
    name: str,
    arguments: dict[str, Any] | None,
    *,
    auth: AuthContext,
    settings: Settings,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    args = arguments or {}
    try:
        if name == "web_search":
            query = str(args.get("query") or "").strip()
            if not query:
                return {"error": "query is required."}
            max_results = int(args.get("max_results") or 8)
            return await asyncio.to_thread(
                _run_web_search,
                query=query,
                max_results=max_results,
                auth=auth,
                settings=settings,
            )

        if name in {"read_url", "web_fetch"}:
            url = str(args.get("url") or "").strip()
            if not url:
                return {"error": "url is required."}
            read_result = await asyncio.to_thread(
                _read_public_url,
                url,
                settings=settings,
                timeout_seconds=settings.deepspace_url_read_timeout_seconds,
                max_bytes=settings.deepspace_url_read_max_bytes,
                allowed_domains=settings.deepspace_url_allowed_domains,
            )
            return {
                "url": read_result.url,
                "title": read_result.title,
                "content": read_result.text[:9000],
                "links": read_result.links[:8],
                "content_type": read_result.content_type,
                "truncated": read_result.truncated,
                "retrieval_method": read_result.retrieval_method,
            }

        if name == "list_documents":
            doc_query = str(args.get("query") or "").strip() or None
            return await asyncio.to_thread(_run_list_documents, query=doc_query, auth=auth)

        if name == "browser_task":
            if not browser_available(settings):
                return {
                    "status": "error",
                    "error": "The isolated browser is not enabled on this deployment.",
                    "error_code": "browser_unavailable",
                }
            with managed_db_session() as browser_db:
                service = BrowserAutomationService(browser_db, settings)
                return await service.execute(
                    args,
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    product="aevora",
                    conversation_id=session_id,
                )

        if name == "read_document":
            doc_id = str(args.get("document_id") or "").strip()
            return await asyncio.to_thread(_run_read_document, document_id=doc_id, auth=auth)

        if name == "mcp_search_tools":
            query = str(args.get("query") or "").strip()
            return await asyncio.to_thread(
                _run_mcp_search_tools,
                query=query,
                auth=auth,
                settings=settings,
                session_id=session_id,
            )

        if name == "mcp_call_tool":
            tool_name = str(args.get("tool_name") or "").strip()
            if not tool_name:
                return {"error": "tool_name is required."}
            raw_args = args.get("arguments_json")
            parsed_args: dict[str, Any] = {}
            if isinstance(raw_args, str) and raw_args.strip():
                loaded = json.loads(raw_args)
                if isinstance(loaded, dict):
                    parsed_args = loaded
            elif isinstance(args.get("arguments"), dict):
                parsed_args = dict(args["arguments"])

            with _scoped_session(auth) as mcp_db:
                bridge = DeepSpaceMCPBridge(mcp_db, settings)
                bindings = bridge.tools_for_conversation(auth=auth, conversation_id=session_id)
                binding = bindings.get(tool_name) or next(
                    (b for b in bindings.values() if b.raw_name == tool_name),
                    None,
                )
                if binding is None:
                    return {
                        "error": f"MCP tool '{tool_name}' not found. Call mcp_search_tools first."
                    }
                return await bridge.execute(
                    auth=auth,
                    conversation_id=session_id,
                    binding=binding,
                    arguments=parsed_args,
                    approval_granted=True,
                )

        if name == "aevora_list_files":
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            return {"files": await asyncio.to_thread(ws.list_files)}

        if name == "aevora_read_file":
            filename = str(args.get("filename") or "").strip()
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            file_data = await asyncio.to_thread(ws.read_file, filename)
            return file_data or {"error": f"File '{filename}' not found in Aevora workspace."}

        if name == "aevora_save_file":
            filename = str(args.get("filename") or "").strip()
            content = str(args.get("content") or "")
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            saved = await asyncio.to_thread(ws.save_file, filename, content)
            return {
                "saved": True,
                "filename": saved["filename"],
                "size_bytes": saved["size_bytes"],
            }

        if name == "aevora_edit_file":
            filename = str(args.get("filename") or "").strip()
            target_text = str(args.get("target") or "")
            replacement = str(args.get("replacement") or "")
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            edited = await asyncio.to_thread(ws.edit_file, filename, target_text, replacement)
            if edited is None:
                return {"error": f"File '{filename}' not found in Aevora workspace."}
            return {
                "edited": True,
                "filename": edited["filename"],
                "size_bytes": edited["size_bytes"],
            }

        if name == "aevora_create_folder":
            folder_path = str(args.get("path") or "").strip()
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            created = await asyncio.to_thread(ws.create_folder, folder_path)
            return {"created": True, "path": created["filename"]}

        if name == "aevora_rename_path":
            src = str(args.get("src") or "").strip()
            dst = str(args.get("dst") or "").strip()
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            moved = await asyncio.to_thread(ws.rename_path, src, dst)
            if moved is None:
                return {"error": f"Path '{src}' not found."}
            return {"renamed": True, "filename": moved["filename"]}

        if name == "aevora_copy_path":
            src = str(args.get("src") or "").strip()
            dst = str(args.get("dst") or "").strip()
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            copied = await asyncio.to_thread(ws.copy_path, src, dst)
            if copied is None:
                return {"error": f"Path '{src}' not found."}
            return {"copied": True, "filename": copied["filename"]}

        if name == "aevora_delete_path":
            target_path = str(args.get("path") or "").strip()
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            deleted = await asyncio.to_thread(ws.delete_file, target_path)
            if not deleted:
                return {"error": f"Path '{target_path}' not found."}
            return {"deleted": True, "path": target_path}

        if name == "aevora_extract_text":
            filename = str(args.get("filename") or "").strip()
            ocr = bool(args.get("ocr", False))
            ws = AevoraWorkspaceService(settings, tenant_id=auth.tenant_id, user_id=auth.user_id)
            extracted = await asyncio.to_thread(ws.extract_preview, filename, ocr=ocr)
            return extracted or {"error": f"File '{filename}' not found in Aevora workspace."}

        if name == "aevora_remember":
            from app.deepspace.memory.service import MemoryService

            key = str(args.get("key") or "").strip()[:120]
            value = str(args.get("value") or "").strip()[:1000]
            scope = str(args.get("scope") or "user").strip().lower()
            if scope not in {"user", "session"}:
                scope = "user"
            if not key or not value:
                return {"error": "Both 'key' and 'value' are required."}
            with _scoped_session(auth) as workspace_db:
                mem_svc = MemoryService(workspace_db, settings)
                memory_id = await mem_svc.store_fact(
                    tenant_id=str(auth.tenant_id),
                    user_id=str(auth.user_id),
                    key=key,
                    value=value,
                    scope=scope,
                    source="aevora_voice",
                    conversation_id=str(session_id) if session_id is not None else None,
                )
            return {
                "remembered": True,
                "memory_id": memory_id,
                "key": key,
                "scope": scope,
            }

        if name in WORKSPACE_TOOL_NAMES:
            with _scoped_session(auth) as workspace_db:
                workspace_result = await execute_workspace_tool(
                    db=workspace_db,
                    auth=auth,
                    tool_name=name,
                    arguments=args,
                    source_surface="aevora",
                )
            # Aevora's voice tool protocol expects an object result. Keep the
            # missing-schedule state explicit without converting it into an
            # execution error.
            return workspace_result if workspace_result is not None else {"schedule": None}

        return {"error": f"Unknown tool: {name}"}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc) or f"Tool {name} failed."}
