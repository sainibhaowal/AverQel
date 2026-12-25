"""AuthService login, refresh, logout, and sessions (13 methods)."""

from __future__ import annotations

from app.auth.services.service._base import AuthServiceMixinBase
from app.auth.services.service.constants import (
    UTC,
    Any,
    ApiError,
    AuditService,
    AuthContext,
    AuthSession,
    CollectionPermission,
    Comment,
    Conversation,
    Document,
    ExportAccountPayload,
    LoginResult,
    PinnedFinding,
    Query,
    RefreshToken,
    StorageCleanupJob,
    StorageQuotaService,
    StorageService,
    SupportTicketAttachment,
    Tenant,
    User,
    UserRole,
    _device_label_from_user_agent,
    _generate_collection_code,
    _normalized_device_id,
    canonicalize_role_names,
    create_access_token,
    datetime,
    delete,
    func,
    generate_uuid7_with_fallback,
    hash_password,
    hash_refresh_token,
    is_platform_admin_email,
    logger,
    resolve_storage_plan,
    select,
    set_db_tenant_context,
    uuid,
    validate_password_policy,
    verify_password,
)


class LoginSessionsMixin(AuthServiceMixinBase):
    def _create_auth_session(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        device_id: str | None = None,
        device_label: str | None = None,
        user_agent: str | None = None,
        ip_hash: str | None = None,
        mfa_verified: bool = False,
    ) -> AuthSession:
        set_db_tenant_context(self.db, tenant_id)
        session = AuthSession(
            tenant_id=tenant_id,
            user_id=user_id,
            token_family_id=generate_uuid7_with_fallback(),
            device_id=_normalized_device_id(device_id),
            label=(device_label or _device_label_from_user_agent(user_agent)).strip()[:128]
            or "Browser",
            user_agent=user_agent[:512] if user_agent else None,
            ip_hash=ip_hash,
            mfa_verified_at=datetime.now(tz=UTC) if mfa_verified else None,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def login(
        self,
        *,
        tenant_id: uuid.UUID | None = None,
        email: str,
        password: str,
        device_id: str | None = None,
        device_label: str | None = None,
        user_agent: str | None = None,
        ip_hash: str | None = None,
    ) -> LoginResult:
        normalized_email = email.strip().lower()
        if not normalized_email or not password:
            raise ApiError(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        user: User | None
        resolved_tenant_id = tenant_id

        if resolved_tenant_id is None:
            user = self.users.get_by_email_global(normalized_email)
            if user is not None:
                resolved_tenant_id = user.tenant_id
        else:
            user = self.users.get_by_email(resolved_tenant_id, normalized_email)

        if user is None or resolved_tenant_id is None:
            self.audit.write_event(
                tenant_id=None,
                action="auth.login.failed",
                resource_type="auth",
                actor_user_id=None,
                status="failure",
                details={"auth_method": "password", "failure_reason": "invalid_credentials"},
            )
            self.db.commit()
            raise ApiError(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        self._ensure_bootstrap_admin_role(user=user)

        try:
            self._ensure_user_can_authenticate(user=user)
        except ApiError as exc:
            self._record_auth_failure(
                user=user, auth_method="password", failure_reason=exc.code.lower()
            )
            raise

        if not verify_password(password, user.password_hash):
            previous_locked_until = user.locked_until
            self.users.register_failed_login(
                tenant_id=resolved_tenant_id,
                user=user,
                max_failed_attempts=self.settings.auth_max_failed_attempts,
                lockout_minutes=self.settings.auth_lockout_minutes,
            )
            self.audit.write_event(
                tenant_id=resolved_tenant_id,
                action="auth.login.failed",
                resource_type="auth",
                actor_user_id=user.id,
                status="failure",
                details={"auth_method": "password", "failure_reason": "invalid_credentials"},
            )
            now = datetime.now(tz=UTC)
            if (
                user.locked_until is not None
                and user.locked_until > now
                and (previous_locked_until is None or previous_locked_until <= now)
            ):
                self.audit.write_event(
                    tenant_id=resolved_tenant_id,
                    action="auth.login.lockout",
                    resource_type="auth",
                    actor_user_id=user.id,
                    status="locked",
                    details={
                        "auth_method": "password",
                        "failure_reason": "maximum_failed_attempts",
                    },
                )
            self.db.commit()
            raise ApiError(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        role_names = self._effective_role_names_for_user(
            user=user,
            tenant_id=resolved_tenant_id,
        )
        if not role_names:
            self._record_auth_failure(
                user=user,
                auth_method="password",
                failure_reason="role_assignment_required",
            )
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message="User has no assigned roles.",
                status_code=403,
            )

        # If 2FA is enabled, return a short-lived pending token instead of full tokens.
        if user.totp_enabled:
            pending_token = self._mint_pending_2fa_token(
                user_id=user.id,
                tenant_id=resolved_tenant_id,
                device_id=device_id,
                device_label=device_label,
                auth_method="password",
            )
            self.db.commit()
            return LoginResult(
                user=user,
                roles=sorted(role_names),
                requires_2fa=True,
                pending_token=pending_token,
            )

        self.users.register_successful_login(tenant_id=resolved_tenant_id, user=user)
        session = self._create_auth_session(
            tenant_id=resolved_tenant_id,
            user_id=user.id,
            device_id=device_id,
            device_label=device_label,
            user_agent=user_agent,
            ip_hash=ip_hash,
            mfa_verified=False,
        )
        access_token = create_access_token(
            user_id=user.id,
            tenant_id=resolved_tenant_id,
            roles=role_names,
            access_token_version=user.access_token_version,
            session_id=session.id,
            settings=self.settings,
        )

        raw_refresh_token = self._mint_refresh_token(tenant_id=resolved_tenant_id)
        hashed_refresh_token = hash_refresh_token(
            raw_refresh_token,
            self.settings.refresh_token_hash_secret,
        )
        refresh_token_row = RefreshToken(
            id=generate_uuid7_with_fallback(),
            tenant_id=resolved_tenant_id,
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
        )

    def register(
        self,
        *,
        tenant_id: uuid.UUID | None = None,
        email: str,
        password: str,
        registration_method: str = "password",
        email_verified: bool = False,
        provider: str | None = None,
    ) -> User:
        normalized_email = email.strip().lower()
        if not normalized_email or "@" not in normalized_email:
            raise ApiError(
                code="INVALID_EMAIL",
                message="Email format is invalid.",
                status_code=400,
            )
        if not password or not password.strip():
            raise ApiError(
                code="INVALID_PASSWORD",
                message="Password must not be empty.",
                status_code=400,
            )
        try:
            validate_password_policy(password)
        except ValueError as exc:
            raise ApiError(
                code="INVALID_PASSWORD",
                message=str(exc),
                status_code=400,
            ) from exc

        if self.users.get_by_email_global(normalized_email):
            raise ApiError(
                code="USER_ALREADY_EXISTS",
                message="A user with this email already exists in the system.",
                status_code=409,
            )

        now = datetime.now(tz=UTC)

        if tenant_id is None:
            tenant_id = generate_uuid7_with_fallback()
            new_tenant = Tenant(
                id=tenant_id,
                name=f"Workspace for {normalized_email}",
                created_at=now,
                updated_at=now,
            )
            self.tenants.create(new_tenant)
            self.db.flush()

        password_hash = hash_password(password)
        collection_code = _generate_collection_code()
        while self.users.get_by_collection_code_global(collection_code) is not None:
            collection_code = _generate_collection_code()

        user = User(
            id=generate_uuid7_with_fallback(),
            tenant_id=tenant_id,
            email=normalized_email,
            collection_code=collection_code,
            password_hash=password_hash,
            is_active=True,
            failed_login_attempts=0,
            created_at=now,
            updated_at=now,
        )
        self.users.create(user)

        self._assign_initial_role(user=user)
        initial_roles = (
            ("admin",)
            if self._is_bootstrap_super_admin_email(user.email)
            else (self._beta_role_name(),)
        )
        StorageQuotaService(self.db).ensure_allocation(
            tenant_id=user.tenant_id,
            requested_plan=resolve_storage_plan(initial_roles),
        )

        registration_details: dict[str, object] = {
            "registration_method": registration_method,
            "email_verified": bool(email_verified),
        }
        if provider:
            registration_details["provider"] = provider.strip().lower()[:64]
        self.audit.write_event(
            tenant_id=user.tenant_id,
            action="auth.register",
            resource_type="auth",
            actor_user_id=user.id,
            details=registration_details,
        )
        if email_verified:
            self.audit.write_event(
                tenant_id=user.tenant_id,
                action="auth.email_verified",
                resource_type="auth",
                actor_user_id=user.id,
                details={
                    "verification_method": registration_method,
                    **({"provider": provider.strip().lower()[:64]} if provider else {}),
                },
            )

        self.db.commit()
        return user

    def _beta_role_name(self) -> str:
        """Default role for non-admin registrations (config-driven beta grant)."""
        if getattr(self.settings, "beta_free_editor_enabled", False):
            return "editor"
        return "user"

    def _assign_initial_role(self, *, user: User) -> None:
        role_name = (
            "admin" if self._is_bootstrap_super_admin_email(user.email) else self._beta_role_name()
        )
        self._replace_user_roles(tenant_id=user.tenant_id, user_id=user.id, role_name=role_name)

    def complete_external_login(
        self,
        *,
        user: User,
        device_id: str | None = None,
        device_label: str | None = None,
        user_agent: str | None = None,
        ip_hash: str | None = None,
    ) -> LoginResult:
        """Issue the same session/2FA result as password login for a verified identity."""
        self._ensure_bootstrap_admin_role(user=user)
        try:
            self._ensure_user_can_authenticate(user=user)
        except ApiError as exc:
            self._record_auth_failure(
                user=user, auth_method="oauth", failure_reason=exc.code.lower()
            )
            raise
        role_names = self._effective_role_names_for_user(user=user, tenant_id=user.tenant_id)
        if not role_names:
            self._record_auth_failure(
                user=user,
                auth_method="oauth",
                failure_reason="role_assignment_required",  # gitleaks:allow -- static audit code
            )
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message="User has no assigned roles.",
                status_code=403,
            )
        if user.totp_enabled:
            pending_token = self._mint_pending_2fa_token(
                user_id=user.id,
                tenant_id=user.tenant_id,
                device_id=device_id,
                device_label=device_label or _device_label_from_user_agent(user_agent),
                auth_method="oauth",
            )
            self.db.commit()
            return LoginResult(
                user=user,
                roles=sorted(role_names),
                requires_2fa=True,
                pending_token=pending_token,
            )

        self.users.register_successful_login(tenant_id=user.tenant_id, user=user)
        session = self._create_auth_session(
            tenant_id=user.tenant_id,
            user_id=user.id,
            device_id=device_id,
            device_label=device_label,
            user_agent=user_agent,
            ip_hash=ip_hash,
            mfa_verified=False,
        )
        access_token = create_access_token(
            user_id=user.id,
            tenant_id=user.tenant_id,
            roles=role_names,
            access_token_version=user.access_token_version,
            session_id=session.id,
            settings=self.settings,
        )
        raw_refresh_token = self._mint_refresh_token(tenant_id=user.tenant_id)
        self.refresh_tokens.create(
            RefreshToken(
                id=generate_uuid7_with_fallback(),
                tenant_id=user.tenant_id,
                user_id=user.id,
                token_hash=hash_refresh_token(
                    raw_refresh_token, self.settings.refresh_token_hash_secret
                ),
                token_family_id=session.token_family_id,
                expires_at=self._refresh_expiry(),
                session_id=session.id,
            )
        )
        self.db.commit()
        return LoginResult(
            user=user,
            roles=sorted(role_names),
            access_token=access_token,
            refresh_token=raw_refresh_token,
            expires_in=self.settings.jwt_access_ttl_minutes * 60,
        )

    def _ensure_bootstrap_admin_role(self, *, user: User) -> None:
        if not self._is_bootstrap_super_admin_email(user.email):
            return

        current_roles = canonicalize_role_names(
            self.roles.get_role_names_for_user(user.tenant_id, user.id)
        )
        if "admin" in current_roles:
            return

        admin_role = self.roles.get_by_name("admin")
        if admin_role is None:
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message="Required role 'admin' is not configured.",
                status_code=500,
            )
        self.db.add(
            UserRole(
                tenant_id=user.tenant_id,
                user_id=user.id,
                role_id=admin_role.id,
            )
        )
        self.db.flush()

    def _replace_user_roles(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        role_name: str,
    ) -> None:
        role = self.roles.get_by_name(role_name)
        if role is None:
            raise ApiError(
                code="ROLE_ASSIGNMENT_REQUIRED",
                message=f"Required role '{role_name}' is not configured.",
                status_code=500,
            )

        self.db.execute(
            delete(UserRole).where(
                UserRole.tenant_id == tenant_id,
                UserRole.user_id == user_id,
            )
        )
        self.db.flush()
        self.db.add(
            UserRole(
                tenant_id=tenant_id,
                user_id=user_id,
                role_id=role.id,
            )
        )

    def _is_bootstrap_super_admin_email(self, email: str) -> bool:
        return is_platform_admin_email(email, self.settings.bootstrap_super_admin_emails)

    def change_password(
        self,
        *,
        auth: AuthContext,
        current_password: str,
        new_password: str,
    ) -> None:
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(
                code="USER_NOT_FOUND",
                message="User not found.",
                status_code=404,
            )

        if not verify_password(current_password, user.password_hash):
            raise ApiError(
                code="INVALID_PASSWORD",
                message="Current password is incorrect.",
                status_code=400,
            )

        if not new_password or not new_password.strip():
            raise ApiError(
                code="INVALID_PASSWORD",
                message="New password must not be empty.",
                status_code=400,
            )
        try:
            validate_password_policy(new_password)
        except ValueError as exc:
            raise ApiError(
                code="INVALID_PASSWORD",
                message=str(exc),
                status_code=400,
            ) from exc

        if verify_password(new_password, user.password_hash):
            raise ApiError(
                code="INVALID_PASSWORD",
                message="New password must be different from the current password.",
                status_code=400,
            )

        user.password_hash = hash_password(new_password)
        user.updated_at = datetime.now(tz=UTC)
        self.db.commit()

    def get_account_activity(
        self,
        *,
        auth: AuthContext,
        limit: int = 50,
    ) -> list[Any]:
        return AuditService(self.db).repo.list_for_actor(
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
            limit=max(1, min(limit, 200)),
        )

    def export_account_data(self, *, auth: AuthContext) -> ExportAccountPayload:
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(
                code="USER_NOT_FOUND",
                message="User not found.",
                status_code=404,
            )

        counts = {
            "documents": self._count_statement(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.tenant_id == auth.tenant_id,
                    Document.uploaded_by_user_id == auth.user_id,
                )
            ),
            "queries": self._count_statement(
                select(func.count())
                .select_from(Query)
                .where(
                    Query.tenant_id == auth.tenant_id,
                    Query.user_id == auth.user_id,
                )
            ),
            "conversations": self._count_statement(
                select(func.count())
                .select_from(Conversation)
                .where(
                    Conversation.tenant_id == auth.tenant_id,
                    Conversation.user_id == auth.user_id,
                )
            ),
            "comments": self._count_statement(
                select(func.count())
                .select_from(Comment)
                .where(
                    Comment.tenant_id == auth.tenant_id,
                    Comment.user_id == auth.user_id,
                )
            ),
            "pinned_findings": self._count_statement(
                select(func.count())
                .select_from(PinnedFinding)
                .where(
                    PinnedFinding.tenant_id == auth.tenant_id,
                    PinnedFinding.user_id == auth.user_id,
                )
            ),
            "collections_access": self._count_statement(
                select(func.count())
                .select_from(CollectionPermission)
                .where(CollectionPermission.user_id == auth.user_id)
            ),
        }

        return {
            "account": {
                "user_id": str(user.id),
                "tenant_id": str(user.tenant_id),
                "email": user.email,
                "roles": sorted(self.roles.get_role_names_for_user(auth.tenant_id, user.id)),
                "status": "active" if user.is_active else "disabled",
                "totp_enabled": bool(user.totp_enabled),
                "created_at": user.created_at,
                "last_login_at": user.last_login_at,
            },
            "workspace_counts": counts,
            "recent_activity": self.get_account_activity(auth=auth, limit=50),
        }

    def delete_own_account(
        self,
        *,
        auth: AuthContext,
        raw_refresh_token: str | None,
        password: str,
    ) -> None:
        user = self.users.get_by_id(auth.tenant_id, auth.user_id)
        if user is None:
            raise ApiError(
                code="USER_NOT_FOUND",
                message="User not found.",
                status_code=404,
            )
        if self._is_bootstrap_super_admin_email(user.email):
            raise ApiError(
                code="FORBIDDEN",
                message="The protected owner account cannot delete itself from the app.",
                status_code=403,
            )
        if not verify_password(password, user.password_hash):
            raise ApiError(
                code="INVALID_PASSWORD",
                message="Password is incorrect. Account was not deleted.",
                status_code=400,
            )

        if raw_refresh_token:
            self.refresh_tokens.revoke_by_raw_token(
                tenant_id=auth.tenant_id,
                raw_refresh_token=raw_refresh_token,
                hash_secret=self.settings.refresh_token_hash_secret,
            )

        self.refresh_tokens.revoke_all_for_user(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            reason="self_deleted",
        )
        storage = StorageService(self.settings)
        objects = list(
            self.db.execute(
                select(Document.storage_bucket, Document.storage_object_key).where(
                    Document.tenant_id == auth.tenant_id,
                    Document.uploaded_by_user_id == auth.user_id,
                )
            ).all()
        )
        attachment_objects = list(
            self.db.execute(
                select(
                    SupportTicketAttachment.storage_bucket, SupportTicketAttachment.storage_key
                ).where(
                    SupportTicketAttachment.tenant_id == auth.tenant_id,
                    SupportTicketAttachment.uploaded_by_user_id == auth.user_id,
                )
            ).all()
        )
        for bucket, object_key in objects:
            try:
                storage.delete_object(
                    bucket=str(bucket), object_key=str(object_key), raise_on_error=True
                )
            except Exception:  # noqa: BLE001
                cleanup_job = StorageCleanupJob(
                    tenant_id=auth.tenant_id,
                    owner_user_id=auth.user_id,
                    bucket=str(bucket),
                    object_key=str(object_key),
                    last_error="document_storage_delete_failed",
                )
                self.db.add(cleanup_job)
                logger.warning(
                    "Self-account document cleanup was queued after storage deletion failed.",
                )
        for bucket, object_key in attachment_objects:
            try:
                storage.delete_tenant_object(
                    tenant_id=auth.tenant_id,
                    bucket=str(bucket),
                    object_key=str(object_key),
                    raise_on_error=True,
                )
            except Exception:  # noqa: BLE001
                self.db.add(
                    StorageCleanupJob(
                        tenant_id=auth.tenant_id,
                        owner_user_id=auth.user_id,
                        bucket=str(bucket),
                        object_key=str(object_key),
                        last_error="support_attachment_storage_delete_failed",
                    )
                )
                logger.warning(
                    "Self-account support attachment cleanup was queued after storage deletion failed.",
                )
        self.db.execute(
            delete(Query).where(
                Query.tenant_id == auth.tenant_id,
                Query.user_id == auth.user_id,
            )
        )
        self.db.execute(
            delete(Document).where(
                Document.tenant_id == auth.tenant_id,
                Document.uploaded_by_user_id == auth.user_id,
            )
        )
        self.users.delete(tenant_id=auth.tenant_id, user=user)
        if self.users.count_by_tenant(auth.tenant_id) == 0:
            tenant = self.tenants.get_by_id(auth.tenant_id)
            if tenant is not None:
                self.tenants.delete(tenant=tenant)
        self.db.commit()
