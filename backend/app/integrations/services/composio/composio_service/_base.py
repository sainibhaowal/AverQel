"""Typed attribute base stub for ComposioService mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.integrations.services.connectors.connector_secret_crypto import ConnectorSecretCrypto


class ComposioServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Session
    settings: Any
    crypto: ConnectorSecretCrypto

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
