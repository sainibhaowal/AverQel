# Backend Test Suite (`backend/tests/`)

Automated backend test suite organized by test scope and isolation level.

## Layout

| Path | Tests | Purpose |
| --- | --- | --- |
| `unit/` | 194 | Fast unit tests (DB-free subset marked with `@pytest.mark.unit_no_db`) |
| `integration/` | 88 | Database-, Redis-, and storage-backed integration tests |
| `security/` | 18 | Security, tenancy, SSRF, workflow, and advisory regression checks |
| `e2e/` | 7 | Backend end-to-end flow tests |
| `contract/` | 2 | API/schema contract checks |
| `performance/` | 2 | Latency and performance checks |
| `api/` | 1 | API-level smoke tests |
| `conftest.py` | — | Shared fixtures (disposable DB, seeded users, `TestClient`) |
| `evals/`, `fixtures/`, `helpers/`, `support/` | — | Shared test data, helpers, and support utilities |

## How to run

- **DB-free unit tests:**
  ```bash
  cd backend && pytest -m unit_no_db
  ```
- **DB-backed integration / full suite (required):**
  ```bash
  ./backend/scripts/test-isolated.sh
  ```
  Creates disposable private Postgres, Redis, and MinIO containers and cleans them up on exit. Direct database tests fail closed against active services.

## Testing guidelines

- Prefer dependency injection or patching public class/service boundaries instead of internal module-level names inside split subpackages.
- Preserve tenant-isolation, auth, and security assertions; investigate unexpected skips instead of hiding them.

## Related docs

- [backend/docs/platform/03-testing.md](../docs/platform/03-testing.md)
- [backend/docs/security/isolated-test-runs.md](../docs/security/isolated-test-runs.md)
- [backend/docs/architecture/engineering-standard.md](../docs/architecture/engineering-standard.md)
