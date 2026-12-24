# core - Shared configuration, errors, logging, context, and middleware

## Purpose
Cross-cutting runtime primitives used by the FastAPI application, workers, and standalone
inference service: settings loading, brand constants, request/trace contextvars, error envelopes
and exception handlers, UUID helpers, structured logging, HTTP middleware, and shared prompt text.

## Layout
```
core/
├── __init__.py              Empty package marker
├── brand.py                 Product/brand constants (APP_BRAND_NAME, APP_PRODUCT_NAME, APP_QEL_CONNECT_NAME, APP_ASSISTANT_NAME)
├── config.py                Settings (pydantic-settings) and cached get_settings()
├── context.py               ContextVar helpers for trace_id, tenant_id, and user_id
├── errors.py                ApiError and register_exception_handlers()
├── ids.py                   UUIDv4/UUIDv7 ID generation helpers
├── logging.py               configure_logging() structured logger setup and redaction
├── middleware.py            RequestContextMiddleware (trace/request IDs and timing)
└── rich_markdown_prompt.py  SHARED_RICH_MARKDOWN_PROMPT shared across DeepSpace, Query, and Aevora
```

## Public API / entry points
Wired directly in `app/main.py` (no FastAPI router):
- `get_settings() -> Settings`
- `configure_logging(...)`
- `register_exception_handlers(app)`
- `RequestContextMiddleware`
- `ApiError` (raised by API/service layers across the backend)
- `get_trace_id()`, `get_tenant_id()`, `get_user_id()` in `context.py`

## Data models
None (no database tables owned).

## Background jobs / workers
None.

## Dependencies
- Imports: `app.system.schemas.errors.is_known_error_code` (from `app/core/errors.py`).
- Imported by: `app/main.py`, `app/inference/`, and nearly every domain package in `app/`.
- External: `pydantic-settings`, `uuid6`, `python-json-logger`.
- Settings: defines the canonical `Settings` class in `app/core/config.py`.

## Security & tenancy notes
- `context.py` stores per-request `trace_id`, `tenant_id`, and `user_id` via `contextvars.ContextVar`
  populated by `RequestContextMiddleware` and auth dependencies.
- `logging.py` handles structured formatting and redaction patterns for sensitive values.
- `errors.py` normalizes error responses into a consistent envelope validated against
  `app.system.schemas.errors`.

## Tests
- `backend/tests/contract/test_error_code_registry.py`
- `backend/tests/contract/test_release_error_schema_contract.py`
- `backend/tests/security/test_error_contract_enforcement.py`
- `backend/tests/unit/test_error_codes_week2.py`
- `backend/tests/unit/test_error_shape.py`
- `backend/tests/unit/test_provider_secret_config_validation.py`

## Related docs
- [docs/platform/01-api-reliability.md](../../docs/platform/01-api-reliability.md)
- [docs/platform/03-testing.md](../../docs/platform/03-testing.md)
- [docs/capabilities/12-rich-markdown-and-interactive-ui.md](../../docs/capabilities/12-rich-markdown-and-interactive-ui.md)
