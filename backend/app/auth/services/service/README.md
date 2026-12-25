# service - Authentication service package

Split from monolithic `service.py` while preserving `from app.auth.services.service import AuthService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`AuthService` + all module symbols) |
| `_base.py` | — | `AuthServiceMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, helpers, types, constants |
| `service.py` | 1 | `AuthService` composing all mixins |
| `login_sessions.py` | 13 | login, refresh, logout, and sessions |
| `registration_mfa.py` | 12 | signup, passwords, and TOTP/MFA |
| `account_admin.py` | 12 | account export, erasure, and user helpers |
