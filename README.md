<p align="center">
  <img src="Docs/brand/averqel-readme-banner.svg" alt="AverQel - Intelligence All You Need" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/sainibhaowal/AverQel/actions/workflows/ci.yml"><img src="https://github.com/sainibhaowal/AverQel/actions/workflows/ci.yml/badge.svg" alt="CI status" /></a>
  <a href="https://github.com/sainibhaowal/AverQel/releases"><img src="https://img.shields.io/github/v/release/sainibhaowal/AverQel?display_name=tag&sort=semver&color=0d9488" alt="Latest release" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-0d9488" alt="Apache 2.0 license" /></a>
  <a href="https://averqel.com"><img src="https://img.shields.io/badge/website-averqel.com-00b8ff" alt="AverQel website" /></a>
</p>

# AverQel

**AverQel is an open-source workspace for documents, knowledge, connected
tools, and AI-assisted work.** It combines a web and desktop workspace, a
tenant-aware API, background processing, and optional provider integrations.

The repository includes application code, local and production Compose files,
CI and release workflows, and operational documentation. A feature present in
the source is not by itself proof that it is enabled, externally configured,
or verified in a particular deployment. The [release and deployment section](#releases-and-deployment)
explains that distinction and the release path.

## Product capabilities

| Area                          | What it provides                                                                                                                                                          | Status and details                                                                                                                                                                                                                                                                                                                   |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Documents Hub                 | Private document upload, malware scanning, OCR and extraction, indexing, search, previews, version history, sharing, collaboration, organization, and recovery workflows. | Requires the API, ingestion workers, private object storage, and configured malware scanner. See the [user guide](backend/docs/library/09-documents-hub-user-guide.md) and [production contract](backend/docs/library/05-documents-production.md).                                                                                   |
| Query                         | Retrieval-first questions over documents the authenticated user is allowed to access, with source references and query history.                                           | Depends on successfully processed sources and a configured answer provider; retrieval and generated answers can be incomplete. See [Grounded Query in the in-app documentation](frontend/app/documentation/grounded-query/page.tsx).                                                                                                 |
| DeepSpace                     | Durable AI conversations, provider selection, tool use, approvals, queued work, retries, memory, document context, research, and generated artifacts.                     | Model calls require a configured provider. Sandboxed execution, browser rendering, scheduled tasks, and voice have additional service or deployment requirements. See the [runtime guide](backend/docs/deepspace/04-deepspace-agent-runtime.md) and [operations runbook](backend/docs/deepspace/05-deepspace-operations-runbook.md). |
| Qel Connect and collaboration | Membership and invitations, shared documents, Qel Connect chat, notifications, blocking, user-submitted reports, and moderation history.                                   | Qel Connect rooms are documented as experimental beta pending external staging and real-device verification. See the [Qel Connect guide](backend/docs/library/12-collection-rooms.md) and [hardening and release boundaries](backend/docs/release/collection-bridge-hardening.md).                                                     |
| MCP app connections           | Composio's live app/tool catalog, per-account encrypted project keys, user-owned app sessions, tool policies, and approval for writes, deletions, and external messages. | Each user supplies a Composio project key; OAuth apps also need the deployment callback origin. See the [MCP guide](backend/docs/capabilities/06-mcp-connections.md) and [Composio setup](backend/docs/capabilities/mcp/03-composio-hosted-mcp.md). |
| Feedback and support          | Feedback submissions and campaigns, support tickets, public replies, internal notes, status and priority workflows, attachments, notifications, and admin queues.         | Email notifications require SMTP configuration, a running worker, and Celery Beat. There is no paid-subscription or payment lifecycle integration. See [feedback, support, and notifications](backend/docs/platform/05-feedback-support-notifications.md).                                                                           |
| Identity and administration   | Tenant and role-aware workspace access, account and session controls, security settings, and authorized admin surfaces for operations and governance.                     | Optional identity providers need configuration; platform administration requires allowlisting, TOTP, and route permissions. See the [OAuth and MFA guide](backend/docs/platform/02-auth-oauth-login.md) and [admin modules guide](backend/docs/platform/06-platform-administration.md). |
| Web and desktop               | Next.js browser workspace and Electron packaging for Linux, Windows, and macOS.                                                                                           | Desktop release assets are published through the manual release workflow. See the [frontend guide](frontend/README.md) and [desktop guide](applications/desktop/README.md).                                                                                                                                                          |
| Storage lifecycle             | Tenant retention settings, previews, reversible metadata-only archive and restore paths, and recovery controls.                                                           | Automatic archive remains disabled in production/VPS until the documented external restore and staging gates pass. Permanent purge through this lifecycle feature is disabled. See the [storage production guide](backend/docs/storage/02-storage-retention-production-guide.md).                                                    |

### Qel Connect moderation and privacy

The Qel Connect moderation queue is for reviewing **reports submitted by
Qel Connect members**. Tenant admins can review and update reports belonging to
their authenticated tenant; API authorization and tenant filters apply in
addition to the admin-only dashboard route. It is not a browser for users'
Qel Connect spaces or private chat history. Moderators receive the report details and
append-only moderation history; chat message bodies are not exposed in the
moderation queue. See the [moderation release contract](backend/docs/release/collection-bridge-hardening.md).

Qel Connect chat has separate encryption paths. Do not describe the optional
server-mediated sealed-chat mode as zero-knowledge or as Signal/libsignal
end-to-end encryption: the server can open that mode's messages for authorized
members. The exact custody boundary and configuration are in the [sealed-chat documentation](backend/docs/library/10-collection-chat-encryption.md)
and [collection chat contract](backend/docs/library/11-collection-chat.md).
The browser encryption helper derives its key from the Qel Connect ID and
connection code, which the Qel Connect API returns to authorized clients; this
also does not establish a server-blind key boundary. Shared source documents
remain server-readable for normal processing. Qel Connect remains experimental
beta until target-deployment release gates are recorded.

### Product-area boundaries

Documents Hub manages source documents. Query retrieves evidence from
accessible sources for focused questions. DeepSpace is the broader
conversation-led workspace and has its own Library for working attachments and
outputs. These areas have separate routes, data lifecycles, and permissions;
the DeepSpace Library is not another name for Documents Hub. See the
[in-app product documentation](frontend/app/documentation/page.tsx) for the
user-facing navigation map. Optional capabilities such as email, voice,
sandboxing, browser rendering, push, and scheduled execution require their
respective deployment services and configuration.

## Architecture

The production stack is defined in
[`backend/docker-compose.prod.yml`](backend/docker-compose.prod.yml). This
diagram summarizes its main request and processing paths; external providers
and optional services still need their own configuration.

```text
Browser or Electron client
          |
          v
    Next.js frontend
          |
          v
    FastAPI API ----------> configured model and OAuth providers
      |   |   |  \--------> Composio-hosted MCP apps (account-scoped)
      |   |   |  \--------> SearXNG and isolated research renderer
      |   |   |
      |   |   +-----------> PostgreSQL with pgvector
      |   +---------------> Redis queues and event coordination
      +-------------------> MinIO private objects + ClamAV scanning
          |
          +--------------- Celery worker roles:
                            DeepSpace, light/heavy ingestion, Library, dataset,
                            MCP, collection push, maintenance, scheduler
```

| Service or boundary                                                       | Responsibility                                                                                                                                                   |
| ------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend`                                                                | Serves the Next.js application and proxies configured API requests.                                                                                              |
| `api`                                                                     | Authenticated FastAPI endpoints and request orchestration. Its startup script applies Alembic migrations and seeds integrations plus code-reviewed MCP metadata; Composio's live app catalog is fetched per user. |
| `worker`, `ingestion-worker`, `ingestion-heavy-worker`, `library-worker`, `dataset-worker` | Run DeepSpace, separately bounded light/heavy document ingestion, Library, and dataset background work on dedicated queues. |
| `mcp-worker`, `collection-push-worker`, `maintenance-worker`, `scheduler` | Connector tasks, collection push outbox, maintenance tasks, and scheduled Celery jobs.                                                                           |
| `postgres`, `redis`, `minio`, `clamav`                                    | Durable relational and vector data, queues and coordination, private object storage, and malware scanning.                                                       |
| `inference`, `searxng`                                                    | Local model inference and server-side search services used by configured paths.                                                                                  |
| `sandbox-executor`, `research-renderer`, `research-egress-proxy`          | Isolated execution and browser research services defined in production Compose. Keep their network and environment settings aligned with the security runbooks.  |
| External providers                                                        | Model, OAuth, MCP, mail, push, and voice services are external boundaries and require feature-specific credentials and setup.                                    |

The production Compose file does not start a LiveKit server. Voice support
requires a separately deployed and configured LiveKit service and voice agent;
the Python LiveKit client dependency alone is not a voice deployment. See the
[voice and realtime guide](backend/docs/capabilities/11-voice-and-realtime-audio.md).

## Repository map

| Path                    | Purpose                                                                                                                                                    |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend/`             | Next.js workspace, dashboard, browser flows, and frontend checks.                                                                                          |
| `backend/`              | FastAPI application, workers, Alembic migrations, local and production Compose files.                                                                      |
| `applications/desktop/` | Electron app and platform packaging.                                                                                                                       |
| `backend/docs/`         | Feature contracts, user guides, security boundaries, release evidence, and operator runbooks. Start at [`backend/docs/README.md`](backend/docs/README.md). |
| `.github/workflows/`    | CI, manual release, and manual VPS deployment workflows.                                                                                                   |

## Where to start

| If you are…                       | Start here                                                                                                                                                                                                                                                                                                |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Exploring AverQel                 | Visit the [project website](https://averqel.com), browse the [published releases](https://github.com/sainibhaowal/AverQel/releases), and use the [support guide](SUPPORT.md) for product questions.                                                                                                       |
| Evaluating or reviewing the code  | Read the capability and privacy notes above, then [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), the [CI workflow](.github/workflows/ci.yml), and the [pull request template](.github/PULL_REQUEST_TEMPLATE.md).                                                                     |
| Self-hosting or operating AverQel | Review [`backend/docker-compose.prod.yml`](backend/docker-compose.prod.yml), the [VPS environment template](backend/.env.vps.example), the [deployment workflow](.github/workflows/deploy-vps.yml), and the [backup and recovery guide](backend/docs/storage/01-storage-backup-and-disaster-recovery.md). |

The [backend documentation index](backend/docs/README.md) links the detailed
feature contracts and runbooks. Status descriptions in those documents may be
specific to a commit or environment; verify their recorded date and target
before using them to approve a production rollout.

## Local development

### Requirements

- Node.js 22
- pnpm 10.28.2
- Python 3.12 for backend development
- Docker Engine and Docker Compose for backend services
- Provider credentials only for the integrations being exercised

Enable the pinned package manager and install frontend and desktop dependencies:

```bash
corepack enable
corepack prepare pnpm@10.28.2 --activate
pnpm --dir frontend install --frozen-lockfile
pnpm --dir applications/desktop install --frozen-lockfile
```

Start the Electron development experience:

```bash
pnpm electron dev
```

The frontend development server defaults to `http://127.0.0.1:1030`. Backend
services require environment configuration, data stores, and worker processes;
follow the [documentation index](backend/docs/README.md) and
[Electron guide](applications/desktop/README.md) for the selected local setup.

Never commit `.env` files, provider secrets, OAuth credentials, SSH keys,
encryption keyrings, or model files.

## Development and quality checks

Use a short-lived branch from the latest `main`, make a focused change, add or
update relevant tests and documentation, and submit a reviewed pull request.
`main` is protected; direct pushes, force pushes, and unreviewed production
changes are not the normal contribution path. See [CONTRIBUTING.md](CONTRIBUTING.md).
Agent-assisted work follows the plan-first production and documentation
standard in [AGENT_ENGINEERING_STANDARD.md](AGENT_ENGINEERING_STANDARD.md),
with the shared entry point in [AGENTS.md](AGENTS.md).

CI runs for every pull request to `main`. It always checks the PR title,
deployment configuration, and workflow files, then runs the backend, frontend,
browser, integration, and provider suites selected for the changed paths.
Common local checks are:

```bash
# Frontend
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend e2e
pnpm --dir frontend build

# Backend, from backend/ with its Python environment active
ruff check .
black --check .
mypy .
bandit -r app -q --severity-level medium
pytest -q -m unit_no_db --dist=loadgroup
pip-audit -s osv -r requirements.txt -r requirements-dev.txt
```

See the [backend testing guide](backend/docs/platform/03-testing.md) for test
selection and database setup. Run authenticated end-to-end checks against an
isolated staging environment with synthetic accounts and data; local unit or
integration tests do not establish production deployment status.

## Releases and deployment

Version calculation and source publication run through the manually dispatched
**Release - Manual source release** workflow. CI, version review, source
publication, desktop package publication, and VPS deployment remain separate
stages:

| Stage | What it does | When it runs |
| --- | --- | --- |
| **CI** | Runs required quality gates for PRs, merged commits on `main`, and canonical release tags, including backend, frontend, browser, integration, deployment configuration, and workflow checks. | On every PR to `main`, each push to `main`, and every `v1.x.x` tag. |
| **Per-PR entry** | After a product PR merges, creates `CHANGELOGS/entries/PR-<number>.md` from its title and description, binds it to the merge commit, and opens an entry PR. It waits for required CI and merges automatically when checks pass; it never writes directly to `main`. Dependencies, excluded PRs, bot-authored PRs, and automation branches are skipped. | Automatically after an eligible PR merges into `main`; failed runs can be retried manually. |
| **Publish source release** | Calculates the next version, collects merged PR titles and descriptions since the previous tag, writes the changelog files, creates the immutable tag, and publishes the GitHub source release with the same notes, checksums, and manifest. GitHub provides source archives for the tag. | Manually dispatch **Release - Manual source release** once from protected `main` after merged PR CI is green. |
| **Desktop build and publish** | Builds and validates Linux AppImage, `.deb`, and `.rpm` packages for x64 and ARM64, plus Windows `.exe` installers for x64 and ARM64. It uploads checksums, a release manifest, and packages to the existing GitHub Release without changing its notes or tag. | A separate desktop packaging workflow, after the source release is published. |
| **VPS deployment** | Builds, tests, scans, and signs API, worker, and frontend images from the exact selected tag SHA, then deploys that version to the VPS with readiness checks and automatic rollback. | Separately run **Deploy - Manual Docker Build and VPS** from protected `main`, selecting the latest canonical tag after its GitHub Release is published. |

The manual source release workflow uses the GitHub Actions token with contents,
pull-request, and checks permissions and should be protected by a `release`
environment requiring the repository's configured reviewers. It requires a
successful `CI Passed` check on the exact source commit. Desktop builds are a
separate manual workflow and upload assets to that already published release.
VPS deployment is a third, separate manual workflow.

API startup runs `alembic upgrade heads` before serving requests. Desktop
publication does not update the web app or backend. The VPS workflow requires
the latest canonical tag with a published GitHub Release, verifies that it remains on
protected `main`, and rechecks the tag after image builds. A stale, unpublished,
or moved tag is rejected. Uncommitted changes and commits on another branch
are not deployed.
The workflow checks that the frontend bundle, running VPS container, and public
homepage match the selected commit's version and Git SHA. If the container is
healthy but the public page is stale, the run reports the mismatch without
rolling back the new container, so proxy or cache routing can be fixed directly.
After the image build, the workflow rechecks the selected tag and that it is
still the latest canonical tag and has a published release. The production
Compose file waits for the frontend's HTTP health check before it reports the
service ready. The current
deployment still replaces fixed-name Compose services in place; these checks do not provide blue/green zero-downtime
traffic switching. The public Caddy gateway is managed separately from the
application Compose stack, so uninterrupted cutover requires gateway routing
to be brought under the deployment's controlled blue/green procedure first.

The VPS workflow checks that images still match the selected release tag SHA
after building, verifies the deployed frontend version and health, and cleans up
only AverQel-owned images after successful public health checks. It does not
prune data volumes. Its Compose update is in-place; the separately managed VPS
gateway is not switched between parallel app slots, so the workflow does not
guarantee zero downtime. See the [VPS deployment guide](backend/docs/release/04-vps-deployment.md)
for the exact deployment and cleanup behavior.

Before relying on a release, review migration compatibility, keep a matching
PostgreSQL and object-storage backup, deploy and smoke-test in isolated
staging, and verify the required workers and feature-specific providers. The
workflow's health checks confirm service readiness and version; they do not
certify every user journey, external provider, or optional feature. Production
readiness is environment-specific and requires the operator's staging, backup,
security, and monitoring evidence. Do not infer that a deployment happened
from a successful local build or a checked-in workflow.

Desktop installers are GitHub Release assets and are not copied to the VPS.
The public landing page download links point to stable `releases/latest/download`
asset URLs, so publishing a release updates their download targets immediately.
The displayed website version is embedded in the deployed frontend image; it
changes only when the separate VPS deployment workflow publishes that image.

See the [deployment workflow](.github/workflows/deploy-vps.yml),
[release security policy](.github/RELEASE_SECURITY.md),
[backup and disaster recovery guide](backend/docs/storage/01-storage-backup-and-disaster-recovery.md),
[end-to-end release handoff](backend/docs/release/01-end-to-end-handoff.md),
and [production verification guide](backend/docs/release/02-production-e2e-verification.md).
Release evidence is time-sensitive; check its recorded date and target before
using it as evidence for a current deployment.

## Security and integrations

- API routes enforce authentication, authorization, and tenant-scoped access;
  the database also uses row-level security for protected records. Preserve
  those checks when extending a workflow.
- Provider credentials use encrypted backend secret handling. Saved credentials
  are not returned in API responses or sent to model prompts. MCP connections
  are tenant/user scoped. Composio's live catalog is supplied by Composio and
  is not an AverQel review of every listed app; ownership, tool policy, and
  side-effect approval rules still apply.
- Document uploads use private storage and the configured malware scanner.
  Production document readiness fails closed when required scanning is
  unavailable.
- Support and feedback message bodies and attachments are browser-encrypted
  for the submitter and the single platform-key owner. Other allowlisted admins
  cannot decrypt that content; routing metadata remains service-visible. This
  is not server-blind end-to-end encryption. Email is opt-in and requires SMTP
  configuration, a worker, and Celery Beat.
- Qel Connect moderation is tenant-admin report triage. It does not grant a
  platform-wide view of private Qel Connect spaces or message bodies.
- Optional browser research, sandboxing, push, voice, OAuth providers, and
  outbound email each have separate network, key, credential, or service
  requirements. Enable and validate only the paths configured for the
  deployment.

Read the [security policy](SECURITY.md) before reporting a vulnerability. Do
not include tokens, customer documents, production logs, or exploit details in
a public issue; use a private GitHub Security Advisory.

## Documentation

- [In-app user documentation](frontend/app/documentation/page.tsx)
- [Documents Hub](frontend/app/documentation/documents-hub/page.tsx)
- [DeepSpace and its working Library](frontend/app/documentation/deepspace/page.tsx)
- [Grounded Query](frontend/app/documentation/grounded-query/page.tsx)
- [Qel Connect and encryption boundaries](frontend/app/documentation/collections-sharing/page.tsx)
- [Notifications](frontend/app/documentation/notifications/page.tsx)
- [Backend documentation index](backend/docs/README.md)
- [Documents Hub user guide](backend/docs/library/09-documents-hub-user-guide.md)
- [DeepSpace runtime](backend/docs/deepspace/04-deepspace-agent-runtime.md)
- [Qel Connect chat and rooms](backend/docs/library/11-collection-chat.md)
- [Feedback, support, and notifications](backend/docs/platform/05-feedback-support-notifications.md)
- [MCP connections](backend/docs/capabilities/06-mcp-connections.md)
- [Composio hosted MCP apps](backend/docs/capabilities/mcp/03-composio-hosted-mcp.md)
- [Platform administration](backend/docs/platform/06-platform-administration.md)
- [Storage recovery and retention](backend/docs/storage/01-storage-backup-and-disaster-recovery.md)
- [Frontend and DeepSpace guide](frontend/README.md)
- [Electron desktop guide](applications/desktop/README.md)
- [Support guide](SUPPORT.md)
- [Changelog](CHANGELOGS/CHANGELOG.md)

## License and community

AverQel is open source under the [Apache License 2.0](LICENSE). Third-party
dependencies and bundled runtimes retain their own licenses. The license does
not grant use of AverQel trademarks or logos for unrelated branding; see
[`TRADEMARKS.md`](TRADEMARKS.md), [`BRAND.md`](BRAND.md), and [`NOTICE`](NOTICE).

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Contributions are
welcome through reviewed pull requests.
