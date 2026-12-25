"""Typed attribute base stub for AuthService mixins."""

from __future__ import annotations

from typing import Any


class AuthServiceMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Any
    settings: Any
    users: Any
    roles: Any
    tenants: Any
    refresh_tokens: Any
    revoked_access_tokens: Any
    audit: Any

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
