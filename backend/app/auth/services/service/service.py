"""Core AuthService class composing split mixins."""

from __future__ import annotations

from app.auth.services.service.account_admin import AccountAdminMixin
from app.auth.services.service.constants import (
    AuditService,
    RefreshTokensRepository,
    RevokedAccessTokensRepository,
    RolesRepository,
    Session,
    Settings,
    TenantsRepository,
    UsersRepository,
)
from app.auth.services.service.login_sessions import LoginSessionsMixin
from app.auth.services.service.registration_mfa import RegistrationMfaMixin


class AuthService(
    LoginSessionsMixin,
    RegistrationMfaMixin,
    AccountAdminMixin,
):
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.users = UsersRepository(db)
        self.roles = RolesRepository(db)
        self.tenants = TenantsRepository(db)
        self.refresh_tokens = RefreshTokensRepository(db)
        self.revoked_access_tokens = RevokedAccessTokensRepository(db)
        self.audit = AuditService(db)
