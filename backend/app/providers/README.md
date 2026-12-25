# providers - AI/search provider configuration, secrets, model discovery and selection

## Purpose
Tenant-scoped management of external and local model/search providers (chat LLM, embeddings,
reranking, web search, voice health checks): provider configs, encrypted secrets, feature
assignments, health checks, model discovery/catalog, OpenAI OAuth and usage records. It also
contains the provider adapters (`services/*_provider.py`) and the registry that turns a
`ProviderConfig` into a concrete adapter.

## Layout
```
providers/
  __init__.py          package docstring only
  api/router.py        single FastAPI router, prefix /providers
  models/              SQLAlchemy models (config, secret, assignment, health_check, model_cache,
                       reembedding_job, usage_record)
  repositories/        DB access per model (configs, secrets, assignments, health_checks,
                       model_cache, usage_records)
  schemas/             Pydantic request/response schemas (common, configs, secrets, assignments,
                       health, models, oauth)
  services/            business logic + adapters (see below)
  data/                models_catalog-00.json.gz, models_catalog-01.json.gz (bundled model catalog)
```
Key `services/` modules: `registry.py` (type -> adapter mapping, e.g. `OPENAI_COMPATIBLE_PROVIDER_TYPES`),
`base.py` (`ChatProvider`, `EmbeddingProvider`, `RerankerProvider`, `WebSearchProvider`,
`ModelDiscoveryProvider`, `ModelInstallProvider`), `management_service.py`, `secret_service.py` /
`secret_crypto.py`, `selection_service.py`, `health_service.py`, `models_service.py`,
`models_catalog.py`, `oauth_service.py`, `reasoning_capabilities.py` /
`reasoning_capability_discovery.py`, `url_resolution.py`, `usage_normalizer.py`, `model_retry.py`,
`tool_definitions.py`, `context_window.py`, `image_inputs.py`, `builtin_local_models.py`.
Adapters: anthropic, google, openai_compatible, openai_codex, openrouter, opencode_zen, ollama,
lmstudio, cohere, tavily, searxng, manus_agent, voice_api, local_desktop, local_deterministic,
sentence_transformers.

## Public API / entry points
Registered in `app/main.py`: `app.include_router(providers.router, prefix=settings.api_prefix)`
(`from app.providers.api import providers`; `api/providers` resolves to the router module exported
by `providers/api/__init__.py`/`router.py`). Router prefix `/providers`, tag `providers`.

Main endpoints (relative to `/providers`):
- `GET ""` / `POST ""` - list / create provider configs
- `GET|PATCH|DELETE /{provider_id}`; `GET /catalog/supported-types`
- `POST /{provider_id}/test`, `GET /{provider_id}/health`
- `GET /{provider_id}/models`, `POST /{provider_id}/models/refresh`, `POST /models/preview`,
  `POST /{provider_id}/models/pull`, `POST /{provider_id}/models/reasoning/discover`
- `GET /models/catalog/status`, `POST /models/catalog/sync`
- `GET|POST /assignments`, `PATCH|DELETE /assignments/{assignment_id}`
- `POST /oauth/openai/start`, `GET /oauth/openai/callback`, `GET /oauth/openai/status`
- `POST /{provider_id}/disconnect`, `/refresh-token`, `/rotate-secret`
- `GET /{provider_id}/voice-options`, `GET /usage-limits`

Programmatic entry points used by other packages: registry/selection services
(`app.providers.services.registry`, `selection_service`), `ProviderConfig`/`ProviderAssignment` models.

## Data models
Tables: `provider_configs`, `provider_secrets`, `provider_assignments`, `provider_health_checks`,
`provider_model_cache`, `provider_reembedding_jobs`, `provider_usage_records`. All carry `tenant_id`;
configs and assignments also have `owner_user_id` and `visibility_scope`. `ProviderConfig` is
exported through `app/infra/database/model_registry.py`.

## Background jobs / workers
None. (No Celery tasks live in this package; the `provider_reembedding_jobs` table is only a model here.)

## Dependencies
- Imports from: `app.core`, `app.auth` (rbac, tenancy), `app.infra` (database session), `app.system`,
  `app.deepspace` (import counts from a grep: core, platform, system, auth, deepspace).
- Imported by: `query`, `voice`, `deepspace`, `inference`, `ingestion`, `analytics`, `system`,
  `platform`, `auth`, `workspace`, and `main.py`.
- External: `httpx`-based HTTP adapters, `boto3` (AWS KMS secret backend), `cryptography` (AES-GCM),
  sentence-transformers (local embeddings/rerank), provider SaaS APIs.
- Settings (`app.core.config.Settings`): `provider_secret_backend` (`env_keyring`|`aws_kms`),
  `provider_secret_active_kid`, `provider_secret_keyring_json`, `provider_secret_aws_kms_*`,
  `provider_secret_audit_reads`, `provider_openai_oauth_*` (enabled, client_id, redirect URIs,
  authorize/token URLs, `official_support_verified`), `provider_timeout_seconds`,
  `provider_retry_attempts`, `provider_circuit_breaker_*`, `embedding_provider`,
  `reranking_provider`, `llm_provider`, `vision_provider`, `deepspace_provider_*`.

## Security & tenancy notes
- Endpoints use `require_permissions(...)` with `providers:read`, `providers:write`,
  `providers:test`, `providers:assign`, `providers:oauth`, plus `require_request_tenant_id` and an
  `_enforce_tenant_scope` check against the `AuthContext`.
- Repositories call `apply_tenant_scope(...)` and filter on `tenant_id`.
- Secrets are stored encrypted (AES-GCM keyring or AWS KMS, `secret_crypto.py`); responses use
  masked secret schemas (`MaskedProviderSecretResponse`).
- OpenAI OAuth is gated by `provider_openai_oauth_enabled` and redirect URI allowlists.

## Tests
`backend/tests/unit/test_provider_*.py` (registry, selection, secrets, crypto, models, oauth, assignment
validation), `test_*_provider.py` adapters (ollama, lmstudio, openai_compatible, openai_codex, tavily,
searxng, opencode_zen, local_desktop), `test_models_catalog_and_usage.py`;
`backend/tests/integration/test_provider_api_*.py`, `test_providers_api.py`,
`test_provider_tenant_boundary.py`, `test_provider_oauth_security.py`, `test_provider_secret_*.py`,
`test_provider_redaction_guards.py`. Run DB-backed tests via `./backend/scripts/test-isolated.sh`.

## Related docs
- [../../docs/providers/01-local-onnx-models.md](../../docs/providers/01-local-onnx-models.md)
- [../../docs/platform/03-testing.md](../../docs/platform/03-testing.md)
- [../../docs/security/isolated-test-runs.md](../../docs/security/isolated-test-runs.md)
