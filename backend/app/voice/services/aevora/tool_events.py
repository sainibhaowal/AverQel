"""Tool execution event formatting and parallel read-only batching for Aevora."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from typing import Any
from urllib.parse import urlparse

from fastapi import WebSocket

from app.auth.dependencies import AuthContext
from app.voice.services.aevora_tools import (
    aevora_tool_result_status,
    browser_pending_payload,
    browser_tool_request_summary,
    execute_aevora_tool,
    tool_phase_for_name,
)


def _safe_aevora_display_url(value: Any) -> str | None:
    raw = str(value or "").strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    return parsed._replace(query="", fragment="").geturl()[:1000]


def _aevora_tool_request_summary(name: str, args: dict[str, Any]) -> str:
    if name == "web_search":
        return str(args.get("query") or "Web search")[:240]
    if name == "browser_task":
        return browser_tool_request_summary(args)
    if name in {"read_url", "web_fetch"}:
        return _safe_aevora_display_url(args.get("url")) or "Web page"
    if name in {
        "aevora_save_file",
        "aevora_edit_file",
        "aevora_read_file",
        "aevora_extract_text",
    }:
        return str(args.get("filename") or "Workspace file")[:240]
    if name in {
        "aevora_create_folder",
        "aevora_delete_path",
    }:
        return str(args.get("path") or "Workspace path")[:240]
    if name in {"aevora_rename_path", "aevora_copy_path"}:
        return str(args.get("dst") or "Workspace path")[:240]
    if name == "mcp_call_tool":
        return "Connected app tool"
    if name in {"image_generation", "generate_image"}:
        return str(args.get("prompt") or "Image")[:240]
    return ""


def _aevora_tool_display_result(name: str, result: dict[str, Any]) -> dict[str, Any] | None:
    if result.get("error") or result.get("status") == "pending_approval":
        return None

    if name == "browser_task":
        elements: list[dict[str, Any]] = []
        raw_elements = result.get("elements")
        if isinstance(raw_elements, list):
            for item in raw_elements[:80]:
                if not isinstance(item, dict):
                    continue
                ref = item.get("ref")
                if not isinstance(ref, str) or not re.match(r"^e[1-9]\d{0,2}$", ref):
                    continue
                element: dict[str, Any] = {"ref": ref}
                for key, limit in (
                    ("tag", 20),
                    ("role", 40),
                    ("label", 200),
                    ("input_type", 30),
                ):
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        element[key] = value[:limit]
                href = _safe_aevora_display_url(item.get("href"))
                if href:
                    element["href"] = href
                if isinstance(item.get("checked"), bool):
                    element["checked"] = item["checked"]
                if item.get("required") is True:
                    element["required"] = True
                raw_options = item.get("options")
                if isinstance(raw_options, list):
                    options = []
                    for option in raw_options[:12]:
                        if not isinstance(option, dict):
                            continue
                        options.append(
                            {
                                "value": str(option.get("value") or "")[:80],
                                "label": str(option.get("label") or "")[:80],
                            }
                        )
                    if options:
                        element["options"] = options
                elements.append(element)
        remaining = result.get("remaining_actions")
        return {
            "kind": "browser",
            "action": str(result.get("action") or "")[:40],
            "status": str(result.get("status") or "ok")[:32],
            "site": str(result.get("site") or "")[:253],
            "url": _safe_aevora_display_url(result.get("url")) or "",
            "title": str(result.get("title") or "")[:300],
            "text": str(result.get("text") or "")[:6000],
            "elements": elements,
            "remaining_actions": (
                max(0, min(int(remaining), 1000)) if isinstance(remaining, int) else 0
            ),
            **(
                {"blocked_site": str(result.get("blocked_site") or "")[:253]}
                if result.get("blocked_site")
                else {}
            ),
            **({"dialog": str(result.get("dialog") or "")[:300]} if result.get("dialog") else {}),
        }

    if name == "web_search":
        items = result.get("results")
        visible_results = []
        if isinstance(items, list):
            for item in items[:8]:
                if not isinstance(item, dict):
                    continue
                url = _safe_aevora_display_url(item.get("url"))
                if not url:
                    continue
                visible_results.append(
                    {
                        "title": str(item.get("title") or url)[:240],
                        "url": url,
                        "snippet": str(item.get("snippet") or "")[:600],
                        "source": str(item.get("source") or "")[:100],
                        "published_date": str(item.get("published_date") or "")[:40],
                    }
                )
        return {
            "kind": "web_search",
            "query": str(result.get("query") or "")[:240],
            "results": visible_results,
        }

    if name in {"read_url", "web_fetch"}:
        url = _safe_aevora_display_url(result.get("url"))
        if not url:
            return None
        links = []
        raw_links = result.get("links")
        if isinstance(raw_links, list):
            for item in raw_links[:8]:
                if isinstance(item, dict):
                    href = _safe_aevora_display_url(item.get("url"))
                    if href:
                        links.append({"title": str(item.get("title") or href)[:200], "url": href})
                elif isinstance(item, str):
                    href = _safe_aevora_display_url(item)
                    if href:
                        links.append({"title": href, "url": href})
        return {
            "kind": "web_page",
            "url": url,
            "title": str(result.get("title") or "")[:240],
            "content": str(result.get("content") or "")[:6000],
            "links": links,
            "truncated": bool(result.get("truncated")),
        }

    if name in {
        "aevora_save_file",
        "aevora_edit_file",
        "aevora_create_folder",
        "aevora_rename_path",
        "aevora_copy_path",
    }:
        path = result.get("filename") or result.get("path")
        if not isinstance(path, str) or not path:
            return None
        return {
            "kind": "file_change",
            "path": path[:300],
            "size_bytes": (
                result.get("size_bytes") if isinstance(result.get("size_bytes"), int) else None
            ),
            "folder": name == "aevora_create_folder",
        }

    if name in {"image_generation", "generate_image"}:
        image_url = _safe_aevora_display_url(result.get("image_url") or result.get("url"))
        return {
            "kind": "image_generation",
            "prompt": str(result.get("prompt") or "Generated image")[:500],
            **({"image_url": image_url} if image_url else {}),
        }

    if name in {"memory_update", "remember"}:
        raw_chips = result.get("chips")
        chips = []
        if isinstance(raw_chips, list):
            for item in raw_chips[:20]:
                if not isinstance(item, dict):
                    continue
                change = item.get("change")
                if change not in {"added", "updated", "existing"}:
                    continue
                if not isinstance(item.get("id"), str) or not isinstance(item.get("text"), str):
                    continue
                chips.append(
                    {
                        "id": item["id"][:120],
                        "text": item["text"][:300],
                        "change": change,
                    }
                )
        return {"kind": "memory", "chips": chips}

    return None


def _aevora_tool_error_summary(name: str, result: dict[str, Any]) -> str | None:
    if name == "browser_task":
        if result.get("status") == "pending_approval":
            return None
        if result.get("status") == "blocked_site":
            blocked = str(result.get("blocked_site") or "another site")[:120]
            return f"Navigation to {blocked} was blocked because that site is not approved."
    error = result.get("error")
    if not error:
        return None
    if name == "mcp_call_tool":
        return "The connected app tool failed. See Aevora's response for details."
    return str(error)[:500]


_PARALLEL_READ_ONLY_AEVORA_TOOLS = frozenset(
    {
        "web_search",
        "read_url",
        "web_fetch",
        "list_documents",
        "read_document",
        "aevora_list_files",
        "aevora_read_file",
        "aevora_extract_text",
    }
)
_MAX_PARALLEL_AEVORA_READ_TOOLS = 4


async def _send_tool_event(
    websocket: WebSocket,
    event: dict[str, Any],
    send_lock: asyncio.Lock,
) -> None:
    async with send_lock:
        await websocket.send_json(event)


async def _execute_tool_with_events(
    *,
    websocket: WebSocket,
    call_name: str,
    call_args: dict[str, Any],
    auth: AuthContext,
    settings: Any,
    session_id: uuid.UUID,
    tool_call_id: str | None = None,
    event_send_lock: asyncio.Lock | None = None,
) -> dict[str, Any]:
    phase = tool_phase_for_name(call_name)
    call_id = tool_call_id or uuid.uuid4().hex
    call_event = {
        "type": "tool_call",
        "tool_call_id": call_id,
        "name": call_name,
        "phase": phase,
        "request": _aevora_tool_request_summary(call_name, call_args),
    }
    if event_send_lock is None:
        await websocket.send_json(call_event)
    else:
        await _send_tool_event(websocket, call_event, event_send_lock)
    started = time.monotonic()
    result = await execute_aevora_tool(
        call_name,
        call_args,
        auth=auth,
        settings=settings,
        session_id=session_id,
    )
    duration_ms = max(1, int((time.monotonic() - started) * 1000))
    pending = browser_pending_payload(result)
    status = aevora_tool_result_status(call_name, result)
    result_event: dict[str, Any] = {
        "type": "tool_result",
        "tool_call_id": call_id,
        "name": call_name,
        "phase": phase,
        "status": status,
        "duration_ms": duration_ms,
        "display_result": _aevora_tool_display_result(call_name, result),
        "error": _aevora_tool_error_summary(call_name, result),
    }
    if pending is not None:
        result_event["pending_approval"] = pending
    if event_send_lock is None:
        await websocket.send_json(result_event)
    else:
        await _send_tool_event(websocket, result_event, event_send_lock)
    if (
        call_name
        in {
            "aevora_save_file",
            "aevora_edit_file",
            "aevora_create_folder",
            "aevora_rename_path",
            "aevora_copy_path",
            "aevora_delete_path",
        }
        and isinstance(result, dict)
        and not result.get("error")
    ):
        update_event = {
            "type": "workspace_file_updated",
            "filename": result.get("filename") or result.get("path"),
        }
        if event_send_lock is None:
            await websocket.send_json(update_event)
        else:
            await _send_tool_event(websocket, update_event, event_send_lock)
    return result


async def _execute_tool_batch(
    *,
    websocket: WebSocket,
    calls: list[dict[str, Any]],
    auth: AuthContext,
    settings: Any,
    session_id: uuid.UUID,
    event_send_lock: asyncio.Lock,
) -> list[dict[str, Any]]:
    """Run independent reads concurrently; preserve ordering around any other tool."""

    async def execute(call: dict[str, Any]) -> dict[str, Any]:
        from app.voice.api import aevora as aevora_api

        raw_args = call.get("args")
        return await aevora_api._execute_tool_with_events(
            websocket=websocket,
            call_name=str(call.get("name") or ""),
            call_args=raw_args if isinstance(raw_args, dict) else {},
            auth=auth,
            settings=settings,
            session_id=session_id,
            tool_call_id=str(call.get("id") or "") or None,
            event_send_lock=event_send_lock,
        )

    can_run_in_parallel = len(calls) > 1 and all(
        str(call.get("name") or "") in _PARALLEL_READ_ONLY_AEVORA_TOOLS for call in calls
    )
    if can_run_in_parallel:
        semaphore = asyncio.Semaphore(_MAX_PARALLEL_AEVORA_READ_TOOLS)

        async def execute_limited(call: dict[str, Any]) -> dict[str, Any]:
            async with semaphore:
                return await execute(call)

        return list(await asyncio.gather(*(execute_limited(call) for call in calls)))
    results = []
    pending_approval_seen = False
    for call in calls:
        if pending_approval_seen:
            results.append(
                {
                    "status": "blocked",
                    "error": "Skipped because a browser approval is pending.",
                }
            )
            continue
        result = await execute(call)
        results.append(result)
        if browser_pending_payload(result) is not None:
            pending_approval_seen = True
    return results
