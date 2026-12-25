"""ChatToolsMixin parsing sub-mixin (7 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service._base import ChatServiceMixinBase
from app.deepspace.services.chat.chat_service.constants import (
    NATIVE_TOOL_REGISTRY,
    TODO_WRITE_EVIDENCE_COMPACTION_MARKER,
    TODO_WRITE_EVIDENCE_MAX_CHARS,
    Any,
    DeepSpaceMCPTool,
    ExecutionBatch,
    Sequence,
    json,
    plan_execution_batches,
    re,
)


class ChatToolsParsingMixin(ChatServiceMixinBase):
    @staticmethod
    def _tool_call_accumulator(
        accumulator: dict[int, dict[str, Any]],
        deltas: object,
    ) -> None:
        if isinstance(deltas, dict):
            deltas = [deltas]
        if not isinstance(deltas, list):
            return
        for position, item in enumerate(deltas):
            if not isinstance(item, dict):
                continue
            raw_index = item.get("index", position)
            try:
                index = int(raw_index)
            except (TypeError, ValueError):
                index = position
            current = accumulator.setdefault(
                index,
                {
                    "id": f"tool_{index}",
                    "type": "function",
                    "function": {"name": "", "arguments": ""},
                },
            )
            call_id = item.get("id")
            if isinstance(call_id, str) and call_id.strip():
                current["id"] = call_id.strip()
            function = item.get("function") if isinstance(item.get("function"), dict) else item
            name = function.get("name") if isinstance(function, dict) else None
            if isinstance(name, str) and name.strip():
                current["function"]["name"] = name.strip()
            arguments = function.get("arguments") if isinstance(function, dict) else None
            if isinstance(arguments, dict):
                arguments = json.dumps(arguments, ensure_ascii=False)
            if isinstance(arguments, str):
                current["function"]["arguments"] += arguments
            thought_signature = item.get("thought_signature") or item.get("thoughtSignature")
            if isinstance(thought_signature, str) and thought_signature.strip():
                current["thought_signature"] = thought_signature.strip()

    @staticmethod
    def _parse_tool_arguments(call: dict[str, Any]) -> dict[str, Any] | None:
        function = call.get("function")
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            return None
        raw = function.get("arguments")
        if isinstance(raw, dict):
            return raw
        if not isinstance(raw, str):
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # Recover only a complete JSON object when a provider adds a code
            # fence or a short transport fragment. Never evaluate Python-like
            # text or guess missing values.
            candidate = raw.strip()
            candidate = re.sub(
                r"^```(?:json)?\s*|\s*```$",
                "",
                candidate,
                flags=re.IGNORECASE,
            )
            decoder = json.JSONDecoder()
            for offset, character in enumerate(candidate):
                if character != "{":
                    continue
                try:
                    recovered, end = decoder.raw_decode(candidate[offset:])
                except json.JSONDecodeError:
                    continue
                if not candidate[offset + end :].strip() and isinstance(recovered, dict):
                    return recovered
            return None
        return parsed if isinstance(parsed, dict) else None

    @staticmethod
    def _tool_name(call: dict[str, Any]) -> str:
        function = call.get("function")
        return str(function.get("name") or "unknown") if isinstance(function, dict) else "unknown"

    @staticmethod
    def _repair_tool_arguments_for_validation(
        tool_name: str, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        """Repair bounded, non-action metadata before strict tool validation.

        Providers often place a complete source list in ``todo_write``
        completion evidence. Evidence is descriptive audit metadata, so it is
        safe to compact that one field while keeping the typed contract strict
        for every other argument and every other tool.
        """

        if tool_name != "todo_write":
            return arguments, False
        evidence = arguments.get("evidence")
        if not isinstance(evidence, str) or len(evidence) <= TODO_WRITE_EVIDENCE_MAX_CHARS:
            return arguments, False
        marker = TODO_WRITE_EVIDENCE_COMPACTION_MARKER
        available = TODO_WRITE_EVIDENCE_MAX_CHARS - len(marker)
        head_chars = min(650, available)
        tail_chars = available - head_chars
        compacted = f"{evidence[:head_chars]}{marker}{evidence[-tail_chars:]}"
        return {**arguments, "evidence": compacted}, True

    @staticmethod
    def _tool_names(tools: list[dict[str, Any]]) -> set[str]:
        return {
            str(item.get("function", {}).get("name") or "")
            for item in tools
            if isinstance(item.get("function"), dict)
        }

    @staticmethod
    def _plan_tool_execution_batches(
        valid_calls: list[dict[str, Any]],
        *,
        mcp_bindings: dict[str, DeepSpaceMCPTool],
    ) -> list[ExecutionBatch]:
        """Keep batch policy outside the stream orchestration loop."""

        def is_independent_read(item: dict[str, Any]) -> bool:
            name = str(item["tool_name"])
            return (
                mcp_bindings.get(name) is None
                and NATIVE_TOOL_REGISTRY.contains(name)
                and NATIVE_TOOL_REGISTRY.spec(name).mode == "read"
            )

        return plan_execution_batches(valid_calls, is_read=is_independent_read)

    @staticmethod
    def _is_parallel_managed_work_batch(
        calls: Sequence[dict[str, Any]],
        *,
        stage: str,
        mcp_bindings: dict[str, DeepSpaceMCPTool],
        max_calls: int,
    ) -> bool:
        """Allow only bounded, native read batches while a task is being worked.

        A persisted task's lifecycle mutations must remain one-at-a-time so the
        ledger is an accurate record of the work. The work itself can include
        independent research and workspace reads. Those calls already use the
        execution batcher's semaphore and result-order preservation, but this
        separate admission check prevents discovery, MCP, and every write from
        sharing a managed-task model turn.
        """

        if stage != "work" or len(calls) < 2 or len(calls) > max_calls:
            return False
        for call in calls:
            tool_name = ChatToolsParsingMixin._tool_name(call)
            if (
                tool_name == "discover_tools"
                or mcp_bindings.get(tool_name) is not None
                or not NATIVE_TOOL_REGISTRY.contains(tool_name)
                or NATIVE_TOOL_REGISTRY.spec(tool_name).mode != "read"
            ):
                return False
        return True
