# 03. Current worktree change and release index

**Reviewed:** 2026-10-20. This index points reviewers to current implementation
contracts and separates source-code state from database and deployment state.
The inspected checkout contains uncommitted changes. This index is not a
production certification.

> **Superseded for migration heads and post-v1.8.0 features (2026-12-23):**
> the two-head statement and dated evidence below are historical. The current
> single source head is `20261222_0001`, and committed/working-tree changes
> since `v1.8.0` (native browser use, Daily Briefing/OpenUI, proactive
> automations, realtime singleton, quota locks, Caddy routing) are indexed in
> [`05-post-v1-8-0-change-index.md`](05-post-v1-8-0-change-index.md). Historical
> verification records below remain valid only for their stated dates/targets.

## Product areas and implementation guides

### Documents Hub

- User journey and access tiers:
  [`../library/09-documents-hub-user-guide.md`](../library/09-documents-hub-user-guide.md).
- Ingestion, extraction, OCR, recovery, and security:
  [`../library/05-documents-production.md`](../library/05-documents-production.md),
  [`../library/06-ingestion-ocr.md`](../library/06-ingestion-ocr.md), and
  [`../library/08-ingestion-recovery-security-observability.md`](../library/08-ingestion-recovery-security-observability.md).
- Organization, collaboration, webhooks, and API contracts:
  [`../library/07-documents-hub-workflows.md`](../library/07-documents-hub-workflows.md).

### Query

- Retrieval and source-document behavior:
  [`../capabilities/02-document-intelligence.md`](../capabilities/02-document-intelligence.md)
  and [`../capabilities/07-ocr-rag-library-sandbox-artifacts.md`](../capabilities/07-ocr-rag-library-sandbox-artifacts.md).

### DeepSpace

- Runtime, queueing, retries, tools, and durable events:
  [`../deepspace/04-deepspace-agent-runtime.md`](../deepspace/04-deepspace-agent-runtime.md)
  and [`../deepspace/05-deepspace-operations-runbook.md`](../deepspace/05-deepspace-operations-runbook.md).
- DeepSpace working Library attachments:
  [`../deepspace/09-composer-library-attachments.md`](../deepspace/09-composer-library-attachments.md).
- Memory lifecycle and context retrieval:
  [`../deepspace/10-deepspace-memory-moderation.md`](../deepspace/10-deepspace-memory-moderation.md)
  and [`../deepspace/08-selective-context-retrieval.md`](../deepspace/08-selective-context-retrieval.md).
- Research, sandbox, artifacts, schedules, MCP, and voice are indexed in
  [`../README.md`](../README.md) under Capabilities and DeepSpace.

### Electron desktop

- Packaging targets, app-icon sizing, local setup, and window behavior:
  [`../../../applications/desktop/README.md`](../../../applications/desktop/README.md).
- The current shell has no notification-area tray icon. Closing the window
  exits AverQel; minimizing leaves it in the taskbar. A second launch focuses
  the existing window instead of creating another process.

### MCP and Composio

- Current hosted app catalog, user-owned project keys, callback, data handling,
  and troubleshooting:
  [`../capabilities/mcp/03-composio-hosted-mcp.md`](../capabilities/mcp/03-composio-hosted-mcp.md).
- Shared MCP runtime, broker, ownership, policy, and approval contract:
  [`../capabilities/06-mcp-connections.md`](../capabilities/06-mcp-connections.md).
- The current Marketplace uses Composio's live catalog. Each user supplies an
  encrypted project key scoped to their tenant/account; the running backend
  decrypts it for Composio requests. OAuth apps require the configured public
  callback origin. Source implementation does not establish live deployment
  readiness.

Documents Hub owns source files; Query retrieves evidence from eligible
sources; DeepSpace has a separate working Library for conversation files and
outputs. Do not use “Library” without naming which product area it belongs to.

### Collections, support, and notifications

- Collection chat and encryption custody:
  [`../library/10-collection-chat-encryption.md`](../library/10-collection-chat-encryption.md),
  [`../library/11-collection-chat.md`](../library/11-collection-chat.md), and
  [`../library/12-collection-rooms.md`](../library/12-collection-rooms.md).
- Collection hardening, report moderation, migration, and deployment limits:
  [`collection-bridge-hardening.md`](collection-bridge-hardening.md).
- Feedback, ticket conversations, attachments, notification preferences,
  email outbox, and rollout evidence:
  [`../platform/05-feedback-support-notifications.md`](../platform/05-feedback-support-notifications.md).
- Six platform-admin modules, access requirements, UTC timestamps, audit
  outcomes, short identifiers, and encryption boundaries:
  [`../platform/06-platform-administration.md`](../platform/06-platform-administration.md).

Collections are experimental beta in this repository. Their current chat
encryption is not zero-knowledge or server-blind end-to-end encryption. The
collection moderation queue is tenant-scoped report triage for users assigned
the `collection_moderator` role; its response schema does not include chat
message bodies. New support and feedback text and attachments are stored as
readable content for authorized service and queue administrators. Existing
records created with the previous browser-encryption flow remain encrypted and
are not readable in the current interface. Legacy support and feedback manager
roles do not grant access to either platform queue, and the platform staff-role
assignment endpoint has been removed.

### Identity, settings, and storage

- OAuth and authentication:
  [`../platform/02-auth-oauth-login.md`](../platform/02-auth-oauth-login.md).
- Platform-admin route access, six admin modules, audit display, and encryption
  distinctions:
  [`../platform/06-platform-administration.md`](../platform/06-platform-administration.md).
- Tenant storage plans:
  [`../deepspace/06-deepspace-plan-storage.md`](../deepspace/06-deepspace-plan-storage.md).
- Retention and recovery:
  [`../storage/02-storage-retention-production-guide.md`](../storage/02-storage-retention-production-guide.md)
  and [`../storage/01-storage-backup-and-disaster-recovery.md`](../storage/01-storage-backup-and-disaster-recovery.md).

## Migration and environment status

The checked source migration graph has two heads, `20261028_0001` and
`20261206_0001`. This was verified with `alembic heads` in the current API
container on 2026-12-06. That command reads the source migration graph; it does
not inspect a database.

On 2026-12-06, the local Compose API reported `AKS_ENV=staging` and connected
to PostgreSQL 15.4 database `knowledge`. The staging migration was applied via
a one-off API container, followed by the bounded Query FTS backfill. The target
reported Alembic revisions `20261028_0001` and `20261206_0001`, six document
chunks, zero chunks missing `search_vector_simple`, and valid GIN indexes for
both `search_vector` and `search_vector_simple`. Only the API service was
recreated; its live and ready health routes returned HTTP 200. A read-only
keyword-search smoke through `ChunksRepository` completed without SQL errors.
This is evidence for that local Compose staging target, not for hosted staging
or production.

Apply source migrations to a disposable isolated database before release, then
follow the documented staging migration and feature-smoke procedure for each
other target. Record the target, release commit, migration heads, and results.
Do not infer database or deployment state from the source migration graph.

## Verification evidence and limits

- On 2026-12-06, multilingual keyword search unit tests passed (4/4) and the
  isolated PostgreSQL Query API, retrieval, and security selection passed
  (8/8). Ruff,
  Black, and targeted mypy checks passed. The API image built successfully;
  the local Compose staging API was recreated and healthy after migration and
  backfill. These results validate the selected local staging target only.

- On 2026-10-20, desktop lifecycle tests passed (2/2), title-bar/preload tests
  passed (3/3), and a Linux `.deb` was built and inspected locally. The package
  was not installed. The full desktop suite reported 28 passes and one existing
  brand-asset staging mismatch. The frontend production build stopped at
  unrelated type errors in generated admin route references and
  `app/dashboard/layout.tsx`; the package therefore used the existing
  `frontend/out`. These checks do not establish installed-app or deployment
  state.
- On 2026-10-20, a documentation audit covered all 100 tracked and untracked
  source Markdown files. All 273 local links and Markdown heading fragments
  resolved, and `git diff --check -- '*.md' '*.MD'` passed. External URL
  reachability was not checked.

- On 2026-10-05, the documentation-focused frontend checks passed: Vitest
  reported 4 files and 10 tests passed; TypeScript, ESLint for the updated
  memory guide, and the production build passed; the build generated 88 pages.
  A repository Markdown local-link scan and `git diff --check` also passed.
  These checks validate the documentation routes and local source only.
- The full-suite and browser results in the 2026-09-27 release reports are
  historical local evidence. They do not validate changes added afterward.
- The 2026-10-03 support/notification rollout record reports a targeted 47-test
  regression selection and local frontend lint, TypeScript, and production
  image build; its database observation stopped at `0011`.
- SMTP was not live-tested in that record. Email needs valid deployment SMTP,
  worker, and scheduler configuration. No paid-subscription lifecycle source
  exists; provider notifications are from explicit tests, not continuous
  monitoring.
- The source graph currently includes Composio credential migrations through
  `20261019_0004`; no target database or live Composio OAuth/tool flow was
  inspected during this documentation pass.

Use [`01-end-to-end-handoff.md`](01-end-to-end-handoff.md) for release gates
and [`02-production-e2e-verification.md`](02-production-e2e-verification.md)
for dated test evidence. Each result must identify the exact commit,
environment, migration head, and test inputs.
