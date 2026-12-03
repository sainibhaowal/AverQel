from datetime import UTC, datetime
from uuid import UUID

from app.deepspace.api.chats import _history_message_sort_key
from app.deepspace.schemas.chats import MessageSchema


def test_history_merge_sort_key_is_stable_for_equal_timestamps() -> None:
    timestamp = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    messages = [
        MessageSchema(
            id=UUID("00000000-0000-0000-0000-000000000002"),
            role="assistant",
            content="answer",
            created_at=timestamp,
        ),
        MessageSchema(
            id=UUID("00000000-0000-0000-0000-000000000001"),
            role="user",
            content="prompt",
            created_at=timestamp,
        ),
    ]

    ordered = sorted(messages, key=_history_message_sort_key)

    assert [message.content for message in ordered] == ["prompt", "answer"]
