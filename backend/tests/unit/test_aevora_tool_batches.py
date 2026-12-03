from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.voice.api import aevora
from app.voice.services import aevora_tools


def _call(name: str, index: int) -> dict[str, Any]:
    return {"id": f"call-{index}", "name": name, "args": {"index": index}}


@pytest.mark.unit_no_db
def test_aevora_lists_only_records_returned_by_tools() -> None:
    assert "Never repeat rows to reach a requested count" in aevora.AEVORA_SYSTEM_IDENTITY
    assert "stable message IDs" in aevora.AEVORA_SYSTEM_IDENTITY
    assert "never substitute a fixed count such as 10" in aevora.AEVORA_SYSTEM_IDENTITY


@pytest.mark.unit_no_db
def test_independent_read_tools_run_in_parallel_and_keep_call_result_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        active = 0
        maximum_active = 0

        async def execute(**kwargs: Any) -> dict[str, int]:
            nonlocal active, maximum_active
            active += 1
            maximum_active = max(maximum_active, active)
            await asyncio.sleep(0.01)
            active -= 1
            return {"index": kwargs["call_args"]["index"]}

        monkeypatch.setattr(aevora, "_execute_tool_with_events", execute)
        calls = [
            _call(("web_search", "read_url", "list_documents")[index % 3], index)
            for index in range(7)
        ]
        results = await aevora._execute_tool_batch(
            websocket=MagicMock(),
            calls=calls,
            auth=MagicMock(),
            settings=MagicMock(),
            session_id=MagicMock(),
            event_send_lock=asyncio.Lock(),
        )

        assert maximum_active == aevora._MAX_PARALLEL_AEVORA_READ_TOOLS
        assert results == [{"index": index} for index in range(len(calls))]

    asyncio.run(run())


@pytest.mark.unit_no_db
def test_mixed_tool_batch_stays_sequential_and_preserves_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        active = 0
        maximum_active = 0
        completed: list[str] = []

        async def execute(**kwargs: Any) -> dict[str, str]:
            nonlocal active, maximum_active
            active += 1
            maximum_active = max(maximum_active, active)
            name = kwargs["call_name"]
            await asyncio.sleep(0.005)
            completed.append(name)
            active -= 1
            return {"name": name}

        monkeypatch.setattr(aevora, "_execute_tool_with_events", execute)
        calls = [_call("web_search", 0), _call("aevora_save_file", 1), _call("read_url", 2)]
        results = await aevora._execute_tool_batch(
            websocket=MagicMock(),
            calls=calls,
            auth=MagicMock(),
            settings=MagicMock(),
            session_id=MagicMock(),
            event_send_lock=asyncio.Lock(),
        )

        assert maximum_active == 1
        assert completed == ["web_search", "aevora_save_file", "read_url"]
        assert results == [
            {"name": "web_search"},
            {"name": "aevora_save_file"},
            {"name": "read_url"},
        ]

    asyncio.run(run())


@pytest.mark.unit_no_db
def test_web_search_defaults_to_eight_results_per_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def search(**kwargs: Any) -> dict[str, Any]:
        return {"query": kwargs["query"], "max_results": kwargs["max_results"]}

    monkeypatch.setattr(aevora_tools, "_run_web_search", search)
    result = asyncio.run(
        aevora_tools.execute_aevora_tool(
            "web_search",
            {"query": "latest AI news"},
            auth=MagicMock(),
            settings=MagicMock(),
            session_id=MagicMock(),
        )
    )

    assert result == {"query": "latest AI news", "max_results": 8}
