"""Core ComposioService class composing split mixins."""

from __future__ import annotations

from app.integrations.services.composio.composio_service.connections import ConnectionsMixin
from app.integrations.services.composio.composio_service.constants import (
    ConnectorSecretCrypto,
    Session,
    Settings,
)
from app.integrations.services.composio.composio_service.triggers_and_tools import (
    TriggersAndToolsMixin,
)


class ComposioService(
    ConnectionsMixin,
    TriggersAndToolsMixin,
):
    """Use user-owned Composio keys and tenant/user-bound hosted sessions."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.crypto = ConnectorSecretCrypto(settings)
