"""Core MemoryService class composing split mixins."""

from __future__ import annotations

from app.deepspace.memory.service.constants import (
    Any,
    Session,
)
from app.deepspace.memory.service.maintenance import MaintenanceMixin
from app.deepspace.memory.service.mutations import MutationsMixin
from app.deepspace.memory.service.preferences import PreferencesMixin
from app.deepspace.memory.service.queries import QueriesMixin


class MemoryService(
    QueriesMixin,
    MutationsMixin,
    PreferencesMixin,
    MaintenanceMixin,
):
    def __init__(self, db: Session, settings: Any | None = None):
        self.db = db
        self.settings = settings
