from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from typing import cast

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.models.session import AuthSession
from app.auth.rbac import require_permissions
from app.auth.schemas.auth import (
    AccountActivityItem,
    AccountActivityResponse,
    AuthSessionResponse,
    AuthUserResponse,
    ChangePasswordRequest,
    CookiePreferencesRequest,
    CookiePreferencesResponse,
    DeleteAccountRequest,
    DeleteAccountResponse,
    ExportAccountResponse,
    LoginRequest,
    LogoutResponse,
    OAuthSessionDeviceRequest,
    OAuthTwoFactorRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RefreshResponse,
    RegisterRequest,
    TokenResponse,
    TotpConfirmRequest,
    TotpConfirmResponse,
    TotpDisableRequest,
    TotpSetupResponse,
    TotpVerifyRequest,
    UserRegisterResponse,
)
from app.auth.services.oauth_login_service import (
    OAUTH_2FA_COOKIE,
    OAUTH_STATE_COOKIE,
    OAUTH_STATE_COOKIE_PREFIX,
    OAuthLoginService,
)
from app.auth.services.service import AuthService, LoginResult
from app.auth.tenancy import get_login_tenant_id
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.platform.database.session import get_db, set_db_tenant_context
from app.system.services.audit_service import AuditService
from app.system.services.rate_limit_service import RateLimitService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])
OAUTH_DEVICE_ID_COOKIE = "averqel_oauth_device_id"
_DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def _token_response(result: LoginResult) -> TokenResponse:
    return TokenResponse(
        access_token=result.access_token,
        token_type="bearer",
        expires_in=result.expires_in,
        user=AuthUserResponse(
            user_id=str(result.user.id),
            tenant_id=str(result.user.tenant_id),
            roles=[role for role in result.roles if role],
        ),
    )


def _set_refresh_cookie(
    response: Response, settings: Settings, refresh_token: str
) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        max_age=settings.jwt_refresh_ttl_days * 24 * 60 * 60,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
    )


def _oauth_state_cookie_values(request: Request) -> list[str]:
    """Return current and legacy OAuth state cookies for concurrent login attempts."""
    return [
        value
        for name, value in request.cookies.items()
        if name == OAUTH_STATE_COOKIE or name.startswith(OAUTH_STATE_COOKIE_PREFIX)
    ]


def _clear_oauth_state_cookies(
    response: Response, request: Request, settings: Settings
) -> None:
    cookie_path = f"{settings.api_prefix.rstrip('/')}/auth/oauth"
    for name in request.cookies:
        if name == OAUTH_STATE_COOKIE or name.startswith(OAUTH_STATE_COOKIE_PREFIX):
            response.delete_cookie(name, path=cookie_path)
    response.delete_cookie(OAUTH_DEVICE_ID_COOKIE, path=cookie_path)


def _oauth_error_reason(code: str) -> str:
    if code in {"OAUTH_STATE_INVALID", "OAUTH_CALLBACK_INVALID"}:
        return "retry"
    if code in {"OAUTH_EMAIL_UNVERIFIED", "OAUTH_IDENTITY_INVALID"}:
        return "account"
    if code in {"OAUTH_TOKEN_EXCHANGE_FAILED", "OAUTH_PROFILE_FAILED"}:
        return "provider"
    return "configuration"


def _audit_and_commit(
    *,
    db: Session,
    tenant_id: uuid.UUID | None,
    action: str,
    actor_user_id: uuid.UUID | None,
    details: dict[str, str] | None = None,
    status: str = "success",
) -> None:
    try:
        AuditService(db).write_event(
            tenant_id=tenant_id,
            action=action,
            resource_type="auth",
            actor_user_id=actor_user_id,
            status=status,
            details=details or {},
        )
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.warning(
            "Failed to persist auth audit event.",
            extra={
                "tenant_id": str(tenant_id),
                "actor_user_id": str(actor_user_id) if actor_user_id else None,
                "action": action,
            },
            exc_info=True,
        )


@router.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    tenant_id: uuid.UUID | None = Depends(get_login_tenant_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    limiter = RateLimitService(settings)
    limiter.enforce_auth_login_limit(
        request=request,
        tenant_id=str(tenant_id) if tenant_id is not None else None,
        email=payload.email,
    )

    service = AuthService(db, settings)
    result = service.login(
        tenant_id=tenant_id,
        email=payload.email,
        password=payload.password,
        device_id=payload.device_id,
        device_label=payload.device_label,
        user_agent=request.headers.get("user-agent"),
        ip_hash=None,
    )

    _audit_and_commit(
        db=db,
        tenant_id=result.user.tenant_id,
        action="auth.login.challenge" if result.requires_2fa else "auth.login",
        actor_user_id=result.user.id,
        status="pending" if result.requires_2fa else "success",
        details={
            "auth_method": "password",
            "mfa_verified": str(result.mfa_verified),
            **({"second_factor": result.mfa_method} if result.mfa_method else {}),
        },
    )

    if result.requires_2fa:
        return TokenResponse(
            access_token="",
            token_type="bearer",
            expires_in=0,
            user=AuthUserResponse(
                user_id=str(result.user.id),
                tenant_id=str(result.user.tenant_id),
                roles=[role for role in result.roles if role],
            ),
            requires_2fa=True,
            pending_token=result.pending_token,
        )

    _set_refresh_cookie(response, settings, result.refresh_token)

    return TokenResponse(
        access_token=result.access_token,
        token_type="bearer",
        expires_in=result.expires_in,
        user=AuthUserResponse(
            user_id=str(result.user.id),
            tenant_id=str(result.user.tenant_id),
            roles=[role for role in result.roles if role],
        ),
    )


@router.get("/oauth/{provider}/start")
def oauth_start(
    provider: str,
    request: Request,
    response: Response,
    return_to: str | None = Query(default="/auth/login"),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    service = OAuthLoginService(None, settings)
    raw_device_id = request.cookies.get(OAUTH_DEVICE_ID_COOKIE)
    device_id = (
        raw_device_id
        if raw_device_id and _DEVICE_ID_PATTERN.fullmatch(raw_device_id)
        else None
    )
    url = service.start(
        provider_name=provider,
        response=response,
        return_to=return_to,
        device_id=device_id,
    )
    redirect = RedirectResponse(url=url, status_code=307)
    for header, value in response.headers.items():
        redirect.headers[header] = value
    return redirect


@router.post("/oauth/session-device")
def prepare_oauth_session_device(
    payload: OAuthSessionDeviceRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    """Carry the browser's opaque session ID through the OAuth redirect."""
    response.set_cookie(
        OAUTH_DEVICE_ID_COOKIE,
        payload.device_id,
        max_age=300,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="lax",
        path=f"{settings.api_prefix.rstrip('/')}/auth/oauth",
    )
    return {"success": True}


@router.get("/oauth/{provider}/callback")
def oauth_callback(
    provider: str,
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    service = OAuthLoginService(db, settings)
    try:
        frontend_url = service.frontend_redirect_uri()
    except ApiError:
        frontend_url = "/auth/login"
    if error:
        _audit_and_commit(
            db=db,
            tenant_id=None,
            action="auth.login.cancelled",
            actor_user_id=None,
            status="cancelled",
            details={"auth_method": "oauth", "provider": provider.strip().lower()[:64]},
        )
        redirect = RedirectResponse(
            url=f"{frontend_url}?oauth=error&provider={provider}&reason=cancelled",
            status_code=303,
        )
        _clear_oauth_state_cookies(redirect, request, settings)
        return redirect
    try:
        result = service.authenticate_callback(
            provider_name=provider,
            code=code or "",
            state=state or "",
            state_cookie=request.cookies.get(OAUTH_STATE_COOKIE),
            state_cookies=_oauth_state_cookie_values(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ApiError as exc:
        db.rollback()
        if exc.code.startswith("OAUTH_"):
            _audit_and_commit(
                db=db,
                tenant_id=None,
                action="auth.login.failed",
                actor_user_id=None,
                status="failure",
                details={
                    "auth_method": "oauth",
                    "provider": provider.strip().lower()[:64],
                    "failure_reason": exc.code.lower()[:64],
                },
            )
        logger.warning(
            "OAuth callback rejected.",
            extra={"provider": provider, "error_code": exc.code},
        )
        redirect = RedirectResponse(
            url=f"{frontend_url}?oauth=error&provider={provider}&reason={_oauth_error_reason(exc.code)}",
            status_code=303,
        )
        _clear_oauth_state_cookies(redirect, request, settings)
        return redirect
    redirect = RedirectResponse(
        url=f"{frontend_url}?oauth={'2fa' if result.requires_2fa else 'success'}&provider={provider}",
        status_code=303,
    )
    _audit_and_commit(
        db=db,
        tenant_id=result.user.tenant_id,
        action="auth.login.challenge" if result.requires_2fa else "auth.login",
        actor_user_id=result.user.id,
        status="pending" if result.requires_2fa else "success",
        details={
            "auth_method": "oauth",
            "provider": provider.strip().lower()[:64],
            "mfa_verified": str(result.mfa_verified),
            **({"second_factor": result.mfa_method} if result.mfa_method else {}),
        },
    )
    _clear_oauth_state_cookies(redirect, request, settings)
    if result.requires_2fa:
        redirect.set_cookie(
            OAUTH_2FA_COOKIE,
            result.pending_token,
            max_age=300,
            httponly=True,
            secure=settings.refresh_cookie_secure,
            samesite="lax",
            path=f"{settings.api_prefix.rstrip('/')}/auth/oauth",
        )
    else:
        _set_refresh_cookie(redirect, settings, result.refresh_token)
    return redirect


@router.post("/oauth/2fa/verify", response_model=TokenResponse)
def verify_oauth_2fa(
    request: Request,
    payload: OAuthTwoFactorRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    RateLimitService(settings).enforce_auth_login_limit(
        request=request, tenant_id=None, email="oauth_2fa_verify"
    )
    pending_token = request.cookies.get(OAUTH_2FA_COOKIE)
    if not pending_token:
        raise ApiError(
            code="INVALID_2FA_TOKEN",
            message="OAuth two-factor challenge expired.",
            status_code=401,
        )
    service = AuthService(db, settings)
    result = service.verify_totp_login(
        pending_token=pending_token,
        code=payload.code,
        device_id=payload.device_id,
        device_label=payload.device_label,
        user_agent=request.headers.get("user-agent"),
    )
    _audit_and_commit(
        db=db,
        tenant_id=result.user.tenant_id,
        action="auth.login",
        actor_user_id=result.user.id,
        details={
            "auth_method": "oauth",
            "mfa_verified": str(result.mfa_verified),
            **({"second_factor": result.mfa_method} if result.mfa_method else {}),
        },
    )
    _set_refresh_cookie(response, settings, result.refresh_token)
    response.delete_cookie(
        OAUTH_2FA_COOKIE, path=f"{settings.api_prefix.rstrip('/')}/auth/oauth"
    )
    return _token_response(result)


@router.post("/register", response_model=UserRegisterResponse)
def register(
    request: Request,
    payload: RegisterRequest,
    tenant_id: uuid.UUID | None = Depends(get_login_tenant_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserRegisterResponse:
    limiter = RateLimitService(settings)
    limiter.enforce_auth_login_limit(
        request=request,
        tenant_id=str(tenant_id) if tenant_id is not None else None,
        email=payload.email,
    )

    service = AuthService(db, settings)
    user = service.register(
        tenant_id=tenant_id,
        email=payload.email,
        password=payload.password,
    )

    return UserRegisterResponse(
        user_id=str(user.id),
        email=user.email,
        status="active",
    )


@router.post("/refresh", response_model=RefreshResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RefreshResponse:
    limiter = RateLimitService(settings)
    limiter.enforce_auth_refresh_limit(request=request)

    raw_refresh_token = request.cookies.get(settings.refresh_cookie_name)
    if raw_refresh_token is None:
        raise ApiError(
            code="REFRESH_TOKEN_REQUIRED",
            message="Refresh token cookie is required.",
            status_code=401,
        )

    service = AuthService(db, settings)
    result = service.refresh(raw_refresh_token=raw_refresh_token)

    # Audit against the refreshed user/tenant from service result if available.
    refreshed_user = getattr(result, "user", None)
    refreshed_tenant_id = getattr(refreshed_user, "tenant_id", None)
    refreshed_user_id = getattr(refreshed_user, "id", None)
    if refreshed_tenant_id is not None:
        _audit_and_commit(
            db=db,
            tenant_id=refreshed_tenant_id,
            action="auth.refresh",
            actor_user_id=refreshed_user_id,
        )

    _set_refresh_cookie(response, settings, result.refresh_token)

    return RefreshResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
    )


@router.get("/sessions", response_model=list[AuthSessionResponse])
def list_sessions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[AuthSessionResponse]:
    set_db_tenant_context(db, auth.tenant_id)
    rows = (
        db.query(AuthSession)
        .filter(
            AuthSession.tenant_id == auth.tenant_id, AuthSession.user_id == auth.user_id
        )
        .order_by(AuthSession.last_seen_at.desc(), AuthSession.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [
        AuthSessionResponse(
            id=str(row.id),
            device_id=row.device_id,
            label=row.label,
            user_agent=row.user_agent,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            revoked_at=row.revoked_at,
            current=row.id == auth.session_id,
        )
        for row in rows
    ]


@router.delete("/sessions/{session_id}", response_model=LogoutResponse)
def revoke_session(
    session_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    if auth.session_id == session_id:
        raise ApiError(
            code="CURRENT_SESSION_CANNOT_BE_REVOKED",
            message="Use log out to end the current session.",
            status_code=409,
        )
    set_db_tenant_context(db, auth.tenant_id)
    row = (
        db.query(AuthSession)
        .filter(
            AuthSession.id == session_id,
            AuthSession.tenant_id == auth.tenant_id,
            AuthSession.user_id == auth.user_id,
        )
        .with_for_update()
        .first()
    )
    if row is None:
        raise ApiError(
            code="SESSION_NOT_FOUND", message="Session not found.", status_code=404
        )
    if row.revoked_at is None:
        now = datetime.now(UTC)
        row.revoked_at = now
        row.revocation_reason = "revoked_by_user"
        AuthService(db, settings).refresh_tokens.revoke_family(
            tenant_id=auth.tenant_id,
            token_family_id=row.token_family_id,
            reason="session_revoked",
        )
        _audit_and_commit(
            db=db,
            tenant_id=auth.tenant_id,
            action="auth.session_revoked",
            actor_user_id=auth.user_id,
            details={"session_id": str(session_id)},
        )
    return LogoutResponse(success=True)


@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_permissions("auth:logout_self"))],
)
def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    limiter = RateLimitService(settings)
    limiter.enforce_auth_logout_limit(
        request=request,
        user_id=str(auth.user_id),
    )

    raw_refresh_token = request.cookies.get(settings.refresh_cookie_name)
    service = AuthService(db, settings)
    service.logout(auth=auth, raw_refresh_token=raw_refresh_token)

    _audit_and_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="auth.logout",
        actor_user_id=auth.user_id,
    )

    _clear_refresh_cookie(response, settings)
    return LogoutResponse(success=True)


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProfileResponse:
    service = AuthService(db, settings)
    user = service.users.get_by_id(auth.tenant_id, auth.user_id)
    if user is None:
        raise ApiError(
            code="USER_NOT_FOUND",
            message="User not found.",
            status_code=404,
        )

    return ProfileResponse(
        user_id=str(user.id),
        tenant_id=str(user.tenant_id),
        collection_code=user.collection_code,
        email=user.email,
        display_name=user.display_name,
        roles=sorted(list(auth.roles)),
        status="active" if user.is_active else "locked",
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        totp_enabled=user.totp_enabled,
        mfa_verified=auth.mfa_verified_at is not None,
        avatar=user.avatar,
        onboarding_completed=user.onboarding_completed_at is not None,
    )


@router.put("/profile", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProfileResponse:
    service = AuthService(db, settings)
    user = service.users.get_by_id(auth.tenant_id, auth.user_id)
    if user is None:
        raise ApiError(
            code="USER_NOT_FOUND",
            message="User not found.",
            status_code=404,
        )

    fields_changed = False
    if "avatar" in payload.model_fields_set:
        user.avatar = payload.avatar
        fields_changed = True
    if "display_name" in payload.model_fields_set:
        user.display_name = payload.display_name
        fields_changed = True
    if payload.onboarding_completed is True and user.onboarding_completed_at is None:
        user.onboarding_completed_at = datetime.now(UTC)
        fields_changed = True
    if fields_changed:
        db.commit()

    return ProfileResponse(
        user_id=str(user.id),
        tenant_id=str(user.tenant_id),
        collection_code=user.collection_code,
        email=user.email,
        display_name=user.display_name,
        roles=sorted(list(auth.roles)),
        status="active" if user.is_active else "locked",
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        totp_enabled=user.totp_enabled,
        mfa_verified=auth.mfa_verified_at is not None,
        avatar=user.avatar,
        onboarding_completed=user.onboarding_completed_at is not None,
    )


@router.get(
    "/activity",
    response_model=AccountActivityResponse,
    dependencies=[Depends(require_permissions("auth:login_self"))],
)
def get_account_activity(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AccountActivityResponse:
    items = AuthService(db, settings).get_account_activity(auth=auth, limit=100)
    return AccountActivityResponse(
        items=[
            AccountActivityItem(
                id=str(item.id),
                action=item.action,
                status=item.status,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                created_at=item.created_at,
                details={str(k): str(v) for k, v in (item.details or {}).items()},
            )
            for item in items
        ]
    )


@router.get(
    "/export",
    response_model=ExportAccountResponse,
    dependencies=[Depends(require_permissions("auth:login_self"))],
)
def export_account_data(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExportAccountResponse:
    payload = AuthService(db, settings).export_account_data(auth=auth)
    recent_activity = payload["recent_activity"]
    return ExportAccountResponse(
        generated_at=datetime.now(tz=UTC),
        account=cast(dict[str, object], payload["account"]),
        workspace_counts=payload["workspace_counts"],
        recent_activity=[
            AccountActivityItem(
                id=str(item.id),
                action=item.action,
                status=item.status,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                created_at=item.created_at,
                details={str(k): str(v) for k, v in (item.details or {}).items()},
            )
            for item in recent_activity
        ],
    )


@router.delete(
    "/account",
    response_model=DeleteAccountResponse,
    dependencies=[Depends(require_permissions("auth:logout_self"))],
)
def delete_own_account(
    request: Request,
    response: Response,
    payload: DeleteAccountRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DeleteAccountResponse:
    raw_refresh_token = request.cookies.get(settings.refresh_cookie_name)
    AuthService(db, settings).delete_own_account(
        auth=auth,
        raw_refresh_token=raw_refresh_token,
        password=payload.password,
    )
    _clear_refresh_cookie(response, settings)
    return DeleteAccountResponse(success=True)


@router.post(
    "/cookie-preferences",
    response_model=CookiePreferencesResponse,
    dependencies=[Depends(require_permissions("auth:login_self"))],
)
def save_cookie_preferences(
    payload: CookiePreferencesRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CookiePreferencesResponse:
    AuthService(db, settings).save_cookie_preferences(
        auth=auth,
        essential=payload.essential,
        analytics=payload.analytics,
        marketing=payload.marketing,
    )
    return CookiePreferencesResponse(success=True)


@router.post("/change-password", response_model=LogoutResponse)
def change_password(
    payload: ChangePasswordRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    service = AuthService(db, settings)
    service.change_password(
        auth=auth,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )

    _audit_and_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="auth.password_change",
        actor_user_id=auth.user_id,
    )

    return LogoutResponse(success=True)


# ------------------------------------------------------------------
# Logout all devices
# ------------------------------------------------------------------


@router.post(
    "/logout-all",
    response_model=LogoutResponse,
    dependencies=[Depends(require_permissions("auth:logout_self"))],
)
def logout_all(
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    service = AuthService(db, settings)
    service.logout_all(auth=auth)

    _audit_and_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="auth.logout_all",
        actor_user_id=auth.user_id,
    )

    _clear_refresh_cookie(response, settings)
    return LogoutResponse(success=True)


# ------------------------------------------------------------------
# 2FA endpoints
# ------------------------------------------------------------------


@router.post("/2fa/verify", response_model=TokenResponse)
def verify_2fa(
    request: Request,
    payload: TotpVerifyRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    limiter = RateLimitService(settings)
    limiter.enforce_auth_login_limit(
        request=request, tenant_id=None, email="2fa_verify"
    )

    service = AuthService(db, settings)
    result = service.verify_totp_login(
        pending_token=payload.pending_token,
        code=payload.code,
        device_id=payload.device_id,
        device_label=payload.device_label,
        user_agent=request.headers.get("user-agent"),
        ip_hash=None,
    )

    _audit_and_commit(
        db=db,
        tenant_id=result.user.tenant_id,
        action="auth.login",
        actor_user_id=result.user.id,
        details={
            "auth_method": "password",
            "mfa_verified": str(result.mfa_verified),
            **({"second_factor": result.mfa_method} if result.mfa_method else {}),
        },
    )

    _set_refresh_cookie(response, settings, result.refresh_token)

    return TokenResponse(
        access_token=result.access_token,
        token_type="bearer",
        expires_in=result.expires_in,
        user=AuthUserResponse(
            user_id=str(result.user.id),
            tenant_id=str(result.user.tenant_id),
            roles=[role for role in result.roles if role],
        ),
    )


@router.post("/2fa/setup", response_model=TotpSetupResponse)
def setup_2fa(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TotpSetupResponse:
    service = AuthService(db, settings)
    result = service.setup_totp(auth=auth)

    _audit_and_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="auth.2fa_setup",
        actor_user_id=auth.user_id,
    )

    return TotpSetupResponse(
        secret=result.secret,
        provisioning_uri=result.provisioning_uri,
    )


@router.post("/2fa/confirm", response_model=TotpConfirmResponse)
def confirm_2fa(
    payload: TotpConfirmRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TotpConfirmResponse:
    service = AuthService(db, settings)
    backup_codes = service.confirm_totp(auth=auth, code=payload.code)

    _audit_and_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="auth.2fa_enabled",
        actor_user_id=auth.user_id,
    )

    return TotpConfirmResponse(backup_codes=backup_codes)


@router.post(
    "/2fa/disable",
    response_model=LogoutResponse,
)
def disable_2fa(
    payload: TotpDisableRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    service = AuthService(db, settings)
    service.disable_totp(auth=auth, password=payload.password)

    _audit_and_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="auth.2fa_disabled",
        actor_user_id=auth.user_id,
    )

    return LogoutResponse(success=True)
