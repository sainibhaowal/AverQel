"""Core DeepSpaceChatService class composing domain mixins."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service.attachments import ChatAttachmentsMixin
from app.deepspace.services.chat.chat_service.constants import (
    UTC,
    AdaptiveContextBudget,
    Any,
    AuthContext,
    DeepSpaceChatRepository,
    DeepSpaceContextCache,
    DeepSpaceContextEpochStore,
    DeepSpaceContextSummaryRepository,
    DeepSpaceMCPBridge,
    DeepSpaceMediaArtifactService,
    DeepSpaceProviderCircuit,
    DeepSpaceRequestMetricsRepository,
    DeepSpaceRuntimeStore,
    DeepSpaceTaskLoopStore,
    DeepSpaceToolPolicy,
    MCPResultStore,
    MCPToolBroker,
    NativeToolBroker,
    ProviderRegistry,
    ProviderSecretCrypto,
    ProviderSelectionService,
    Settings,
    ToolResultStore,
    datetime,
    uuid,
)
from app.deepspace.services.chat.chat_service.context import ChatContextMixin
from app.deepspace.services.chat.chat_service.provider_stream import ChatProviderStreamMixin
from app.deepspace.services.chat.chat_service.stream_turn import ChatStreamTurnMixin
from app.deepspace.services.chat.chat_service.telemetry import ChatTelemetryMixin
from app.deepspace.services.chat.chat_service.tools import ChatToolsMixin


class DeepSpaceChatService(
    ChatAttachmentsMixin,
    ChatProviderStreamMixin,
    ChatContextMixin,
    ChatToolsMixin,
    ChatTelemetryMixin,
    ChatStreamTurnMixin,
):
    """Provider-backed productivity chat owned by DeepSpace.

    Normal turns use bounded durable history. Explicit retrospective turns may
    use the separate, read-only conversation retrieval index.
    """

    def __init__(self, *, db: Any, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.chat = DeepSpaceChatRepository(db)
        self._provider_secret_crypto: ProviderSecretCrypto | None = None
        self.context_summaries = DeepSpaceContextSummaryRepository(db)
        self.request_metrics = DeepSpaceRequestMetricsRepository(db)
        self.context_cache = DeepSpaceContextCache()
        self.context_budget = AdaptiveContextBudget()
        self.context_epochs = DeepSpaceContextEpochStore()
        self.provider_circuit = DeepSpaceProviderCircuit()
        self.providers = ProviderSelectionService(db, settings)
        self.registry = ProviderRegistry(settings)
        self.task_store = DeepSpaceTaskLoopStore(db)
        self.media_artifacts = DeepSpaceMediaArtifactService(db, settings)
        self.mcp_bridge = DeepSpaceMCPBridge(db, settings)
        self.mcp_broker = MCPToolBroker(
            max_search_results=int(getattr(settings, "deepspace_mcp_max_search_results", 5)),
            max_schema_chars=int(getattr(settings, "deepspace_mcp_max_schema_chars", 6_000)),
            max_result_chars=int(getattr(settings, "deepspace_mcp_max_result_chars", 12_000)),
        )
        self.native_tool_broker = NativeToolBroker()
        self.mcp_result_store = MCPResultStore()
        self.tool_result_store = ToolResultStore()
        self.mcp_max_calls_per_turn = int(getattr(settings, "deepspace_mcp_max_calls_per_turn", 8))
        self.mcp_max_discovery_calls_per_turn = int(
            getattr(settings, "deepspace_mcp_max_discovery_calls_per_turn", 8)
        )
        self.native_max_discovery_calls_per_turn = int(
            getattr(settings, "deepspace_native_max_discovery_calls_per_turn", 6)
        )
        self.mcp_max_result_chars_per_turn = int(
            getattr(settings, "deepspace_mcp_max_result_chars_per_turn", 60_000)
        )
        self.mcp_max_argument_chars_per_call = int(
            getattr(settings, "deepspace_mcp_max_argument_chars_per_call", 20_000)
        )
        self.runtime = DeepSpaceRuntimeStore(
            db,
            retained_steps=int(getattr(settings, "deepspace_agent_retained_steps", 10_000)),
        )
        self.tool_policy = DeepSpaceToolPolicy()

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    def _record_model_message_step(
        self,
        *,
        run_id: uuid.UUID | None,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        text: str,
        turn_index: int,
    ) -> None:
        """Persist model narration before a pause can rebuild the turn.

        Model messages are user-visible activity, not the final answer. They
        still belong to the durable turn timeline so an ask_user pause,
        resume, reload, or cancellation cannot discard them.
        """

        if run_id is None or not text.strip():
            return
        self.runtime.record_step(
            run_id=run_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            step_type="model_message",
            status="completed",
            input_json={"turn_index": turn_index},
            result_json={"text": text, "turn_index": turn_index},
        )
