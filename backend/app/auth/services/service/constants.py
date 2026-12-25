from __future__ import annotations

import hashlib
import json
import logging
import secrets
import uuid
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict

import pyotp
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, create_access_token
from app.auth.models.refresh_token import RefreshToken
from app.auth.models.revoked_access_token import RevokedAccessToken
from app.auth.models.session import AuthSession
from app.auth.models.tenant import Tenant
from app.auth.models.user import User
from app.auth.models.user_role import UserRole
from app.auth.repositories.refresh_tokens import RefreshTokensRepository
from app.auth.repositories.revoked_access_tokens import RevokedAccessTokensRepository
from app.auth.repositories.roles import RolesRepository
from app.auth.repositories.tenants import TenantsRepository
from app.auth.repositories.users import UsersRepository
from app.auth.roles import canonicalize_role_names, is_platform_admin_email
from app.auth.security import (
    generate_secure_token,
    hash_password,
    hash_refresh_token,
    validate_password_policy,
    verify_password,
)
from app.core.config import Settings
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.documents.models.collection import CollectionPermission
from app.documents.models.document import Document
from app.infra.database.session import set_db_tenant_context
from app.providers.services.security.secret_crypto import (
    ProviderSecretCrypto,
    ProviderSecretCryptoError,
)
from app.query.models.comment import Comment
from app.query.models.conversation import Conversation
from app.query.models.pinned_finding import PinnedFinding
from app.query.models.query import Query
from app.storage.models.storage_cleanup import StorageCleanupJob
from app.storage.services.storage_quota import StorageQuotaService, resolve_storage_plan
from app.storage.services.storage_service import StorageService
from app.support.models.support_ticket_attachment import SupportTicketAttachment
from app.system.services.audit_service import AuditService

UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017


def _generate_collection_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


logger = logging.getLogger(__name__)

_TOTP_BACKUP_CODE_COUNT = 8

_TOTP_BACKUP_CODE_LENGTH = 8  # hex chars → 4 bytes of randomness each


@dataclass(slots=True)
class LoginResult:
    user: User
    roles: list[str]
    requires_2fa: bool = False
    mfa_verified: bool = False
    mfa_method: str | None = None
    # Populated when requires_2fa is False:
    access_token: str = ""
    refresh_token: str = ""
    expires_in: int = 0
    # Populated when requires_2fa is True:
    pending_token: str = ""


@dataclass(slots=True)
class TotpSetupResult:
    secret: str
    provisioning_uri: str
    backup_codes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RefreshResult:
    access_token: str
    refresh_token: str
    expires_in: int


def _normalized_device_id(value: str | None) -> str:
    normalized = (value or "").strip()
    if len(normalized) >= 8 and len(normalized) <= 128:
        return normalized
    return f"browser-{generate_uuid7_with_fallback()}"


def _device_label_from_user_agent(user_agent: str | None) -> str:
    """Create a useful display label without treating the UA as identity."""
    value = (user_agent or "").lower()
    if "edg/" in value:
        browser = "Edge"
    elif "firefox/" in value:
        browser = "Firefox"
    elif "chrome/" in value or "chromium/" in value:
        browser = "Chrome"
    elif "safari/" in value:
        browser = "Safari"
    else:
        browser = "Browser"

    if any(marker in value for marker in ("iphone", "ipad", "ipod")):
        platform = "iOS"
    elif "android" in value:
        platform = "Android"
    elif "windows" in value:
        platform = "Windows"
    elif "mac os" in value or "macintosh" in value:
        platform = "macOS"
    elif "linux" in value:
        platform = "Linux"
    else:
        platform = None
    return f"{browser} on {platform}" if platform else browser


class ExportAccountData(TypedDict):
    user_id: str
    tenant_id: str
    email: str
    roles: list[str]
    status: str
    totp_enabled: bool
    created_at: datetime
    last_login_at: datetime | None


class ExportAccountPayload(TypedDict):
    account: ExportAccountData
    workspace_counts: dict[str, int]
    recent_activity: list[Any]


__all__ = [
    "Any",
    "ApiError",
    "AuditService",
    "AuthContext",
    "AuthSession",
    "CollectionPermission",
    "Comment",
    "Conversation",
    "Document",
    "ExportAccountData",
    "ExportAccountPayload",
    "LoginResult",
    "PinnedFinding",
    "ProviderSecretCrypto",
    "ProviderSecretCryptoError",
    "Query",
    "RefreshResult",
    "RefreshToken",
    "RefreshTokensRepository",
    "RevokedAccessToken",
    "RevokedAccessTokensRepository",
    "RolesRepository",
    "Session",
    "Settings",
    "StorageCleanupJob",
    "StorageQuotaService",
    "StorageService",
    "SupportTicketAttachment",
    "Tenant",
    "TenantsRepository",
    "TotpSetupResult",
    "TypedDict",
    "UTC",
    "User",
    "UserRole",
    "UsersRepository",
    "_TOTP_BACKUP_CODE_COUNT",
    "_TOTP_BACKUP_CODE_LENGTH",
    "_device_label_from_user_agent",
    "_generate_collection_code",
    "_normalized_device_id",
    "canonicalize_role_names",
    "create_access_token",
    "dataclass",
    "datetime",
    "delete",
    "field",
    "func",
    "generate_secure_token",
    "generate_uuid7_with_fallback",
    "hash_password",
    "hash_refresh_token",
    "hashlib",
    "is_platform_admin_email",
    "json",
    "logger",
    "logging",
    "pyotp",
    "resolve_storage_plan",
    "secrets",
    "select",
    "set_db_tenant_context",
    "timedelta",
    "timezone",
    "urlsafe_b64decode",
    "urlsafe_b64encode",
    "uuid",
    "validate_password_policy",
    "verify_password",
]
