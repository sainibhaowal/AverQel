from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.deepspace.services.tools.mcp_bridge import (
    DeepSpaceMCPBridge,
    DeepSpaceMCPTool,
    normalize_mcp_result_for_agent,
)
from app.integrations.services.mcp.mcp_runtime import serialize_mcp_result


@pytest.mark.unit_no_db
def test_agent_receives_structured_mcp_records_once() -> None:
    message = {"id": "gmail-message-1", "subject": "Security alert"}
    remote_result = SimpleNamespace(
        isError=False,
        structuredContent={"messages": [message]},
        content=[SimpleNamespace(type="text", text=json.dumps({"messages": [message]}))],
    )

    serialized = serialize_mcp_result(remote_result)
    assert serialized["rendered_text"].count("gmail-message-1") == 2

    model_result = normalize_mcp_result_for_agent(serialized)

    assert model_result == {"data": {"messages": [message]}, "is_error": False}
    assert len(model_result["data"]["messages"]) == 1


@pytest.mark.unit_no_db
def test_agent_result_uses_rendered_text_when_structured_data_is_missing() -> None:
    result = normalize_mcp_result_for_agent(
        {
            "content": [{"type": "text", "text": "A single returned email."}],
            "rendered_text": "A single returned email.",
            "is_error": False,
        }
    )

    assert result == {"text": "A single returned email.", "is_error": False}


@pytest.mark.unit_no_db
def test_agent_result_preserves_mcp_errors_without_relabeling_them() -> None:
    error = {"status": "error", "message": "Gmail permission denied.", "is_error": True}

    assert normalize_mcp_result_for_agent(error) == error


@pytest.mark.unit_no_db
@pytest.mark.parametrize("requested_count", [1, 15, 60])
def test_bridge_sends_only_one_mcp_result_representation_to_agent(
    monkeypatch: pytest.MonkeyPatch,
    requested_count: int,
) -> None:
    message = {"id": "gmail-message-1", "subject": "Security alert"}
    remote_result = serialize_mcp_result(
        SimpleNamespace(
            isError=False,
            structuredContent={"messages": [message]},
            content=[SimpleNamespace(type="text", text=json.dumps({"messages": [message]}))],
        )
    )

    class FakeDB:
        def execute(self, *_args: object, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(scalar_one_or_none=lambda: server)

    executed_arguments: list[dict[str, object]] = []

    async def execute_tool(**kwargs: object) -> dict[str, object]:
        executed_arguments.append(kwargs["arguments"])  # type: ignore[arg-type]
        return remote_result

    server = SimpleNamespace(id=SimpleNamespace(hex="server-id"))
    monkeypatch.setattr(
        "app.deepspace.services.tools.mcp_bridge.execute_mcp_server_tool", execute_tool
    )
    bridge = DeepSpaceMCPBridge(FakeDB(), SimpleNamespace())  # type: ignore[arg-type]
    binding = DeepSpaceMCPTool(
        exposed_name="mcp_server_gmail",
        server=server,  # type: ignore[arg-type]
        raw_name="gmail_list_messages",
        catalog={},
        catalog_revision=1,
        server_name="Gmail",
    )

    result = asyncio.run(
        bridge.execute(
            auth=SimpleNamespace(tenant_id="tenant", user_id="user"),  # type: ignore[arg-type]
            conversation_id="conversation",  # type: ignore[arg-type]
            binding=binding,
            arguments={"max_results": requested_count},
        )
    )

    assert result == {"data": {"messages": [message]}, "is_error": False}
    assert executed_arguments == [{"max_results": requested_count}]
