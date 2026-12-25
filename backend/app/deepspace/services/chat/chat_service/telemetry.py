"""DeepSpaceChatService telemetry mixin (7 methods)."""

from __future__ import annotations

from typing import Any, Literal

from app.deepspace.services.chat.chat_service._base import ChatServiceMixinBase
from app.deepspace.services.chat.chat_service.constants import (
    AsyncIterator,
    AuthContext,
    DeepSpaceRequestMetric,
    get_redis_client,
    json,
    logger,
    public_browser_arguments,
    publish_event_sync,
    re,
    time,
    uuid,
)
from app.deepspace.services.chat.chat_service.helpers import (
    sse,
)


class ChatTelemetryMixin(ChatServiceMixinBase):
    def _persist_stream_failure(
        self,
        *,
        assistant_message: Any,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        code: str,
        message: str,
        candidate: Any | None,
        client_request_id: str | None = None,
    ) -> None:
        """Never leave a committed blank assistant message after a failed stream."""
        try:
            self.db.rollback()
            # Rollback expires the in-memory ORM object. Reload the row and
            # retain durable turn metadata so a failed stream cannot erase the
            # request cursor, thinking summary, or already-recorded activity.
            existing = self.chat.get_message_by_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=assistant_message.id,
                user_id=auth.user_id,
            )
            previous_metadata = dict(getattr(existing, "metadata_json", None) or {})
            metadata: dict[str, Any] = {
                **previous_metadata,
                "status": "error",
                "surface": "deepspace",
                "error_code": code,
                "error_message": message,
            }
            if client_request_id:
                metadata["client_request_id"] = client_request_id
            if candidate is not None:
                metadata.update(
                    {
                        "provider_type": str(getattr(candidate, "provider_type", "") or ""),
                        "model_name": str(getattr(candidate, "model_name", "") or ""),
                    }
                )
            self.chat.complete_assistant_message(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                message_id=assistant_message.id,
                user_id=auth.user_id,
                content=message,
                metadata_json=metadata,
            )
            self.db.commit()
        except Exception:  # noqa: BLE001
            self.db.rollback()
            logger.exception("Failed to persist DeepSpace stream failure")

    def _record_request_metric(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        candidate: Any,
        outcome: str,
        started_monotonic: float,
        first_token_monotonic: float | None = None,
        tool_profile: str | None = None,
        error_code: str | None = None,
    ) -> None:
        """Persist operational facts only; prompts, answers, tokens, and secrets stay out."""
        try:
            self.request_metrics.record(
                DeepSpaceRequestMetric(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    provider_config_id=getattr(candidate, "provider_config_id", None),
                    provider_type=str(getattr(candidate, "provider_type", "unknown")),
                    model_name=str(getattr(candidate, "model_name", "unknown")),
                    outcome=outcome,
                    total_latency_ms=max(0, int((time.monotonic() - started_monotonic) * 1000)),
                    time_to_first_token_ms=(
                        max(0, int((first_token_monotonic - started_monotonic) * 1000))
                        if first_token_monotonic is not None
                        else None
                    ),
                    tool_profile=tool_profile,
                    error_code=error_code,
                    metadata_json={"schema_version": 1},
                )
            )
            self.db.commit()
            # Publish only after the metric row is committed. Consumers use
            # this as an invalidation signal and re-read the authorized REST
            # snapshot; no metric values or sensitive request data are emitted.
            for resource in ("deepspace", "metrics"):
                try:
                    publish_event_sync(
                        get_redis_client(),
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        event_type="deepspace.metric.recorded",
                        resource=resource,
                        data={
                            "conversation_id": str(conversation_id),
                            "outcome": outcome,
                        },
                    )
                except Exception:  # noqa: BLE001
                    logger.debug("DeepSpace realtime metric notification failed", exc_info=True)
        except Exception:  # noqa: BLE001
            self.db.rollback()
            logger.warning("DeepSpace latency metric persistence failed", exc_info=True)

    def _record_provider_failure(self, *, auth: AuthContext, candidate: Any) -> None:
        self.provider_circuit.record_failure(
            tenant_id=auth.tenant_id,
            provider_config_id=getattr(candidate, "provider_config_id", None),
            model_name=str(getattr(candidate, "model_name", "unknown")),
            threshold=int(getattr(self.settings, "provider_circuit_breaker_threshold", 3)),
            cooldown_seconds=int(
                getattr(self.settings, "provider_circuit_breaker_reset_seconds", 30)
            ),
        )

    async def _replay_existing_request(
        self,
        *,
        conversation_id: uuid.UUID,
        existing_turn: tuple[Any, Any],
    ) -> AsyncIterator[str]:
        _existing_user, existing_assistant = existing_turn
        existing_content = str(
            existing_assistant.active_version.content
            if existing_assistant.active_version is not None
            else existing_assistant.content
        )
        existing_metadata = (
            existing_assistant.metadata_json
            if isinstance(existing_assistant.metadata_json, dict)
            else {}
        )
        existing_status = str(existing_metadata.get("status") or "streaming")
        yield sse(
            "start",
            {
                "conversation_id": str(conversation_id),
                "message_id": str(existing_assistant.id),
                "started_at": existing_assistant.created_at,
                "replayed": True,
            },
        )
        if existing_content.strip() and existing_status not in {"streaming", "error"}:
            yield sse("replace", {"content": existing_content, "replayed": True})
            yield sse(
                "done",
                {
                    "conversation_id": str(conversation_id),
                    "message_id": str(existing_assistant.id),
                    "status": existing_status,
                    "replayed": True,
                },
            )
        elif existing_status == "error":
            yield sse(
                "error",
                {
                    "code": str(existing_metadata.get("error_code") or "LLM_REQUEST_FAILED"),
                    "message": existing_content
                    or "The original DeepSpace request failed safely; please retry.",
                    "replayed": True,
                },
            )
        else:
            yield sse(
                "error",
                {
                    "code": "DUPLICATE_REQUEST_IN_PROGRESS",
                    "message": "This DeepSpace request is already running. Please wait for it to finish.",
                    "replayed": True,
                },
            )

    @staticmethod
    def _workload_for_prompt(
        *, prompt: str, research_requested: bool
    ) -> Literal["balanced", "conversation", "research", "coding"]:
        if research_requested:
            return "research"
        if re.search(
            r"\b(code|coding|debug|stack trace|implement|repository|file)\b",
            prompt,
            re.I,
        ):
            return "coding"
        return "balanced"

    @staticmethod
    def _public_tool_input(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Strip browser fill secrets from any durable or streamed tool input."""

        if tool_name == "browser_task":
            return public_browser_arguments(arguments)
        return arguments

    @classmethod
    def _redact_tool_call(cls, call: Any) -> Any:
        """Return a model-history copy of a tool call with browser fill values hidden."""

        if not isinstance(call, dict):
            return call
        function = call.get("function")
        if not isinstance(function, dict) or function.get("name") != "browser_task":
            return call
        raw_arguments = function.get("arguments")
        parsed: Any = raw_arguments
        if isinstance(raw_arguments, str):
            try:
                parsed = json.loads(raw_arguments)
            except ValueError:
                return call
        if not isinstance(parsed, dict):
            return call
        redacted_call = dict(call)
        redacted_function = dict(function)
        redacted_function["arguments"] = json.dumps(
            public_browser_arguments(parsed),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        redacted_call["function"] = redacted_function
        return redacted_call
