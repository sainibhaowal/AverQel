"""AuthService signup, passwords, and TOTP/MFA (12 methods)."""

from __future__ import annotations

from app.auth.services.service._base import AuthServiceMixinBase
from app.auth.services.service.constants import (
    UTC,
    ApiError,
    AuditService,
    AuthContext,
    AuthSession,
    ProviderSecretCrypto,
    RefreshResult,
    RefreshToken,
    RevokedAccessToken,
    User,
    canonicalize_role_names,
    create_access_token,
    datetime,
    generate_secure_token,
    generate_uuid7_with_fallback,
    hash_refresh_token,
    logger,
    set_db_tenant_context,
    timedelta,
    uuid,
)


class RegistrationMfaMixin(AuthServiceMixinBase):
    def save_cookie_preferences(
        self,
        *,
        auth: AuthContext,
        essential: bool,
        analytics: bool,
        marketing: bool,
    ) -> None:
        AuditService(self.db).write_event(
            tenant_id=auth.tenant_id,
            action="auth.cookie_preferences.updated",
            resource_type="privacy",
            actor_user_id=auth.user_id,
            details={
                "essential": str(bool(essential)).lower(),
                "analytics": str(bool(analytics)).lower(),
                "marketing": str(bool(marketing)).lower(),
            },
        )
        self.db.commit()

    def refresh(self, *, raw_refresh_token: str) -> RefreshResult:
        tenant_id = self._extract_tenant_from_refresh_token(raw_refresh_token)
        token_hash = hash_refresh_token(
            raw_refresh_token,
            self.settings.refresh_token_hash_secret,
        )
        token_row = self.refresh_tokens.get_by_hash(tenant_id, token_hash)

        if token_row is None:
            raise ApiError(
                code="INVALID_REFRESH_TOKEN",
                message="Refresh token is invalid.",
                status_code=401,
            )

        now = datetime.now(tz=UTC)

        if token_row.rotated_at is not None:
            self.refresh_tokens.revoke_family(
                tenant_id=tenant_id,
                token_family_id=token_row.token_family_id,
                reason="token_reuse_detected",
            )
            self.db.commit()
            raise ApiError(
                code="REFRESH_TOKEN_REUSED",
                message="Refresh token reuse detected.",
                status_code=401,
            )

        if token_row.revoked_at is not None:
            raise ApiError(
                code="REFRESH_TOKEN_REVOKED",
                message="Refresh token has been revoked.",
                status_code=401,
            )

        session = None
        # Refresh-token doubles used by older unit/integration fixtures do not
        # carry the optional linked-session column. Treat those legacy rows as
        # account-wide sessions while real database rows continue to enforce
        # session revocation.
        session_id = getattr(token_row, "session_id", None)
        if session_id is not None:
            set_db_tenant_context(self.db, tenant_id)
            session = (
                self.db.query(AuthSession)
                .filter(
                    AuthSession.id == session_id,
                    AuthSession.tenant_id == tenant_id,
                    AuthSession.user_id == token_row.user_id,
                )
                .first()
            )
            if session is None or session.revoked_at is not None:
                raise ApiError(
                    code="SESSION_REVOKED",
                    message="This account session has been revoked. Please sign in again.",
                    status_code=401,
                )
            session.last_seen_at = now

        if token_row.expires_at <= now:
            self.refresh_tokens.revoke_token(
                tenant_id=tenant_id,
                token=token_row,
                reason="expired",
            )
            self.db.commit()
            raise ApiError(
                code="REFRESH_TOKEN_EXPIRED",
                message="Refresh token is expired.",
                status_code=401,
            )

        user = self.users.get_by_id(tenant_id, token_row.user_id)
        if user is None or not user.is_active:
            self.refresh_tokens.revoke_family(
                tenant_id=tenant_id,
                token_family_id=token_row.token_family_id,
                reason="user_inactive_or_deleted",
            )
            self.db.commit()
            raise ApiError(
                code="AUTH_USER_NOT_ACTIVE",
                message="User account is not active.",
                status_code=401,
            )

        role_names = self._effective_role_names_for_user(user=user)
        if not role_names:
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message="User has no assigned roles.",
                status_code=403,
            )

        self.refresh_tokens.mark_rotated(tenant_id=tenant_id, token=token_row)

        new_raw_refresh_token = self._mint_refresh_token(tenant_id=tenant_id)
        new_token_row = RefreshToken(
            id=generate_uuid7_with_fallback(),
            tenant_id=tenant_id,
            user_id=user.id,
            token_hash=hash_refresh_token(
                new_raw_refresh_token,
                self.settings.refresh_token_hash_secret,
            ),
            token_family_id=token_row.token_family_id,
            expires_at=self._refresh_expiry(),
            session_id=session_id,
        )
        self.refresh_tokens.create(new_token_row)

        access_token = create_access_token(
            user_id=user.id,
            tenant_id=tenant_id,
            roles=role_names,
            access_token_version=user.access_token_version,
            session_id=token_row.session_id,
            settings=self.settings,
        )
        self.db.commit()

        return RefreshResult(
            access_token=access_token,
            refresh_token=new_raw_refresh_token,
            expires_in=self.settings.jwt_access_ttl_minutes * 60,
        )

    def logout(self, *, auth: AuthContext, raw_refresh_token: str | None) -> None:
        self._revoke_access_token(auth=auth, reason="logout")

        # The authenticated session ID is authoritative when a browser has
        # lost or omitted its refresh cookie. End that session and its entire
        # refresh family so "Log out" always terminates the current device.
        if auth.session_id is not None:
            set_db_tenant_context(self.db, auth.tenant_id)
            session = (
                self.db.query(AuthSession)
                .filter(
                    AuthSession.id == auth.session_id,
                    AuthSession.tenant_id == auth.tenant_id,
                    AuthSession.user_id == auth.user_id,
                )
                .with_for_update()
                .first()
            )
            if session is not None and session.revoked_at is None:
                self.refresh_tokens.revoke_family(
                    tenant_id=auth.tenant_id,
                    token_family_id=session.token_family_id,
                    reason="logout",
                )
            self.db.commit()
            return

        if raw_refresh_token is None:
            return

        tenant_id = self._extract_tenant_from_refresh_token(raw_refresh_token)
        if tenant_id != auth.tenant_id:
            raise ApiError(
                code="TENANT_SCOPE_MISMATCH",
                message="Refresh token tenant does not match authenticated tenant.",
                status_code=403,
            )

        token_hash = hash_refresh_token(
            raw_refresh_token,
            self.settings.refresh_token_hash_secret,
        )
        token_row = self.refresh_tokens.get_by_hash(tenant_id, token_hash)
        if token_row is None:
            return

        if token_row.user_id != auth.user_id:
            raise ApiError(
                code="FORBIDDEN",
                message="Cannot revoke another user's refresh token.",
                status_code=403,
            )

        self.refresh_tokens.revoke_token(
            tenant_id=tenant_id,
            token=token_row,
            reason="logout",
        )
        if token_row.session_id is not None:
            session = self.db.get(AuthSession, token_row.session_id)
            if session is not None and session.user_id == auth.user_id:
                session.revoked_at = datetime.now(tz=UTC)
                session.revocation_reason = "logout"
        self.db.commit()

    def logout_all(self, *, auth: AuthContext) -> None:
        """Invalidate all current access tokens and revoke all refresh tokens for the user."""
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(
                code="USER_NOT_FOUND",
                message="User not found.",
                status_code=404,
            )

        invalidated_at = datetime.now(tz=UTC)
        user.access_token_version += 1
        user.updated_at = invalidated_at
        self._revoke_access_token(auth=auth, reason="logout_all")
        self.refresh_tokens.revoke_all_for_user(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            reason="logout_all",
        )
        set_db_tenant_context(self.db, auth.tenant_id)
        self.db.query(AuthSession).filter(
            # RLS is an independent guard; keep the ORM predicate as well.
            AuthSession.tenant_id == auth.tenant_id,
            AuthSession.user_id == auth.user_id,
            AuthSession.revoked_at.is_(None),
        ).update(
            {
                AuthSession.revoked_at: invalidated_at,
                AuthSession.revocation_reason: "logout_all",
            },
            synchronize_session=False,
        )
        self.db.commit()

    def _ensure_user_can_authenticate(self, *, user: User) -> None:
        if not user.is_active:
            raise ApiError(
                code="AUTH_USER_NOT_ACTIVE",
                message="User account is not active.",
                status_code=401,
            )
        if user.locked_until is not None and user.locked_until > datetime.now(tz=UTC):
            raise ApiError(
                code="AUTH_USER_LOCKED",
                message="User account is temporarily locked.",
                status_code=423,
            )

    def _effective_role_names_for_user(
        self,
        *,
        user: User,
        tenant_id: uuid.UUID | None = None,
    ) -> frozenset[str]:
        resolved_tenant_id = tenant_id or getattr(user, "tenant_id", None)
        if resolved_tenant_id is None:
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message="User tenant scope is unavailable for role resolution.",
                status_code=500,
            )
        role_names = canonicalize_role_names(
            self.roles.get_role_names_for_user(resolved_tenant_id, user.id)
        )
        return role_names

    def _mint_refresh_token(self, *, tenant_id: uuid.UUID) -> str:
        opaque_part = generate_secure_token(64)
        return f"{tenant_id}.{opaque_part}"

    def _extract_tenant_from_refresh_token(self, raw_refresh_token: str) -> uuid.UUID:
        parts = raw_refresh_token.split(".", maxsplit=1)
        if len(parts) != 2:
            raise ApiError(
                code="INVALID_REFRESH_TOKEN",
                message="Refresh token format is invalid.",
                status_code=401,
            )

        tenant_part, opaque = parts
        if len(opaque) < 32:
            raise ApiError(
                code="INVALID_REFRESH_TOKEN",
                message="Refresh token format is invalid.",
                status_code=401,
            )

        try:
            return uuid.UUID(tenant_part)
        except ValueError as exc:
            raise ApiError(
                code="INVALID_REFRESH_TOKEN",
                message="Refresh token format is invalid.",
                status_code=401,
            ) from exc

    def _refresh_expiry(self) -> datetime:
        return datetime.now(tz=UTC) + timedelta(days=self.settings.jwt_refresh_ttl_days)

    def _denylist_access_token(self, token_id: str) -> None:
        """Add a JTI to the Redis denylist with TTL matching access token lifetime."""
        try:
            from app.system.services.cache_service import (
                get_redis_client,
            )  # noqa: PLC0415

            rc = get_redis_client()
            ttl = self.settings.jwt_access_ttl_minutes * 60 + 30  # small buffer
            rc.setex(f"jwt:deny:{token_id}", ttl, "1")
        except Exception:  # noqa: BLE001
            logger.warning("Failed to add JTI to denylist", exc_info=True)

    def _revoke_access_token(self, *, auth: AuthContext, reason: str) -> None:
        if not self.revoked_access_tokens.exists(
            tenant_id=auth.tenant_id,
            token_id=auth.token_id,
        ):
            self.revoked_access_tokens.create(
                RevokedAccessToken(
                    id=generate_uuid7_with_fallback(),
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    token_id=auth.token_id,
                    reason=reason,
                    expires_at=datetime.now(tz=UTC)
                    + timedelta(minutes=self.settings.jwt_access_ttl_minutes, seconds=30),
                )
            )
        self._denylist_access_token(auth.token_id)

    def _totp_crypto(self) -> ProviderSecretCrypto:
        effective_settings = self.settings.model_copy(
            update={
                "provider_secret_active_kid": self.settings.effective_totp_secret_active_kid,
                "provider_secret_keyring_json": self.settings.effective_totp_secret_keyring_json,
            }
        )
        return ProviderSecretCrypto(settings=effective_settings)
