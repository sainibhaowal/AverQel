"""Core DeepSpaceTurnQueueStore class composing split mixins."""

from __future__ import annotations

from app.deepspace.services.chat.turn_queue.constants import (
    Session,
)
from app.deepspace.services.chat.turn_queue.editing_and_state import EditingAndStateMixin
from app.deepspace.services.chat.turn_queue.enqueue_and_claim import EnqueueAndClaimMixin


class DeepSpaceTurnQueueStore(
    EnqueueAndClaimMixin,
    EditingAndStateMixin,
):
    """Transactional queue operations, always scoped to one tenant and user."""

    def __init__(self, db: Session) -> None:
        self.db = db
