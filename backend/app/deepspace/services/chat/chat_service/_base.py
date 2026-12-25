"""Shared runtime base class providing typed attribute declarations for chat mixins."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.deepspace.repositories.chat import DeepSpaceChatRepository
from app.deepspace.repositories.context_summaries import DeepSpaceContextSummaryRepository
from app.deepspace.repositories.request_metrics import DeepSpaceRequestMetricsRepository
from app.deepspace.services.chat.provider_circuit import DeepSpaceProviderCircuit
from app.deepspace.services.context.context_budget import AdaptiveContextBudget
from app.deepspace.services.context.context_cache import DeepSpaceContextCache
from app.deepspace.services.context.context_epoch import DeepSpaceContextEpochStore
from app.deepspace.services.library.media_artifacts import DeepSpaceMediaArtifactService
from app.deepspace.services.runtime.runtime_policy import DeepSpaceToolPolicy
from app.deepspace.services.runtime.runtime_store import DeepSpaceRuntimeStore
from app.deepspace.services.runtime.task_loop import DeepSpaceTaskLoopStore
from app.deepspace.services.tools.mcp_bridge import DeepSpaceMCPBridge
from app.deepspace.services.tools.mcp_result_store import MCPResultStore
from app.deepspace.services.tools.mcp_tool_broker import MCPToolBroker
from app.deepspace.services.tools.native_tool_broker import NativeToolBroker
from app.deepspace.services.tools.tool_result_store import ToolResultStore
from app.providers.services.core.registry import ProviderRegistry
from app.providers.services.management.selection_service import ProviderSelectionService
from app.providers.services.security.secret_crypto import ProviderSecretCrypto


class ChatServiceMixinBase:
    """Base stub so mypy resolves cross-mixin attributes without circular imports."""

    db: Session
    settings: Settings
    chat: DeepSpaceChatRepository
    context_summaries: DeepSpaceContextSummaryRepository
    request_metrics: DeepSpaceRequestMetricsRepository
    context_cache: DeepSpaceContextCache
    context_budget: AdaptiveContextBudget
    context_epochs: DeepSpaceContextEpochStore
    provider_circuit: DeepSpaceProviderCircuit
    providers: ProviderSelectionService
    registry: ProviderRegistry
    task_store: DeepSpaceTaskLoopStore
    media_artifacts: DeepSpaceMediaArtifactService
    mcp_bridge: DeepSpaceMCPBridge
    mcp_broker: MCPToolBroker
    native_tool_broker: NativeToolBroker
    mcp_result_store: MCPResultStore
    tool_result_store: ToolResultStore
    mcp_max_calls_per_turn: int
    mcp_max_discovery_calls_per_turn: int
    native_max_discovery_calls_per_turn: int
    mcp_max_result_chars_per_turn: int
    mcp_max_argument_chars_per_call: int
    runtime: DeepSpaceRuntimeStore
    tool_policy: DeepSpaceToolPolicy
    _provider_secret_crypto: ProviderSecretCrypto | None

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
