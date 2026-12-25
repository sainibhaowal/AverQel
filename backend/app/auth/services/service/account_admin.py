"""AuthService account export, erasure, and user helpers (12 methods)."""

from __future__ import annotations

from app.auth.services.service._base import AuthServiceMixinBase
from app.auth.services.service.constants import (
    _TOTP_BACKUP_CODE_COUNT,
    _TOTP_BACKUP_CODE_LENGTH,
    UTC,
    Any,
    ApiError,
    AuthContext,
    AuthSession,
    LoginResult,
    ProviderSecretCryptoError,
    RefreshToken,
    TotpSetupResult,
    User,
    create_access_token,
    datetime,
    generate_uuid7_with_fallback,
    hash_refresh_token,
    hashlib,
    json,
    pyotp,
    secrets,
    set_db_tenant_context,
    timedelta,
    urlsafe_b64decode,
    urlsafe_b64encode,
    uuid,
    verify_password,
)


class AccountAdminMixin(AuthServiceMixinBase):
    @staticmethod
    def _totp_aad(*, tenant_id: uuid.UUID, user_id: uuid.UUID) -> bytes:
        return f"{tenant_id}:{user_id}:totp".encode()

    def _encrypt_totp_secret(self, *, user: User, secret: str) -> str:
        encrypted = self._totp_crypto().encrypt(
            secret,
            aad=self._totp_aad(tenant_id=user.tenant_id, user_id=user.id),
        )
        payload = {
            "v": 1,
            "kid": encrypted.kid,
            "nonce": urlsafe_b64encode(encrypted.nonce).decode("utf-8"),
            "ciphertext": urlsafe_b64encode(encrypted.ciphertext).decode("utf-8"),
        }
        return json.dumps(payload, separators=(",", ":"))

    def _decrypt_totp_secret(self, *, user: User) -> str:
        if not user.totp_secret:
            raise ApiError(
                code="2FA_NOT_SETUP",
                message="Two-factor authentication is not configured for this account.",
                status_code=400,
            )

        try:
            payload = json.loads(user.totp_secret)
        except json.JSONDecodeError:
            return user.totp_secret

        if not isinstance(payload, dict) or payload.get("v") != 1:
            return user.totp_secret

        try:
            nonce = urlsafe_b64decode(str(payload["nonce"]).encode("utf-8"))
            ciphertext = urlsafe_b64decode(str(payload["ciphertext"]).encode("utf-8"))
            plaintext = self._totp_crypto().decrypt(
                nonce=nonce,
                ciphertext=ciphertext,
                kid=str(payload["kid"]),
                aad=self._totp_aad(tenant_id=user.tenant_id, user_id=user.id),
            )
        except (KeyError, ValueError, ProviderSecretCryptoError) as exc:
            raise ApiError(
                code="2FA_SECRET_UNAVAILABLE",
                message="Two-factor authentication secret could not be loaded.",
                status_code=500,
            ) from exc
        return str(plaintext.decode("utf-8"))

    def _mint_pending_2fa_token(
        self,
        *,
        user_id: uuid.UUID,
        tenant_id: uuid.UUID,
        device_id: str | None = None,
        device_label: str | None = None,
        auth_method: str = "password",
    ) -> str:
        import jwt as pyjwt  # noqa: PLC0415

        now = datetime.now(tz=UTC)
        payload = {
            "sub": str(user_id),
            "tenant_id": str(tenant_id),
            "type": "2fa_pending",
            "jti": str(generate_uuid7_with_fallback()),
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "iss": self.settings.jwt_issuer,
            "aud": self.settings.jwt_audience,
            "auth_method": auth_method,
        }
        if device_id:
            payload["device_id"] = device_id
        if device_label:
            payload["device_label"] = device_label[:128]
        return pyjwt.encode(payload, self.settings.jwt_secret, algorithm="HS256")

    def _decode_pending_2fa_token(self, token: str) -> dict[str, Any]:
        import jwt as pyjwt  # noqa: PLC0415

        try:
            claims = pyjwt.decode(
                token,
                self.settings.jwt_secret,
                algorithms=["HS256"],
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_audience,
            )
        except pyjwt.ExpiredSignatureError as exc:
            raise ApiError(
                code="2FA_TOKEN_EXPIRED",
                message="Two-factor authentication token has expired. Please log in again.",
                status_code=401,
            ) from exc
        except pyjwt.InvalidTokenError as exc:
            raise ApiError(
                code="INVALID_2FA_TOKEN",
                message="Invalid two-factor authentication token.",
                status_code=401,
            ) from exc

        if claims.get("type") != "2fa_pending":
            raise ApiError(
                code="INVALID_2FA_TOKEN",
                message="Invalid two-factor authentication token.",
                status_code=401,
            )
        return claims

    def verify_totp_login(
        self,
        *,
        pending_token: str,
        code: str,
        device_id: str | None = None,
        device_label: str | None = None,
        user_agent: str | None = None,
        ip_hash: str | None = None,
    ) -> LoginResult:
        """Complete login after 2FA challenge."""
        claims = self._decode_pending_2fa_token(pending_token)
        user_id = uuid.UUID(claims["sub"])
        tenant_id = uuid.UUID(claims["tenant_id"])
        device_id = device_id or claims.get("device_id")
        device_label = device_label or claims.get("device_label")

        user = self.users.get_by_id(tenant_id, user_id)
        if user is None or not user.is_active:
            raise ApiError(
                code="USER_NOT_FOUND",
                message="User not found or inactive.",
                status_code=401,
            )

        if not user.totp_enabled or not user.totp_secret:
            raise ApiError(
                code="2FA_NOT_ENABLED",
                message="Two-factor authentication is not enabled for this account.",
                status_code=400,
            )

        totp = pyotp.TOTP(self._decrypt_totp_secret(user=user))
        mfa_method = "totp"
        if not totp.verify(code, valid_window=1):
            # Try backup codes
            if not self._use_backup_code(user, code):
                self._record_auth_failure(
                    user=user,
                    auth_method=str(claims.get("auth_method") or "password"),
                    failure_reason="invalid_second_factor",
                )
                raise ApiError(
                    code="INVALID_TOTP_CODE",
                    message="Invalid two-factor authentication code.",
                    status_code=401,
                )
            mfa_method = "backup_code"

        role_names = self.roles.get_role_names_for_user(tenant_id, user.id)
        if not role_names:
            self._record_auth_failure(
                user=user,
                auth_method=str(claims.get("auth_method") or "password"),
                failure_reason="role_assignment_required",
            )
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message="User has no assigned roles.",
                status_code=403,
            )

        self.users.register_successful_login(tenant_id=tenant_id, user=user)
        session = self._create_auth_session(
            tenant_id=tenant_id,
            user_id=user.id,
            device_id=device_id,
            device_label=device_label,
            user_agent=user_agent,
            ip_hash=ip_hash,
            mfa_verified=True,
        )
        access_token = create_access_token(
            user_id=user.id,
            tenant_id=tenant_id,
            roles=role_names,
            access_token_version=user.access_token_version,
            session_id=session.id,
            settings=self.settings,
        )

        raw_refresh_token = self._mint_refresh_token(tenant_id=tenant_id)
        hashed_refresh_token = hash_refresh_token(
            raw_refresh_token,
            self.settings.refresh_token_hash_secret,
        )
        refresh_token_row = RefreshToken(
            id=generate_uuid7_with_fallback(),
            tenant_id=tenant_id,
            user_id=user.id,
            token_hash=hashed_refresh_token,
            token_family_id=session.token_family_id,
            expires_at=self._refresh_expiry(),
            session_id=session.id,
        )
        self.refresh_tokens.create(refresh_token_row)
        self.db.commit()

        return LoginResult(
            user=user,
            roles=sorted(role_names),
            access_token=access_token,
            refresh_token=raw_refresh_token,
            expires_in=self.settings.jwt_access_ttl_minutes * 60,
            mfa_verified=True,
            mfa_method=mfa_method,
        )

    def _record_auth_failure(
        self,
        *,
        user: User,
        auth_method: str,
        failure_reason: str,
    ) -> None:
        self.audit.write_event(
            tenant_id=user.tenant_id,
            action="auth.login.failed",
            resource_type="auth",
            actor_user_id=user.id,
            status="failure",
            details={
                "auth_method": auth_method,
                "failure_reason": failure_reason[:64],
            },
        )
        self.db.commit()

    def setup_totp(self, *, auth: AuthContext) -> TotpSetupResult:
        """Generate a new TOTP secret (does NOT enable 2FA yet)."""
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        if user.totp_enabled:
            raise ApiError(
                code="2FA_ALREADY_ENABLED",
                message="Two-factor authentication is already enabled. Disable it first.",
                status_code=409,
            )

        secret = pyotp.random_base32()
        user.totp_secret = self._encrypt_totp_secret(user=user, secret=secret)
        user.totp_enabled = False
        user.updated_at = datetime.now(tz=UTC)
        self.db.commit()

        provisioning_uri = pyotp.TOTP(secret).provisioning_uri(
            name=user.email,
            issuer_name="AverQel",
        )

        return TotpSetupResult(secret=secret, provisioning_uri=provisioning_uri)

    def confirm_totp(self, *, auth: AuthContext, code: str) -> list[str]:
        """Verify the TOTP code works and activate 2FA. Returns backup codes."""
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        if user.totp_enabled:
            raise ApiError(
                code="2FA_ALREADY_ENABLED",
                message="Two-factor authentication is already active.",
                status_code=409,
            )

        if not user.totp_secret:
            raise ApiError(
                code="2FA_NOT_SETUP",
                message="Call /auth/2fa/setup first to generate a TOTP secret.",
                status_code=400,
            )

        totp = pyotp.TOTP(self._decrypt_totp_secret(user=user))
        if not totp.verify(code, valid_window=1):
            raise ApiError(
                code="INVALID_TOTP_CODE",
                message="Invalid TOTP code. Ensure your authenticator app clock is synced.",
                status_code=400,
            )

        # Generate backup codes
        raw_codes = [
            secrets.token_hex(_TOTP_BACKUP_CODE_LENGTH // 2) for _ in range(_TOTP_BACKUP_CODE_COUNT)
        ]
        hashed_codes = [hashlib.sha256(c.encode()).hexdigest() for c in raw_codes]
        user.totp_backup_codes = json.dumps(hashed_codes)
        user.totp_enabled = True
        user.updated_at = datetime.now(tz=UTC)
        if auth.session_id is not None:
            set_db_tenant_context(self.db, auth.tenant_id)
            session = (
                self.db.query(AuthSession)
                .filter(
                    AuthSession.id == auth.session_id,
                    AuthSession.tenant_id == auth.tenant_id,
                    AuthSession.user_id == auth.user_id,
                    AuthSession.revoked_at.is_(None),
                )
                .with_for_update()
                .first()
            )
            if session is not None:
                # The current session has just completed a fresh TOTP challenge.
                session.mfa_verified_at = datetime.now(tz=UTC)
        self.db.commit()

        return raw_codes

    def disable_totp(self, *, auth: AuthContext, password: str) -> None:
        """Disable 2FA after verifying the user's password."""
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        if self.settings.platform_admin_mfa_required and self._is_bootstrap_super_admin_email(
            user.email
        ):
            raise ApiError(
                code="ADMIN_MFA_REQUIRED",
                message="Two-factor authentication cannot be disabled for the platform administrator.",
                status_code=403,
            )

        if not user.totp_enabled:
            raise ApiError(
                code="2FA_NOT_ENABLED",
                message="Two-factor authentication is not currently enabled.",
                status_code=400,
            )

        if not verify_password(password, user.password_hash):
            raise ApiError(
                code="INVALID_PASSWORD",
                message="Password is incorrect.",
                status_code=400,
            )

        user.totp_secret = None
        user.totp_enabled = False
        user.totp_backup_codes = None
        user.updated_at = datetime.now(tz=UTC)
        self.db.commit()

    def _use_backup_code(self, user: User, code: str) -> bool:
        """Try to match and consume a backup code. Returns True on success."""
        if not user.totp_backup_codes:
            return False

        try:
            hashed_codes: list[str] = json.loads(user.totp_backup_codes)
        except (json.JSONDecodeError, TypeError):
            return False

        code_hash = hashlib.sha256(code.strip().encode()).hexdigest()
        if code_hash not in hashed_codes:
            return False

        hashed_codes.remove(code_hash)
        user.totp_backup_codes = json.dumps(hashed_codes) if hashed_codes else None
        user.updated_at = datetime.now(tz=UTC)
        return True

    def _count_statement(self, statement: Any) -> int:
        return int(self.db.execute(statement).scalar_one() or 0)
