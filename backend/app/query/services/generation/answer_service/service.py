"""Core AnswerService class composing split mixins."""

from __future__ import annotations

from app.query.services.generation.answer_service.circuit_and_cache import CircuitAndCacheMixin
from app.query.services.generation.answer_service.constants import (
    LlmCircuitState,
    Settings,
    _InMemoryCounterState,
    threading,
)
from app.query.services.generation.answer_service.prompts_and_parse import PromptsAndParseMixin
from app.query.services.generation.answer_service.streaming_helpers import StreamingHelpersMixin
from app.query.services.generation.answer_service.synthesis import SynthesisMixin


class AnswerService(
    SynthesisMixin,
    StreamingHelpersMixin,
    CircuitAndCacheMixin,
    PromptsAndParseMixin,
):
    _llm_circuit = LlmCircuitState()
    _limit_state = _InMemoryCounterState()
    _limit_lock = threading.Lock()

    def __init__(self, no_result_answer_text: str, settings: Settings | None = None) -> None:
        self.no_result_answer_text = no_result_answer_text
        self.settings = settings
