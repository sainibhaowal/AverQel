"""LLM streaming and sentence-chunked tool-calling helpers for Aevora."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from app.auth.dependencies import AuthContext
from app.voice.services.aevora.pipeline.tool_events import (
    _aevora_tool_display_result,
    _aevora_tool_error_summary,
    _aevora_tool_request_summary,
)
from app.voice.services.aevora_tools import (
    aevora_tool_result_status,
    browser_pending_payload,
    chat_completion_tool_declarations,
    safe_aevora_tool_arguments,
    tool_phase_for_name,
)
from app.voice.services.pipeline_runtime import (
    DualOutputStreamChunker,
    SentenceStreamChunker,
    merge_tool_call_deltas,
)


async def _stream_pipeline_reply_sentences(
    *,
    settings: Any,
    provider: Any,
    api_key: str | None,
    llm_model: str | None,
    system_instruction: str,
    history: list[dict[str, str]],
    user_text: str,
    auth: AuthContext | None = None,
    session_id: uuid.UUID | None = None,
    on_tool_event: Any = None,
    on_text_delta: Any = None,
    on_narration_delta: Any = None,
) -> AsyncIterator[str]:
    """Stream LLM deltas into incremental sentences with optional Aevora tool execution."""
    from app.providers.services.core.registry import ProviderRegistry
    from app.providers.services.core.types import ChatGenerateRequest, ProviderSelectionCandidate

    model_name = (
        (llm_model or "").strip()
        or str(getattr(provider, "default_chat_model", "") or "").strip()
        or "gpt-4o-mini"
    )
    candidate = ProviderSelectionCandidate(
        provider_type=provider.provider_type,
        model_name=model_name,
        feature_scope="chat",
        source="tenant",
        provider_config_id=provider.id,
        api_key=api_key,
        base_url=getattr(provider, "api_base_url", None),
        priority=int(getattr(provider, "priority", 100) or 100),
        metadata=dict(getattr(provider, "metadata_json", None) or {}),
    )
    chat_provider = ProviderRegistry(settings).get_chat_provider_from_selection(candidate)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_instruction},
        *history[-12:],
        {"role": "user", "content": user_text},
    ]
    tool_schemas = (
        chat_completion_tool_declarations(settings=settings)
        if (auth is not None and session_id is not None)
        else None
    )

    for _round in range(8):
        req = ChatGenerateRequest(
            model=model_name,
            messages=messages,
            temperature=0.5,
            max_tokens=None,
            base_url=candidate.base_url or "",
            api_key=api_key,
            stream=True,
            tools=tool_schemas,
            tool_choice="auto" if tool_schemas else None,
        )
        dual_chunker = DualOutputStreamChunker() if on_narration_delta is not None else None
        chunker = SentenceStreamChunker()
        accumulated_tools: dict[int, dict[str, str]] = {}
        assistant_raw_parts: list[str] = []

        async for event in chat_provider.stream_generate_events(req):
            evt_type = event.get("type")
            if evt_type == "delta":
                text_chunk = event.get("text")
                if isinstance(text_chunk, str) and text_chunk:
                    assistant_raw_parts.append(text_chunk)
                    if dual_chunker is not None:
                        narration_delta, display_delta, ready_sentences = dual_chunker.push(
                            text_chunk
                        )
                        if narration_delta:
                            await on_narration_delta(narration_delta)
                        if display_delta and on_text_delta is not None:
                            await on_text_delta(display_delta)
                        for sentence in ready_sentences:
                            yield sentence
                    else:
                        visible_delta, ready_sentences = chunker.push_with_visible(text_chunk)
                        if visible_delta and on_text_delta is not None:
                            await on_text_delta(visible_delta)
                        for sentence in ready_sentences:
                            yield sentence
            elif evt_type == "tool_calls_delta" and isinstance(event.get("tool_calls"), list):
                merge_tool_call_deltas(accumulated_tools, event["tool_calls"])

        if dual_chunker is not None:
            narration_delta, display_delta, final_sentences = dual_chunker.flush()
            if narration_delta:
                await on_narration_delta(narration_delta)
            if display_delta and on_text_delta is not None:
                await on_text_delta(display_delta)
            for sentence in final_sentences:
                yield sentence
            dual_chunker.reset_round()
        else:
            if not chunker._in_think and chunker._raw_buffer and on_text_delta is not None:
                rem_visible = chunker._raw_buffer.split("<think>", 1)[0]
                if rem_visible:
                    await on_text_delta(rem_visible)
            trailing = chunker.flush()
            if trailing:
                yield trailing

        if not accumulated_tools or auth is None or session_id is None:
            break

        tool_calls_list = [accumulated_tools[k] for k in sorted(accumulated_tools)]
        history_tool_calls: list[dict[str, Any]] = []
        for idx, tc in enumerate(tool_calls_list):
            history_arguments = tc["arguments"] or "{}"
            if tc["name"] == "browser_task":
                try:
                    parsed_history_arguments = (
                        json.loads(history_arguments) if history_arguments else {}
                    )
                except ValueError:
                    parsed_history_arguments = {}
                history_arguments = json.dumps(
                    safe_aevora_tool_arguments("browser_task", parsed_history_arguments),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            history_tool_calls.append(
                {
                    "id": tc["id"] or f"call_{idx}",
                    "type": "function",
                    "function": {"name": tc["name"], "arguments": history_arguments},
                }
            )
        messages.append(
            {
                "role": "assistant",
                "content": "".join(assistant_raw_parts) or None,
                "tool_calls": history_tool_calls,
            }
        )
        for idx, tc in enumerate(tool_calls_list):
            call_id = tc["id"] or f"call_{idx}"
            fn_name = tc["name"]
            try:
                parsed_args = json.loads(tc["arguments"]) if tc["arguments"] else {}
            except ValueError:
                parsed_args = {}
            if not isinstance(parsed_args, dict):
                parsed_args = {}
            if on_tool_event is not None:
                await on_tool_event(
                    {
                        "type": "tool_call",
                        "tool_call_id": call_id,
                        "name": fn_name,
                        "phase": tool_phase_for_name(fn_name),
                        "request": (
                            _aevora_tool_request_summary(fn_name, parsed_args)
                            if fn_name == "browser_task"
                            else (tc["arguments"][:1000] if tc["arguments"] else "")
                        ),
                    }
                )
            t0 = time.monotonic()
            from app.voice.api import aevora as aevora_api

            result_payload = await aevora_api.execute_aevora_tool(
                fn_name,
                parsed_args,
                auth=auth,
                settings=settings,
                session_id=session_id,
            )
            dur_ms = int((time.monotonic() - t0) * 1000)
            pending_approval = (
                browser_pending_payload(result_payload)
                if isinstance(result_payload, dict)
                else None
            )
            result_event: dict[str, Any] = {
                "type": "tool_result",
                "tool_call_id": call_id,
                "name": fn_name,
                "phase": tool_phase_for_name(fn_name),
                "status": aevora_tool_result_status(fn_name, result_payload),
                "duration_ms": dur_ms,
            }
            if isinstance(result_payload, dict):
                display_result = _aevora_tool_display_result(fn_name, result_payload)
                error_summary = _aevora_tool_error_summary(fn_name, result_payload)
                if display_result is not None:
                    result_event["display_result"] = display_result
                if error_summary:
                    result_event["error"] = error_summary
            if pending_approval is not None:
                result_event["pending_approval"] = pending_approval
            if on_tool_event is not None:
                await on_tool_event(result_event)
            if pending_approval is not None:
                return
            tool_content_obj: Any = (
                {
                    **result_payload,
                    "_grounding_note": (
                        "Answer the user's latest message directly using this tool result. "
                        "Do not repeat any unrelated earlier reply, refusal, or ambient-audio/music disclaimer."
                    ),
                }
                if isinstance(result_payload, dict)
                else result_payload
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": fn_name,
                    "content": json.dumps(tool_content_obj, default=str)[:8000],
                }
            )


async def _generate_pipeline_reply(
    *,
    settings: Any,
    provider: Any,
    api_key: str | None,
    llm_model: str | None,
    system_instruction: str,
    history: list[dict[str, str]],
    user_text: str,
) -> str:
    """Generate an assistant reply using any connected AverQel Chat provider."""
    from app.providers.services.core.registry import ProviderRegistry
    from app.providers.services.core.types import ChatGenerateRequest, ProviderSelectionCandidate

    model_name = (
        (llm_model or "").strip()
        or str(getattr(provider, "default_chat_model", "") or "").strip()
        or "gpt-4o-mini"
    )
    candidate = ProviderSelectionCandidate(
        provider_type=provider.provider_type,
        model_name=model_name,
        feature_scope="chat",
        source="tenant",
        provider_config_id=provider.id,
        api_key=api_key,
        base_url=getattr(provider, "api_base_url", None),
        priority=int(getattr(provider, "priority", 100) or 100),
        metadata=dict(getattr(provider, "metadata_json", None) or {}),
    )
    chat_provider = ProviderRegistry(settings).get_chat_provider_from_selection(candidate)
    messages = [
        {"role": "system", "content": system_instruction},
        *history[-12:],
        {"role": "user", "content": user_text},
    ]
    req = ChatGenerateRequest(
        model=model_name,
        messages=messages,
        temperature=0.5,
        max_tokens=None,
        base_url=candidate.base_url or "",
        api_key=api_key,
        stream=True,
    )
    parts: list[str] = []
    async for event in chat_provider.stream_generate_events(req):
        if isinstance(event, dict) and event.get("type") == "delta":
            text_chunk = event.get("text")
            if isinstance(text_chunk, str):
                parts.append(text_chunk)
    raw_reply = "".join(parts)
    # Strip inline reasoning blocks from thinking models before speaking aloud.
    cleaned = re.sub(r"<think>.*?</think>", "", raw_reply, flags=re.DOTALL).strip()
    return cleaned or "I am ready to help."
