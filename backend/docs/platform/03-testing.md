# 03. Backend test system

The backend test suite is split by dependency. Tests marked `unit_no_db` must
not require PostgreSQL, Redis, MinIO, network access, or application database
fixtures. Database-backed tests run in disposable PostgreSQL, Redis, and MinIO
services that are private to one test run. Each xdist worker gets its own
database. Integration tests are parallel-safe by default; only E2E tests
remain serialized until their object-storage namespaces are isolated.

Unit tests without database fixtures or known database-session imports are
conservatively classified as `unit_no_db` during collection. A unit module
that needs database access can opt out explicitly with
`pytestmark = pytest.mark.db`.

## Database lifecycle

The test run creates a fresh schema template by applying the checkout's
Alembic migrations to its disposable PostgreSQL service. It does not inspect
or copy schema/data from the active development database. Each worker creates
its own database with PostgreSQL's native `TEMPLATE` operation.

Ordinary database tests run inside one outer transaction per test and roll it
back in teardown; application commits are isolated with savepoints. Tests
that intentionally require independent committed state use the explicit
`db_commit` marker and receive one after-test cleanup. E2E tests use the same
cleanup path until their object-storage namespaces are isolated. The database
was created clean for the worker, so a second pre-test `TRUNCATE` is
unnecessary. A failed test is still cleaned before the next test; an interrupted
run is reset when the next session creates the worker database.

Database-backed tests fail closed when run directly in a normal shell. Their
fixtures reset databases and flush Redis, so run them only through
`./backend/scripts/test-isolated.sh`. Bootstrap failures are fatal; tests never
fall back to the development stack. The isolated stack has no network
interface, publishes no ports, stores data only in temporary container
storage, and is removed when the command exits.

The test stack pins [`soldevelo/minio:2026.7.17`](https://hub.docker.com/r/soldevelo/minio),
an unofficial, community-maintained MinIO image published by SolDevelo. The
image includes `mc`, which the health check runs as `mc ready local`. The
isolated test runner pulls this image for tests; production Compose keeps its
separate object-storage image setting.

## Commands

CI installs Safety 3.8.1 in a separate virtual environment so its HTTP client
dependencies do not conflict with application dependencies. The Safety gate
still scans both declared requirements files and fails the backend job on a
finding or scanner error. The separate pip-audit gate scans those files too.
The pip-audit gate currently has one version-specific, time-limited exception
for Pillow 13.0.0 and GHSA-rr9w-vmjp-9cg9. The upstream fix is merged but no
fixed package release is published. The application does not call Pillow's
affected `ImageMath` operators, and sandbox code runs in its own bounded child
process. A regression test checks that boundary and requires review by
2027-01-09; see the [advisory record](../security/pillow-imagemath-advisory.md).
Remove the exception and upgrade Pillow as soon as a fixed release is available.

Run the database-free unit selection directly from `backend`:

```bash
cd /home/ravi/Projects/AverQel/backend
source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pytest -o cache_dir=/tmp/averqel-pytest-cache \
  tests/unit -m unit_no_db -n auto
```

Run database-backed tests from the repository root through the disposable
stack. Pytest arguments are passed through:

```bash
./backend/scripts/test-isolated.sh tests/unit
./backend/scripts/test-isolated.sh tests/integration -n 4
./backend/scripts/test-isolated.sh tests/unit tests/integration tests/security tests/e2e -n 4
```

Coverage is measured against the application source, not test files:

```bash
./backend/scripts/test-isolated.sh --cov=app --cov-report=term-missing
```

For the production paths changed most often in DeepSpace, run the focused
regression set before a full suite:

```bash
./backend/scripts/test-isolated.sh -q \
  tests/unit/test_auth_security.py \
  tests/unit/test_deepspace_chat_service.py \
  tests/unit/test_deepspace_runtime.py \
  tests/unit/test_deepspace_run_events.py \
  tests/unit/test_deepspace_task_loop.py \
  tests/unit/test_deepspace_library_storage.py \
  tests/unit/test_deepspace_library_uploads.py \
  tests/integration/test_mcp_api.py \
  tests/unit/test_provider_selection_service.py
```

For administrator MFA, account security history, user erasure, delayed solo-owner
tenant purge, and support/feedback retention, run the isolated regression set:

```bash
./backend/scripts/test-isolated.sh -q \
  tests/integration/test_platform_admin_mfa_security_history.py \
  tests/integration/test_admin_user_management.py \
  tests/integration/test_audit_logs_endpoint.py \
  tests/integration/test_auth_flow.py \
  tests/integration/test_deletion_workflow.py \
  tests/integration/test_support_notifications_api.py
```

The managed-backup pruner has a database-free unit test at
`tests/unit/test_backup_retention.py`.

Coverage is expected to grow through behavior-level tests. Do not exclude
uncovered application code or add tests that only execute lines without
asserting behavior. New or changed production paths must include focused
tests in the same change; the repository-wide percentage is a trend signal,
while critical-path regressions are release blockers.

The worker limit can be tuned after measurement:

```bash
AKS_TEST_XDIST_MAX_WORKERS=4 ./backend/scripts/test-isolated.sh tests/unit -n auto
```

Do not use `-n 0` for normal validation; it explicitly disables parallel
execution.

The Documents Hub browser workflows are covered by:

```bash
pnpm --dir frontend exec playwright test e2e/documents-hub-workflows.spec.ts --workers=1
pnpm --dir frontend exec playwright test --workers=1 --timeout=60000
```

The browser harness also provides independent suites and diagnostics:

```bash
pnpm --dir frontend e2e:smoke
pnpm --dir frontend e2e:deepspace
pnpm --dir frontend e2e:documents
pnpm --dir frontend e2e:report
```

Failed browser tests retain screenshots, video, traces, and JSON browser
diagnostics in `frontend/test-results`. The default run is loopback-only and
fixture-backed. External browser validation requires both
`DEEPSPACE_E2E_ALLOW_EXTERNAL=1` and an explicitly configured disposable
`DEEPSPACE_E2E_BASE_URL`.

Provider contracts are checked without network access by the provider matrix
tests. Real provider checks must be run separately against disposable staging
or an installed local runtime; no API key or local model service is contacted
by CI's default provider matrix.

Public contact tests mock SMTP, Redis verification state, and Resend's inbound
API. They do not send real email. A local contact form can send outbound
verification codes and messages only when the local backend has Redis, SMTP
credentials, `AKS_PUBLIC_CONTACT_FROM`, `AKS_PUBLIC_CONTACT_VERIFICATION_FROM`,
senders on the verified mail domain, and a test recipient configured. The one-time code and contact
message are never sent by the test suite. Resend inbound webhooks require a
publicly reachable endpoint; a plain `localhost` address cannot receive
provider callbacks. Verify inbound forwarding on a deployed disposable
endpoint or the intended deployment after configuring the Resend
`email.received` webhook.

## Post-v1.8.0 feature test inventory (working tree)

Coverage for the uncommitted feature families (browser use, Daily
Briefing/OpenUI, proactive automations, Aevora alignment, realtime singleton,
storage-quota locks). Per-feature gaps and known test defects are documented
in the capability docs; this table is the inventory, not a pass claim.

| Area | Backend (`-m unit_no_db` unless integration) | Frontend |
| --- | --- | --- |
| Browser policy/service | `tests/unit/test_browser_policy.py` (9), `tests/unit/test_browser_service.py` (8; known defect: `FakeWorkerClient.act` appends to a dict, so `execute()` happy paths are not exercised) | `tests/unit/features/deepspace/sandbox-browser-panel.test.tsx`, `aevora/workspace-tabs.test.tsx` (browser parts), `deepspace/page.test.tsx` (panel parts). **No tests for `server.mjs`, Squid, `/browser/*` HTTP routes, or the `20261221_0001` migration** |
| Daily Briefing/OpenUI | `test_briefing_openui.py`, `test_briefing_openui_lanes.py`, `test_briefing_worker.py`, `test_workspace_briefing_schedule.py` (see capability 16 §13 for untested paths: storage vs real DB, HTTP routes, migration) | `tests/unit/features/openui/briefing-openui.test.tsx`; `frontend/e2e/briefing-schedule.spec.ts` (route-mocked; does not exercise OpenUI latest/stream) |
| Automations | `test_automations_drafter.py`, `test_automations_logic.py`, `test_proactive_automations.py`, `test_automations_worker_routing.py`; integration `tests/integration/test_automations_crud.py` (**isolated runner only**) | `tests/unit/features/automations/{automation-announcer,automations-page,plain-english-creator}.test.tsx` |
| Aevora alignment | `tests/unit/test_aevora_alignment.py`, `test_aevora_sessions.py` (sanitized persistence) | `tests/unit/features/aevora/workspace-tabs.test.tsx` |
| DeepSpace policy/errors | `tests/unit/test_deepspace_policy_and_errors.py` | existing DeepSpace suites |
| Realtime singleton | — | `tests/unit/shared/realtime-singleton.test.tsx` |
| Storage quota locks | `tests/integration/test_storage_quota_locks.py` (**isolated runner only**) | — |
| Release/CI contracts | `.github/tests/test_wait_for_ci_passed.py`, `test_release_please.py`, `test_release_pipeline_blocking_rules.py`, `test_vps_deploy_workflow.py` (run under the workflow test path, not `unit_no_db`) | — |

Database-backed selections above must use `./backend/scripts/test-isolated.sh`
(see [../security/isolated-test-runs.md](../security/isolated-test-runs.md));
never point them at an active service. Integration/DB tests in the working
tree are untracked alongside their features — presence of a test file is not
evidence it has been executed successfully on a target database.

## Load and deployment validation

Offline benchmark smoke checks run with:

```bash
cd backend
pytest -q -m unit_no_db tests/performance
```

The authenticated durable load runner creates synthetic data and therefore
requires an explicit acknowledgement. It refuses production-like hosts:

```bash
python scripts/staging_durable_load.py --dry-run --provider-mode mock
python scripts/staging_durable_load.py \
  --base-url https://disposable-staging.example \
  --allow-staging --write-staging-data --provider-mode mock \
  --count 100 --concurrency 25
```

Compose deployment manifests can be validated without starting or restarting
anything:

```bash
bash backend/scripts/validate_deployment_config.sh
```

## Query retrieval and answer benchmarks

The optional Hugging Face benchmark environment and commands are documented
in the repository-level [`benchmarks/` guide](../../../benchmarks/README.md).
They stream a pinned public SciFact corpus/query pack and write JSON/Markdown
results to a new output directory. They do not connect to application services
or use tenant data. The optional evaluator dependencies are not production
runtime dependencies; audit them separately when upgrading:

```bash
python -m pip install -r benchmarks/requirements.txt
python -m pip_audit -r benchmarks/requirements.txt
./backend/scripts/test-isolated.sh -c ../benchmarks/pytest.ini \
  -m unit_no_db ../benchmarks/tests/unit
```

Database-backed real-ONNX Query integration still uses the disposable runner
and requires explicit opt-in:

```bash
AKS_RUN_CPU_MODEL_E2E=1 ./backend/scripts/test-isolated.sh \
  tests/integration/test_cpu_model_query_e2e.py
```

Do not point benchmark or test commands at active databases or publish
per-query answers/citations. Retrieval-only scores do not prove answer
correctness, citation support, authorization, OCR quality, or production
latency.

The dedicated workflow file covers quarantine review, webhook delivery
history, expiring share links, citation page preview, and zoom. The full
local run also covers DeepSpace runtime, budget metrics, Library layout,
authenticated route reachability, and homepage behavior. Treat the current
Playwright output as the source of truth; the older 2026-09-27 count is kept
only in the historical verification snapshot.

The production API image intentionally excludes `backend/tests`. The isolated
test runner builds a separate image and mounts the test checkout read-only; it
does not modify or restart the API image or active containers.

## DeepSpace release-focused checks

For changes to the durable runtime, queue, clarification resume, provider
routing, or webpage research path, run the focused checks before the full
suite:

```bash
./backend/scripts/test-isolated.sh -q tests/unit/test_deepspace_chat_service.py
./backend/scripts/test-isolated.sh -q \
  tests/unit/test_deepspace_runtime.py tests/unit/test_deepspace_run_events.py
./backend/scripts/test-isolated.sh -q \
  tests/unit/test_deepspace_tool_profiles.py tests/unit/test_provider_context_transport.py
```

The webpage research acceptance path proves the full sequence
`web_search -> url_read -> bounded source text -> citation`. A search-result
snippet alone is not an acceptable page-fetch test. The focused coverage also
checks direct HTTPS URL routing, private-target rejection, and optional
JavaScript-shell rendering.

The current workspace also contains new migrations for queued turns, request
metrics, runtime cascades, and context summaries. A release test must apply
the full Alembic history to a fresh database and upgrade an existing database
before worker startup is considered safe.
