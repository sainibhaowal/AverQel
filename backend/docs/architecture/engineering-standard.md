# AverQel Backend Engineering Standard

Canonical architecture, modularity, naming, typing, testing, and documentation standard for
`backend/`. This document records the exact conventions applied across the backend refactor and the
rules every future PR must follow.

## Current baseline (verified)

- **22 domain packages** under `backend/app/`
- **706 Python modules** under `backend/app/`
- **52 `README.md` files** under `backend/app/` (1 master index + 22 domain packages + 29 split/subfolder indexes)
- **Sidecar services:** grouped under `backend/services/` (`browser-worker`, `research-renderer`, `sandbox-executor`, `searxng`)
- **Monitoring & ops:** `backend/monitoring/` (`prometheus/`, `otel-collector-config.yaml`) and `backend/ops/`
- **Standalone inference microservice:** `backend/app/inference/` (not mounted in `app/main.py`)
- **No tracked cache/build artifacts:** 0 tracked `__pycache__/*.pyc` paths (`backend/.gitignore` enforces this)

---

## 1. Directory & package architecture

### Top-level `backend/` layout
- `app/` — FastAPI modular monolith + standalone `inference/` microservice
- `services/` — Docker sidecar services (`browser-worker`, `research-renderer`, `sandbox-executor`, `searxng`)
- `monitoring/` — Prometheus alerts and OpenTelemetry collector configuration
- `ops/` — Caddyfiles, executor Dockerfile, test compose definitions
- `alembic/` — database migrations
- `scripts/` — startup, seed, smoke, and isolated test runner (`test-isolated.sh`)
- `tests/` — `unit/`, `integration/`, `security/`, `contract/`, `e2e/`
- `docs/` — architecture, feature, API, security, storage, and release documentation

### Domain package layout (standard layers)
Every feature package under `backend/app/<domain>/` follows:

```text
<domain>/
├── __init__.py
├── README.md
├── api/            FastAPI routers (prefix + tags; thin HTTP layer)
├── models/         SQLAlchemy ORM models (registered in app/infra/database/model_registry.py)
├── repositories/   Database query/persistence helpers
├── schemas/        Pydantic v2 request/response contracts
├── services/       Business logic, domain orchestration, external clients
└── workers/        Celery tasks (registered in app/infra/worker/celery_app.py)
```

Rules:
- Domains omit layers they do not own (e.g., `ingestion/` intentionally has no `api/`; `analytics/` has no `models/` or `workers/`).
- **Shared kernel:** `core/` (config, errors, contextvars, logging, middleware, shared prompts) and `infra/` (database engine/session/model registry, Celery app). Never place `core/` inside a domain package (causes circular dependencies).
- **Stdlib shadowing:** never name a package under `app/` after a Python standard-library module (this is why `platform/` was renamed to `infra/`).
- **Runtime assets:** co-locate package-loaded binary/data files inside the owning package (`providers/data/`, `support/assets/`). Keep pure Markdown docs under `backend/docs/`.

---

## 2. File size & module-splitting rules

- **Target size:** keep modules focused and readable (ideally under ~600–800 lines; split once a file crosses ~1,200–1,500 lines and holds multiple cohesive responsibilities).
- **Never use numbered/generic names** like `part1.py`, `part2.py`, `routes_part1.py`, `helpers2.py`, `misc.py`, or `utils2.py`. Always name files after the **domain capability or resource** they own (e.g., `conversations.py`, `messages_and_streaming.py`, `uploads.py`, `oauth_and_marketplace.py`).
- **How to split a large service class safely (mixin pattern):**
  1. Convert `foo_service.py` → `foo_service/` package so existing imports (`from ...foo_service import FooService`) keep working with zero caller churn.
  2. Put shared imports, exceptions, regexes, and constants in `constants.py` with an explicit `__all__`.
  3. Add `_base.py` declaring typed instance attributes so `mypy --strict` resolves cross-mixin attributes without circular imports.
  4. Split methods by cohesive domain responsibility into focused mixin modules.
  5. Compose the final class in `service.py`, **always preserving class decorators** (such as `@dataclass(slots=True)`).
  6. Re-export the public API in `__init__.py` and add a concise `README.md`.
- **How to split a large FastAPI router safely:**
  1. Convert `api/foo.py` → `api/foo/` package.
  2. Put the prefixed `router = APIRouter(prefix=..., tags=...)`, shared schemas, and helpers in `shared.py` (avoids FastAPI's empty-prefix-and-empty-path error).
  3. Group routes by domain resource into descriptive files (e.g., `conversations.py`, `webhooks.py`).
  4. Import `Depends`, `Query`, `Literal`, etc. directly from `fastapi` / `typing` in each route module so ruff's `B008` and `UP037` rules stay clean.
  5. Re-export `router`, shared symbols, and route handler functions in `__init__.py`.
- **Do not auto-split** single large sequential generators (e.g., `stream_turn.py`), Pydantic `Settings` classes (`core/config.py`), or pure lookup tables (`reasoning_capabilities.py`). Refactor those intentionally with dedicated design PRs and full integration tests.

---

## 3. Code quality, typing & security rules

- **Formatting & lint:** `ruff check app tests` and `black` (line length 100, Python 3.12 target).
- **Typing:** `mypy app` in `strict = true` mode (configured in `backend/pyproject.toml`). Never introduce blanket `# type: ignore` or expand `[[tool.mypy.overrides]]` without documenting why.
- **No secrets or caches in git:** never commit `.env` files, keys, tokens, `.coverage`, `coverage.json`, `Runtime/`, `.mypy_cache/`, or `__pycache__/`.
- **Tenant & auth isolation:** every tenant-owned query, storage path, Redis key, and background task must scope explicitly by `tenant_id` (and `user_id` where user-owned) and bind DB context (`set_db_tenant_context` / `set_db_user_context`).
- **API & persistence compatibility:** structural refactors must never alter route URLs, HTTP methods, response schemas, DB table names (`__tablename__`), Alembic migrations, or Celery task names.

---

## 4. Testing standard

- **Database-free unit tests** (safe in a normal shell):
  ```bash
  cd backend && .venv/bin/pytest -m unit_no_db -p no:cacheprovider -q
  ```
- **Database/Redis/MinIO-backed tests** (always use the disposable isolated runner):
  ```bash
  ./backend/scripts/test-isolated.sh <test-paths...>
  ```
- **Router / app smoke check:**
  ```bash
  cd backend && .venv/bin/python -c "from app.main import create_app; app = create_app(); print(len(app.routes))"
  ```
- **Monkeypatching rule:** patch the submodule where a dependency is bound by value (not a re-exporting `__init__.py`), or use a small test helper to propagate patches to split submodules.
- **Source-reading tests:** when a test asserts against a module's source text, scan all `*.py` files in the package if that module is split.

---

## 5. Documentation standard

- **Domain packages:** every `backend/app/<domain>/README.md` covers:
  `Purpose`, `Layout`, `Public API / entry points`, `Data models`, `Background jobs / workers`,
  `Dependencies`, `Security & tenancy notes`, `Tests`, and `Related docs`.
- **Split packages & large subfolders:** add a concise table `README.md` mapping every file/subfolder to its responsibility. Do **not** add boilerplate READMEs to tiny 1–2 file leaf folders.
- **Keep docs synchronized:** update READMEs, `backend/app/README.md`, `backend/docs/architecture/app-layout.md`, and `backend/pyproject.toml` in the **same commit** as any file move or rename.

---

## 6. Completed refactors vs. future backlog

### Completed
- Untracked 30 cached `__pycache__/*.pyc` files; removed empty `app/evaluation/`; marked `app/inference/` as standalone (`__init__.py` + `README.md`).
- Moved pure Markdown docs (`library_filesystem.md`, `universal_tools.md`) from `app/deepspace/` to `backend/docs/deepspace/`.
- Grouped sidecars under `backend/services/` and moved `otel-collector-config.yaml` into `backend/monitoring/`.
- Renamed `app/platform/` → `app/infra/` (eliminated stdlib `platform` shadowing).
- Split `app/system/` into 6 focused domain packages (`observability/`, `billing/`, `notifications/`, `storage/`, `support/`, `system/`).
- Standardized flat domains (`browser/`, `automations/`, `workspace/`, `realtime/`).
- Organized large subfolders (`deepspace/services/`, `deepspace/models/`, `ingestion/services/`, `integrations/services/`, `providers/services/`, `query/services/`, `voice/services/aevora/`).
- Split all 19 multi-function/class Tier-1, Tier-2, and Tier-3 monoliths (`chat_service/`, `tools/`, `orchestration/service/`, `answer_service/`, `openai_compatible/`, `chats/`, `library/`, `documents/`, `collections/`, `management_service/`, `memory/service/`, `mcp_runtime/`, `organization/`, `pipeline/service/`, `connector_orchestrator/`, `mcp/`, `auth/services/service/`, `browser/services/service/`, `providers/api/router/`, `turn_queue/`, `composio_service/`, `opencode_zen_provider/`) with descriptive domain filenames (zero `part1..4` names).

### Future backlog (separate PRs after merging)
1. **Refactor `deepspace/services/chat/chat_service/stream_turn.py` (5,469L):** single async generator sharing mutable locals across lines 1513–5220; requires introducing a `TurnState` dataclass and phase sub-generators (`prepare_turn`, `run_model_loop`, `finalize_turn`) with full DB streaming tests. See the phase map in `chat_service/README.md`.
2. **Refactor `voice/services/aevora/pipeline/pipeline_ws.py` (1,231L):** nested closures inside `_run_pipeline_websocket` (with `_run_pipeline_turn` at lines 287–911); note `tests/unit/test_aevora_alignment.py:42` also reads this file directly by path.
3. **Gradually tighten mypy overrides** in `backend/pyproject.toml` (42 active entries remain after removing 11 stale pre-refactor paths and unquarantining all 7 split mixin packages).
4. **Avoid fragile monkeypatching in tests:** prefer dependency injection or patching public class/service boundaries rather than private module-level imports inside split packages, so future internal refactors do not break tests.

## Related docs
- [backend/docs/architecture/app-layout.md](app-layout.md)
- [backend/app/README.md](../../app/README.md)
- [backend/docs/platform/03-testing.md](../platform/03-testing.md)
- [backend/docs/security/isolated-test-runs.md](../security/isolated-test-runs.md)
