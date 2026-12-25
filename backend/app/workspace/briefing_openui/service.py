"""SSE streaming service for the OpenUI Lang Daily Briefing page (parallel multi-lane + Postgres)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.providers.services.core.registry import ProviderRegistry
from app.providers.services.core.types import ChatGenerateRequest
from app.providers.services.management.selection_service import ProviderSelectionService
from app.providers.services.utils.url_resolution import resolve_provider_base_url
from app.workspace.briefing_openui.enrichment import enrich_briefing_snapshot
from app.workspace.briefing_openui.lanes import (
    BriefingLane,
    build_lane_messages,
    merge_lane_programs,
    namespace_lane_code,
    plan_briefing_lanes,
)
from app.workspace.briefing_openui.prompt import compact_briefing_snapshot
from app.workspace.briefing_openui.storage import upsert_briefing_snapshot
from app.workspace.services.inbox_calendar_service import build_live_daily_briefing

logger = logging.getLogger(__name__)

# Ordered list of explicit "disable reasoning" flags tried for OpenAI-compatible
# endpoints so every parallel briefing lane starts immediately with zero thinking delay
# without altering DeepSpace, Aevora, or Grounded Query provider behavior.
_NO_REASONING_VARIANTS: tuple[dict[str, Any], ...] = (
    {"reasoning_effort": "none"},
    {"chat_template_kwargs": {"enable_thinking": False}},
    {"thinking": {"type": "disabled"}},
    {},
)

_NON_OPENAI_COMPATIBLE_PROVIDERS = {
    "anthropic",
    "google",
    "manus",
    "opencode-zen",
}


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _openai_chat_completions_url(base_url: str) -> str:
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


async def _stream_openai_compatible_no_reasoning(
    *,
    provider_type: str,
    base_url: str,
    api_key: str | None,
    model: str,
    messages: list[dict[str, str]],
) -> AsyncIterator[dict[str, Any]]:
    """Stream directly from an OpenAI-compatible chat endpoint with reasoning disabled."""
    resolved = resolve_provider_base_url(base_url, provider_type=provider_type) or base_url
    url = _openai_chat_completions_url(resolved)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    last_error: str | None = None
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0)) as client:
        for extra in _NO_REASONING_VARIANTS:
            body: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": 0.25,
                "stream": True,
                **extra,
            }
            async with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code == 400:
                    err_bytes = await resp.aread()
                    last_error = err_bytes.decode("utf-8", errors="ignore")[:240]
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"provider HTTP {resp.status_code}")

                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        return
                    try:
                        chunk = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield {"type": "delta", "text": content}
                return

    raise RuntimeError(last_error or "Unable to contact OpenAI-compatible provider")


async def _generate_single_lane(
    *,
    lane: BriefingLane,
    candidate: Any,
    settings: Any,
) -> tuple[str, str, str | None, str]:
    """Generate one lane independently with no reasoning; returns (id, code, root_var, status)."""
    messages = build_lane_messages(lane)
    parts: list[str] = []

    if candidate.base_url and candidate.provider_type not in _NON_OPENAI_COMPATIBLE_PROVIDERS:
        event_stream = _stream_openai_compatible_no_reasoning(
            provider_type=candidate.provider_type,
            base_url=candidate.base_url,
            api_key=candidate.api_key,
            model=candidate.model_name,
            messages=messages,
        )
    else:
        registry = ProviderRegistry(settings)
        provider = registry._bind_chat_provider(
            candidate.provider_type,
            base_url=candidate.base_url,
            api_key=candidate.api_key,
            metadata=candidate.metadata,
        )
        request = ChatGenerateRequest(
            model=candidate.model_name,
            messages=messages,
            temperature=0.25,
            max_tokens=None,
            base_url=candidate.base_url or "",
            api_key=candidate.api_key,
            stream=True,
            reasoning_enabled=False,
            reasoning_effort="none",
        )
        event_stream = provider.stream_generate_events(request)

    try:
        async for ev in event_stream:
            if ev.get("type") not in {"delta", "text", "content", "chunk"}:
                continue
            text = str(ev.get("text") or ev.get("delta") or "")
            if text:
                parts.append(text)
    except Exception:  # noqa: BLE001 - isolate single-lane failures
        logger.exception(
            "briefing_openui_lane_failed lane=%s provider=%s",
            lane.id,
            candidate.provider_type,
        )
        return lane.id, "", None, "error"

    code, root_var = namespace_lane_code("".join(parts), lane.prefix)
    if not code or not root_var:
        return lane.id, "", None, "empty"
    return lane.id, code, root_var, "ready"


async def generate_and_persist_briefing_openui(
    *,
    db: Session,
    auth: AuthContext,
    briefing: dict[str, Any] | None = None,
    weather_city: str | None = None,
    topics: str | None = None,
) -> dict[str, Any] | None:
    """Run all active lanes in parallel and persist the merged OpenUI briefing to Postgres.

    Used by the Celery morning worker (`dispatch_briefing_schedules`) so opening
    `/dashboard/briefing` is instantaneous across every device.
    """
    live_briefing = briefing if briefing is not None else await build_live_daily_briefing(db, auth)
    snapshot = compact_briefing_snapshot(live_briefing)
    snapshot = await enrich_briefing_snapshot(
        db=db,
        auth=auth,
        snapshot=snapshot,
        weather_city=weather_city,
        topics=topics,
    )
    active_lanes, skipped_lanes = plan_briefing_lanes(snapshot)

    settings = get_settings()
    selection = ProviderSelectionService(db, settings).resolve_chat(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        allow_live_model_discovery=False,
        record_audit=False,
    )
    if not selection.candidates:
        return None

    candidate = selection.candidates[0]
    results = await asyncio.gather(
        *[
            _generate_single_lane(lane=lane, candidate=candidate, settings=settings)
            for lane in active_lanes
        ]
    )

    lane_outputs: dict[str, tuple[str, str]] = {}
    lane_statuses: list[dict[str, Any]] = []
    status_by_id = {lid: status for lid, _c, _r, status in results}
    for lid, code, root_var, status in results:
        if status == "ready" and code and root_var:
            lane_outputs[lid] = (code, root_var)

    for lane in active_lanes:
        lane_statuses.append(
            {"id": lane.id, "label": lane.label, "status": status_by_id.get(lane.id, "empty")}
        )
    for sk in skipped_lanes:
        lane_statuses.append({"id": sk["id"], "label": sk["label"], "status": "skipped"})

    merged = merge_lane_programs(active_lanes, lane_outputs)
    if not merged:
        return None

    return upsert_briefing_snapshot(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        openui_code=merged,
        provider=candidate.provider_type,
        model=candidate.model_name,
        lanes=lane_statuses,
        snapshot=snapshot,
    )


async def stream_briefing_openui_events(
    *,
    db: Session,
    auth: AuthContext,
    library_prompt: str | None = None,  # noqa: ARG001 - kept for API compatibility
    weather_city: str | None = None,
    topics: str | None = None,
) -> AsyncIterator[str]:
    """Plan active lanes, run them in parallel with no reasoning, stream live, and save to Postgres."""
    briefing = await build_live_daily_briefing(db, auth)
    snapshot = compact_briefing_snapshot(briefing)
    snapshot = await enrich_briefing_snapshot(
        db=db,
        auth=auth,
        snapshot=snapshot,
        weather_city=weather_city,
        topics=topics,
    )
    active_lanes, skipped_lanes = plan_briefing_lanes(snapshot)

    settings = get_settings()
    selection = ProviderSelectionService(db, settings).resolve_chat(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        allow_live_model_discovery=False,
        record_audit=False,
    )

    initial_lanes: list[dict[str, str]] = [
        {"id": lane.id, "label": lane.label, "status": "running"} for lane in active_lanes
    ] + [{"id": sk["id"], "label": sk["label"], "status": "skipped"} for sk in skipped_lanes]

    if not selection.candidates:
        yield _sse(
            "meta",
            {
                "snapshot": snapshot,
                "provider": None,
                "model": None,
                "lanes": initial_lanes,
            },
        )
        yield _sse(
            "error",
            {
                "code": "no_chat_provider",
                "message": "No active chat LLM provider is configured. Configure a provider in Settings to stream an AI-composed OpenUI briefing.",
            },
        )
        return

    candidate = selection.candidates[0]
    yield _sse(
        "meta",
        {
            "snapshot": snapshot,
            "provider": candidate.provider_type,
            "model": candidate.model_name,
            "lanes": initial_lanes,
        },
    )

    lane_outputs: dict[str, tuple[str, str]] = {}
    status_by_id: dict[str, str] = {lane.id: "running" for lane in active_lanes}

    tasks = [
        asyncio.create_task(
            _generate_single_lane(lane=lane, candidate=candidate, settings=settings)
        )
        for lane in active_lanes
    ]

    for finished in asyncio.as_completed(tasks):
        lane_id, code, root_var, status = await finished
        status_by_id[lane_id] = status
        if status == "ready" and code and root_var:
            lane_outputs[lane_id] = (code, root_var)

        merged = merge_lane_programs(active_lanes, lane_outputs)
        lane_statuses = [
            {"id": lane.id, "label": lane.label, "status": status_by_id[lane.id]}
            for lane in active_lanes
        ] + [{"id": sk["id"], "label": sk["label"], "status": "skipped"} for sk in skipped_lanes]
        yield _sse(
            "lane",
            {
                "lane_id": lane_id,
                "status": status,
                "code": merged,
                "lanes": lane_statuses,
            },
        )

    final_merged = merge_lane_programs(active_lanes, lane_outputs)
    final_lanes = [
        {"id": lane.id, "label": lane.label, "status": status_by_id[lane.id]}
        for lane in active_lanes
    ] + [{"id": sk["id"], "label": sk["label"], "status": "skipped"} for sk in skipped_lanes]

    if final_merged:
        saved = upsert_briefing_snapshot(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            openui_code=final_merged,
            provider=candidate.provider_type,
            model=candidate.model_name,
            lanes=final_lanes,
            snapshot=snapshot,
        )
        yield _sse(
            "done",
            {
                "ok": True,
                "code": final_merged,
                "lanes": final_lanes,
                "generated_at": saved.get("generated_at"),
            },
        )
    else:
        yield _sse(
            "error",
            {
                "code": "stream_failed",
                "message": "Unable to generate any OpenUI briefing lanes right now. Please try again.",
            },
        )
