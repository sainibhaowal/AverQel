"""QueryStreamingMixin message formatting and answer-streaming helpers."""

from __future__ import annotations

from app.query.services.orchestration.service._base import QueryServiceMixinBase
from app.query.services.orchestration.service.constants import (
    AnswerService,
    Any,
    AsyncIterator,
    AuthContext,
    ProviderSelectionCandidate,
    RetrievedChunk,
    StreamEvent,
    uuid,
)


class QueryStreamHelpersMixin(QueryServiceMixinBase):
    def _message_display_content(self, message: Any) -> str:
        active_version = getattr(message, "active_version", None)
        if active_version is not None and isinstance(active_version.content, str):
            return active_version.content
        return str(getattr(message, "content", ""))

    def _message_active_metadata(self, message: Any) -> dict[str, Any]:
        active_version = getattr(message, "active_version", None)
        if active_version is not None and isinstance(active_version.metadata_json, dict):
            return dict(active_version.metadata_json)
        return dict(getattr(message, "metadata_json", {}) or {})

    def _build_previous_messages_until(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        conversation_kind: str = "query",
        through_message_id: uuid.UUID,
    ) -> list[dict[str, str]]:
        history = self.chat.get_messages(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            kind=conversation_kind,
            limit=100,
        )
        previous_messages: list[dict[str, str]] = []
        for message in history:
            previous_messages.append(
                {
                    "role": message.role,
                    "content": self._message_content_to_text(
                        self._message_display_content(message)
                    ),
                }
            )
            if message.id == through_message_id:
                break
        return previous_messages[-10:]

    async def _stream_answer_events(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        query_type: Any,
        retrieved_chunks: list[RetrievedChunk],
        previous_messages: list[dict[str, str]],
        citations: list[dict[str, Any]],
        provider_candidates: list[ProviderSelectionCandidate],
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        for citation in citations:
            yield AnswerService.encode_sse_event(
                StreamEvent(event="citation", data={"item": citation})
            )

        async for event in self.answer.stream_synthesize_events_async(
            retrieved_chunks=retrieved_chunks,
            query_text=query_text,
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            query_type=query_type,
            provider_candidates=provider_candidates,
            response_directive=response_directive,
            temperature_override=temperature_override,
            thinking_enabled=thinking_enabled,
        ):
            yield AnswerService.encode_sse_event(event)

    def _build_regeneration_directive(
        self,
        *,
        operation: str,
        assistant_message: Any,
    ) -> str | None:
        if operation not in {"regenerate", "edit_regenerate"}:
            return None
        previous_answer = self._message_content_to_text(
            self._message_display_content(assistant_message)
        ).strip()
        directive = (
            "This is a regenerated answer for the same conversation turn. "
            "Stay grounded in the retrieved evidence, but produce a meaningfully different response shape, wording, and emphasis. "
            "Do not repeat the previous answer verbatim."
        )
        if previous_answer:
            snippet = previous_answer[:1500]
            directive += f"\nAvoid repeating this earlier answer verbatim:\n{snippet}"
        return directive
