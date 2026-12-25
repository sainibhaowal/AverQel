import base64
from types import SimpleNamespace

import pytest

from app.deepspace.services.chat.chat_service import NATIVE_TOOL_REGISTRY
from app.deepspace.services.research.sandbox_executor import SandboxExecutorError, execute_sandbox


def test_advanced_native_tools_are_provider_neutral() -> None:
    names = NATIVE_TOOL_REGISTRY.names()
    assert {"sandbox_execute", "read", "analyze"} <= names
    assert not {"document_read", "document_query", "document_compare"} & names


@pytest.mark.asyncio
async def test_sandbox_is_disabled_by_default() -> None:
    settings = SimpleNamespace(deepspace_sandbox_enabled=False)
    with pytest.raises(SandboxExecutorError, match="not enabled"):
        await execute_sandbox(code="print(1)", language="python", settings=settings)


@pytest.mark.asyncio
async def test_sandbox_rejects_unsupported_language_before_network() -> None:
    settings = SimpleNamespace(
        deepspace_sandbox_enabled=True, deepspace_sandbox_url="http://invalid"
    )
    with pytest.raises(SandboxExecutorError, match="Only Python"):
        await execute_sandbox(code="select 1", language="javascript", settings=settings)


@pytest.mark.asyncio
async def test_sandbox_rejects_oversized_library_bundle_before_network() -> None:
    settings = SimpleNamespace(
        deepspace_sandbox_enabled=True,
        deepspace_sandbox_url="http://invalid",
    )
    with pytest.raises(SandboxExecutorError, match="10 MB"):
        await execute_sandbox(
            code="print(1)",
            language="python",
            settings=settings,
            files=[
                {
                    "name": "large.csv",
                    "data_base64": base64.b64encode(b"x" * (11 * 1024 * 1024)).decode(),
                }
            ],
        )
