# auth - Authentication, sessions, RBAC and tenant context

## Purpose
Login/registration, JWT access tokens, refresh-token sessions, TOTP 2FA, OAuth login (Google/GitHub),
API-key auth, role/permission resolution, and tenant context binding used by nearly every other package.

## Layout
```
auth/
├── __init__.py       # package docstring only
├── api.py            # APIRouter(prefix="/auth")
├── dependencies.py   # AuthContext, JWT create/decode, get_auth_context (JWT or API key)
├── rbac.py           # require_permissions(*perms) dependency factory
├── permissions.py    # PERMISSIONS_BY_ROLE, resolve_permissions
├── roles.py          # role aliases/canonicalization, platform-admin email check
├── tenancy.py        # TenantContext, X-Tenant-Id parsing, DB tenant context
├── security.py       # Argon2 password hashing, refresh-token HMAC hash, password policy
├── models/           # api_key, oauth_identity, refresh_token, revoked_access_token, role, session, tenant, user, user_role
├── repositories/     # api_keys, refresh_tokens, revoked_access_tokens, roles, tenants, users
├── schemas/          # auth, admin, capabilities (Pydantic)
└── services/         # service.py (AuthService), oauth_login_service.py, admin_user_service.py (AdminUserService)
```

## Public API / entry points
`app.main` does `from app.auth import api as auth` and `include_router(auth.router, prefix=settings.api_prefix)`.
Endpoints under `/auth`: `POST /login`, `/register`, `/refresh`, `/logout`, `/logout-all`, `/change-password`;
`GET /oauth/{provider}/start`, `GET /oauth/{provider}/callback`, `POST /oauth/session-device`, `POST /oauth/2fa/verify`;
`GET /sessions`, `DELETE /sessions/{session_id}`; `GET|PUT /profile`; `GET /activity`; `GET /export`; `DELETE /account`;
`POST /cookie-preferences`; `POST /2fa/{verify,setup,confirm,disable}`.

Key reusable symbols: `get_auth_context` / `AuthContext` (`dependencies.py`), `require_permissions` (`rbac.py`),
`get_tenant_context`, `require_request_tenant_id`, `require_login_tenant_id` (`tenancy.py`),
`create_access_token` / `decode_access_token`, `AuthService`, `AdminUserService` (used by `app/system/api/admin.py`),
`require_user_mfa_for_support_feedback`.

## Data models
`tenants`, `users`, `roles`, `user_roles`, `auth_sessions`, `refresh_tokens`, `revoked_access_tokens`, `api_keys`, `oauth_identities`.

## Background jobs / workers
None.

## Dependencies
- Imports from: `app.core` (config, errors), `app.infra` (database session/tenant context), `app.system`, `app.documents`, `app.query`, `app.ingestion`, `app.integrations`, `app.deepspace`, `app.providers`, `app.realtime`.
- Imported by: `analytics`, `automations`, `browser`, `deepspace`, `documents`, `ingestion`, `integrations`, `platform`, `providers`, `query`, `realtime`, `system`, `voice`, `workspace`, and `app/main.py`.
- External libs: `argon2` (password hashing), JWT, TOTP.
- Settings (`app.core.config`): `jwt_secret`, `jwt_algorithm`, `jwt_issuer`, `jwt_audience`, `jwt_access_ttl_minutes`, `jwt_refresh_ttl_days`, `refresh_token_hash_secret`, `refresh_cookie_{name,domain,path,samesite,secure}`, `auth_max_failed_attempts`, `auth_lockout_minutes`, `auth_{google,github}_oauth_{client_id,client_secret}`, `auth_oauth_redirect_uri`, `auth_oauth_frontend_redirect_uri`, `bootstrap_super_admin_emails`, `platform_admin_mfa_required`, `effective_totp_secret_active_kid`, `effective_totp_secret_keyring_json`.

## Security & tenancy notes
- `get_auth_context` accepts a JWT or an API key and builds an `AuthContext` (tenant, user, roles, permissions); the optional `X-Tenant-Id` header is parsed and checked against the token's tenant (`_enforce_tenant_scope`). Live user/tenant state and role names are re-validated, and revoked access tokens (`revoked_access_tokens`) are rejected.
- Permissions come from `PERMISSIONS_BY_ROLE` (roles `admin`, `support_manager`, `user`; aliases `super_admin`→admin, `reader`/`member`→user). `require_permissions` raises `ApiError` `FORBIDDEN` (403) with `missing_permissions`.
- `tenancy.apply_tenant_context` calls `set_db_tenant_context` so the DB session is scoped to the tenant.
- Passwords: Argon2 with rehash check and a policy validator; refresh tokens stored as HMAC hashes; failed-login lockout; TOTP secrets encrypted with a keyring and backup codes.
- Platform-admin allow-list and MFA enforcement for support/feedback admin access.

## Tests
Under `backend/tests`: `unit/` (`test_auth_security.py`, `test_auth_service_unit.py`, `test_oauth_login_service.py`, `test_rbac_roles.py`, `test_realtime_websocket_auth.py`), `api/` (`auth.py` helper, `test_auth_flow.py`, `test_auth_sessions.py`), `security/` (`test_auth_rate_limiting.py`, `test_tenant_isolation_auth.py`, `test_metrics_capabilities_auth.py`).

## Related docs
- [docs/platform/02-auth-oauth-login.md](../../docs/platform/02-auth-oauth-login.md)
- [docs/security/linked-sessions-production-hardening.md](../../docs/security/linked-sessions-production-hardening.md)
- [docs/security/account-erasure.md](../../docs/security/account-erasure.md)
- [docs/platform/03-testing.md](../../docs/platform/03-testing.md)
