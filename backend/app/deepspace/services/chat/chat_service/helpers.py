"""Standalone helper functions for DeepSpace chat service."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service.constants import (
    Any,
    Sequence,
    dataclass,
    json,
    normalize_reasoning_effort_value,
    time,
)


def normalize_ask_user_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize legacy and keyed clarification questions for the UI event."""
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        raw_questions = [
            {
                "id": "question_1",
                "header": "",
                "question": payload.get("question"),
                "options": payload.get("options"),
                "multiple": False,
            }
        ]

    questions: list[dict[str, Any]] = []
    for index, raw_question in enumerate(raw_questions, start=1):
        if not isinstance(raw_question, dict):
            continue
        question = str(raw_question.get("question") or "").strip()[:2_000]
        if not question:
            continue
        raw_options = raw_question.get("options")
        options: list[dict[str, str]] = []
        if isinstance(raw_options, list):
            for raw_option in raw_options[:8]:
                if isinstance(raw_option, dict):
                    value = str(raw_option.get("value") or raw_option.get("label") or "").strip()
                    label = str(raw_option.get("label") or value).strip()
                    description = str(raw_option.get("description") or "").strip()
                else:
                    value = str(raw_option or "").strip()
                    label = value
                    description = ""
                if value and label:
                    option = {"value": value[:300], "label": label[:300]}
                    if description:
                        option["description"] = description[:500]
                    options.append(option)
        questions.append(
            {
                "id": str(raw_question.get("id") or f"question_{index}").strip()[:120],
                "header": str(raw_question.get("header") or "").strip()[:100],
                "question": question,
                "options": options,
                "multiple": bool(raw_question.get("multiple", False)),
            }
        )

    if not questions:
        raise ValueError("ask_user requires at least one non-empty question.")
    return {
        "awaiting_user": True,
        "question": questions[0]["question"],
        "options": [option["label"] for option in questions[0]["options"]],
        "questions": questions,
    }


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, separators=(',', ':'))}\n\n"


@dataclass(frozen=True, slots=True)
class _TimedProviderItem:
    value: Any
    received_monotonic: float


def _mark_provider_output_event(
    tracking: dict[str, Any],
    event: dict[str, Any],
    *,
    received_monotonic: float | None = None,
) -> None:
    """Record one provider event that carries generated output."""
    if tracking["last_event"] is event:
        return
    tracking["last_event"] = event
    received_at = received_monotonic if received_monotonic is not None else time.monotonic()
    if tracking["first_monotonic"] is None:
        tracking["first_monotonic"] = received_at
    tracking["last_monotonic"] = received_at
    tracking["event_count"] += 1


def _normalize_reasoning_effort(
    requested: str | None,
    supported: Sequence[str],
    *,
    capabilities_known: bool,
) -> str | None:
    if not requested:
        return None
    requested_value = normalize_reasoning_effort_value(requested)
    if requested_value is None:
        return None
    normalized_supported = tuple(
        value for item in supported if (value := normalize_reasoning_effort_value(item)) is not None
    )
    if requested_value in normalized_supported:
        return requested_value
    if not normalized_supported:
        return None if capabilities_known else requested_value
    effort_order = (
        "minimal",
        "low",
        "medium",
        "high",
        "very_high",
        "extreme_high",
        "ultra",
    )
    if requested_value not in effort_order:
        return None
    requested_index = effort_order.index(requested_value)
    eligible = [
        item
        for item in normalized_supported
        if item in effort_order and effort_order.index(item) <= requested_index
    ]
    if eligible:
        return max(eligible, key=effort_order.index)
    ordered_supported = [item for item in normalized_supported if item in effort_order]
    return (
        min(ordered_supported, key=effort_order.index)
        if ordered_supported
        else normalized_supported[0]
    )
