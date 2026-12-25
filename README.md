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
| DeepSpace                     | Durable AI conversations, provider selection, tool use, approvals, queued work, retries, memory, document context, research, and generated artifacts.                     | Model calls require a configured provider. Sandboxed execution, interactive headless browser use, scheduled tasks, and voice have additional service or deployment requirements. See the [runtime guide](backend/docs/deepspace/04-deepspace-agent-runtime.md), [operations runbook](backend/docs/deepspace/05-deepspace-operations-runbook.md), and [native browser use](backend/docs/capabilities/15-native-browser-use.md). |
| Aevora voice assistant        | Real-time voice companion with native Live and cross-platform STT-LLM-TTS pipeline modes, on-device wake word, WebGL2 orb, offline composer dictation, and voice provider integrations. | Runs natively in the FastAPI backend and Next.js/Electron frontend over WebSocket PCM16 streaming with no external LiveKit SFU server. Interactive voice requires a configured voice provider (Gemini Live, OpenAI Live, or Cartesia); offline dictation uses built-in CPU ONNX models. See the [Aevora architecture](backend/docs/aevora/README.md) and [voice guide](backend/docs/capabilities/11-voice-and-realtime-audio.md). |
| Workspace productivity        | Persistent todos, proactive daily briefing (OpenUI-rendered page assembled from 14 data lanes), explicit user memory manager, unified mail and calendar triage, custom personas and playbooks, pinned bookmarks, desktop quick spotlight, and hands-free Aevora wake word. | All workspace endpoints enforce tenant and user isolation. Mail and calendar triage connect through configured MCP accounts; local workspace features work out of the box. See the [workspace productivity guide](backend/docs/capabilities/13-workspace-productivity-and-desktop.md), [Daily Briefing OpenUI](backend/docs/capabilities/16-daily-briefing-openui.md), and [in-app documentation](frontend/app/documentation/workspace-productivity/page.tsx). |
| Qel Connect and collaboration | Membership and invitations, shared documents, Qel Connect chat, notifications, blocking, user-submitted reports, and moderation history.                                   | Qel Connect rooms are documented as experimental beta pending external staging and real-device verification. See the [Qel Connect guide](backend/docs/library/12-collection-rooms.md) and [hardening and release boundaries](backend/docs/release/collection-bridge-hardening.md).                                                     |
| Proactive automations         | Time-based and Composio event-triggered workflows, plain-English drafting, fail-closed event confirmation, dedicated isolated DeepSpace sessions, Query, and Aevora run targets, plus proactive todo, meeting, and briefing announcements. | Requires `AVERQEL_PUBLIC_ORIGIN` for Composio webhook delivery and Celery Beat with the `deepspace` queue. Automation runs are tenant and user scoped; confirmation is explicit and fail-closed. See [proactive automations](backend/docs/capabilities/14-proactive-automations-and-aevora.md) and [scheduled jobs](backend/docs/capabilities/05-scheduled-jobs.md). |
| MCP app connections           | Composio's live app/tool catalog, per-account encrypted project keys, user-owned app sessions, tool policies, and approval for writes, deletions, and external messages. | Each user supplies a Composio project key; OAuth apps also need the deployment callback origin. See the [MCP guide](backend/docs/capabilities/06-mcp-connections.md) and [Composio setup](backend/docs/capabilities/mcp/03-composio-hosted-mcp.md). |
| Feedback and support          | Feedback submissions and campaigns, support tickets, public replies, internal notes, status and priority workflows, attachments, notifications, and admin queues.         | Email notifications require SMTP configuration, a running worker, and Celery Beat. There is no paid-subscription or payment lifecycle integration. See [feedback, support, and notifications](backend/docs/platform/05-feedback-support-notifications.md).                                                                           |
| Identity and administration   | Tenant and role-aware workspace access, account and session controls, security settings, and authorized admin surfaces for operations and governance.                     | Optional identity providers need configuration; platform administration requires allowlisting, TOTP, and route permissions. See the [OAuth and MFA guide](backend/docs/platform/02-auth-oauth-login.md) and [admin modules guide](backend/docs/platform/06-platform-administration.md). |
| Web and desktop               | Next.js browser workspace and Electron packaging for Linux, Windows, and macOS.                                                                                           | Desktop release assets are published through the separate manual desktop-artifact workflow. See the [frontend guide](frontend/README.md) and [desktop guide](applications/desktop/README.md).                                                                                                                                                          |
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
sandboxing, interactive headless browser use, push, proactive automations, and
scheduled execution require their respective deployment services and
configuration; they are disabled or not externally reachable until configured.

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
      |   |   +-----------> Redis queues and event coordination
      |   |   +-----------> MinIO private objects + ClamAV scanning
      |   +---------------> browser-worker (headless Chromium, browser-use profile)
      |   +---------------> browser-egress-proxy (Squid HTTPS egress, browser-use profile)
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
| `browser-worker`, `browser-egress-proxy`                                 | Isolated headless Chromium automation worker and Squid HTTPS egress proxy, `browser-use` Compose profile only, disabled by default. See [native browser use](backend/docs/capabilities/15-native-browser-use.md). |
| External providers                                                        | Model, OAuth, MCP, mail, push, and voice services are external boundaries and require feature-specific credentials and setup.                                    |

Aevora voice runs natively inside the FastAPI backend and Next.js/Electron
frontend over WebSocket PCM16 streaming (with optional WebRTC `RTCDataChannel`
transport). It uses `sherpa-onnx` CPU inference for offline speech recognition
and built-in local ONNX models for text-to-speech, requiring no external
LiveKit SFU server, TURN infrastructure, or SIP gateway. Interactive voice
sessions connect to configured voice providers (Gemini Live, OpenAI Live, or
Cartesia) through the provider registry. Offline composer dictation streams
16 kHz mono PCM from an AudioWorklet to the backend's streaming STT endpoint.
See the [Aevora architecture](backend/docs/aevora/README.md) and
[voice and realtime guide](backend/docs/capabilities/11-voice-and-realtime-audio.md).

## Repository map

| Path                    | Purpose                                                                                                                                                    |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend/`             | Next.js workspace, dashboard, browser flows, and frontend checks.                                                                                          |
| `backend/`              | FastAPI application, workers, Alembic migrations, local and production Compose files.                                                                      |
| `applications/desktop/` | Electron app and platform packaging.                                                                                                                       |
| `backend/docs/`         | Feature contracts, user guides, security boundaries, release evidence, and operator runbooks. Start at [`backend/docs/README.md`](backend/docs/README.md). |
| `.github/workflows/`    | CI, Release Please, desktop-artifact, and manual VPS deployment workflows.                                                                                 |

## Where to start

| If you are…                       | Start here                                                                                                                                                                                                                                                                                                |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Exploring AverQel                 | Visit the [project website](https://averqel.com), browse the [published releases](https://github.com/sainibhaowal/AverQel/releases), and use the [support guide](SUPPORT.md) for product questions.                                                                                                       |
| Evaluating or reviewing the code  | Read the capability and privacy notes above, then [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), and the [CI workflow](.github/workflows/ci.yml).                                                                     |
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
- Docker Engine and Docker Compose with BuildKit enabled for backend services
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

CI runs the full quality suite on code pull requests and their updates. Release
Please pull requests run only a lightweight release-metadata check. Pushes to
`main` also run the full suite so a maintainer can verify the exact commit before
manually starting a source release or VPS deployment. Merge-queue runs still use
the full suite.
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
bash ../.github/scripts/run-backend-gate.sh pip-audit
```

See the [backend testing guide](backend/docs/platform/03-testing.md) for test
selection and database setup. Run authenticated end-to-end checks against an
isolated staging environment with synthetic accounts and data; local unit or
integration tests do not establish production deployment status.

## Releases and deployment

Version calculation and source publication use the official
**Release Please** GitHub Action. Maintainers run it manually from `main` after
CI passes. After the reviewed release PR is merged and CI passes on the new
`main` commit, run Release Please manually again to create the source tag and
GitHub Release. Merging either PR does not start Release Please automatically.
CI, source release, desktop packages, and VPS deployment remain separate
stages:

| Stage | What it does | When it runs |
| --- | --- | --- |
| **CI** | Runs the full quality gates on code PRs. Release Please PRs receive only the required release-metadata check. | On code PR open/update, merge-queue checks, manual dispatch, and every push to `main` so the tagged release commit carries a green `CI Passed` result. |
| **Release Please PR** | Reads Conventional Commit history since the previous release and opens or updates one release PR. The PR contains the version-file and manifest updates, the cumulative `VERSION/CHANGELOG.md` update, and a per-version `VERSION/vX.Y.Z.md` notes file. A maintainer reviews and merges it under `main` branch protection. | A maintainer manually runs **release-please** from `main` after `CI Passed` succeeds. |
| **Publish source release** | After the reviewed release PR is merged, Release Please creates its `vX.Y.Z` tag and GitHub source release using the generated notes. GitHub provides source ZIP and tarball links for the tag. | A maintainer manually runs **release-please** again from `main` after CI succeeds on the merge commit. |
| **Desktop build and publish** | Builds and validates Linux AppImage, `.deb`, and `.rpm` packages for x64 and ARM64, Windows `.exe` installers for x64 and ARM64, and macOS `.dmg` images for x64, ARM64, and universal. It uploads checksums, a release manifest, and packages to the existing GitHub Release without changing its notes or tag. | A separate desktop packaging workflow, after the source release is published. |
| **VPS deployment** | Builds, tests, scans, and signs API, worker, and frontend images from the exact current `main` commit, then deploys that version to the VPS with readiness checks and automatic rollback. | Separately run **Deploy - Manual Docker Build and VPS** from protected `main` once the current `main` commit has a green `CI Passed` check. |

The Release Please workflow is manual-only and rejects runs outside `main` or
before `CI Passed` succeeds for the selected commit. Run it from GitHub Actions
after releasable commits reach `main` to open or update the reviewed release
PR. After merging that PR and waiting for CI on the resulting `main` commit,
run it again to publish the tag and source release. It uses the
`RELEASE_PLEASE_TOKEN` repository secret for these changes. Configure the token
with repository contents, pull requests, and issues read/write access. Protect
`main` with the required `CI Passed` check and human review. The workflow does
not auto-merge its release PR. Desktop builds are a separate manual workflow
and upload assets to the already published release. VPS deployment is a
third, separate manual workflow.

API startup runs `alembic upgrade heads` before serving requests. Desktop
publication does not update the web app or backend. The VPS workflow has no
dispatch inputs and deploys the exact current `main` commit after verifying a
successful `CI Passed` check and that the selected commit is still `main`.
Uncommitted changes and commits on another branch are not deployed. A
canonical `vX.Y.Z` tag on the commit supplies the image version. For an
untagged commit, the workflow uses the highest canonical tag reachable from
that commit plus the immutable `-main.<sha12>` suffix; if there is no earlier
release tag, the base is `v0.0.0`. The dashboard badge shows the base release,
`main`, and the short commit SHA, while image tags and health/manifests retain
the full immutable build identifier.
The workflow checks that the frontend bundle and running VPS container match
the selected commit, then verifies the public API readiness response and the
immutable frontend manifest at `/dashboard/deployment/<sha>.json`. The origin
root belongs to the separate landing site and is not used as the app release
check. If the frontend container is healthy but its public app route serves a
missing or stale manifest, the run reports the mismatch without rolling back
the new container so gateway routing can be investigated directly.
After the image build, the workflow rechecks that `main` has not moved. The
production Compose file waits for the frontend's HTTP health check before it
reports the service ready. The current
deployment still replaces fixed-name Compose services in place; these checks do not provide blue/green zero-downtime
traffic switching. The public Caddy gateway is managed separately from the
application Compose stack, so uninterrupted cutover requires gateway routing
to be brought under the deployment's controlled blue/green procedure first.

The VPS workflow checks that images still match the selected `main` commit SHA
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

### In-app user documentation

- [Documentation home](AverQel%20Web/app/documentation/page.tsx)
- [What is AverQel?](AverQel%20Web/app/documentation/what-is-averqel/page.tsx)
- [Getting started](AverQel%20Web/app/documentation/getting-started/page.tsx)
- [Product overview](AverQel%20Web/app/documentation/features/page.tsx)
- [Documents Hub](AverQel%20Web/app/documentation/documents-hub/page.tsx)
- [DeepSpace and its working Library](AverQel%20Web/app/documentation/deepspace/page.tsx)
- [Grounded Query](AverQel%20Web/app/documentation/grounded-query/page.tsx)
- [Voice and Aevora](AverQel%20Web/app/documentation/voice/page.tsx)
- [Workspace productivity](AverQel%20Web/app/documentation/workspace-productivity/page.tsx)
- [Agent Skills (`SKILL.md`)](AverQel%20Web/app/documentation/skills/page.tsx)
- [Desktop app & Local Bridge](AverQel%20Web/app/documentation/desktop-app/page.tsx)
- [Native Android app](AverQel%20Web/app/documentation/mobile-app/page.tsx)
- [Self-Host CLI](AverQel%20Web/app/documentation/self-host-cli/page.tsx)
- [Memory workspace](AverQel%20Web/app/documentation/memory-workspace/page.tsx)
- [Qel Connect and encryption boundaries](AverQel%20Web/app/documentation/collections-sharing/page.tsx)
- [AI providers](AverQel%20Web/app/documentation/providers/page.tsx)
- [MCP connectors](AverQel%20Web/app/documentation/connectors-mcp/page.tsx)
- [Notifications & Quiet Hours](AverQel%20Web/app/documentation/notifications/page.tsx)
- [Privacy and security](AverQel%20Web/app/documentation/privacy-security/page.tsx)

### Backend documentation

- [Backend documentation index](backend/docs/README.md)
- [Master Architecture & Engineering Guide (diagrams + timeline)](backend/docs/architecture/platform-capabilities-master-guide.md)
- [Aevora native voice architecture](backend/docs/aevora/README.md)
- [Voice and realtime audio](backend/docs/capabilities/11-voice-and-realtime-audio.md)
- [Workspace productivity and desktop controls](backend/docs/capabilities/13-workspace-productivity-and-desktop.md)
- [Daily Briefing OpenUI](backend/docs/capabilities/16-daily-briefing-openui.md)
- [Proactive automations, system workflows, and Aevora alerts](backend/docs/capabilities/14-proactive-automations-and-aevora.md)
- [Native browser use (DeepSpace + Aevora)](backend/docs/capabilities/15-native-browser-use.md)
- [Agent Skills (`SKILL.md`, 3-stage hybrid + JIT)](backend/docs/capabilities/17-agent-skills.md)
- [Local Desktop Bridge (outbound WebSocket & multi-worker notes)](backend/docs/capabilities/18-desktop-bridge.md)
- [Mobile app (Native Android Kotlin/Gradle)](backend/docs/capabilities/19-mobile-app.md)
- [Self-Host CLI (`packages/cli`)](backend/docs/capabilities/20-self-host-cli.md)
- [Documents Hub user guide](backend/docs/library/09-documents-hub-user-guide.md)
- [DeepSpace runtime & ToolLoopGuard](backend/docs/deepspace/04-deepspace-agent-runtime.md)
- [Qel Connect chat and rooms](backend/docs/library/11-collection-chat.md)
- [Feedback, support, Quiet Hours, and notifications](backend/docs/platform/05-feedback-support-notifications.md)
- [MCP connections](backend/docs/capabilities/06-mcp-connections.md)
- [Composio hosted MCP apps](backend/docs/capabilities/mcp/03-composio-hosted-mcp.md)
- [Platform administration](backend/docs/platform/06-platform-administration.md)
- [Storage recovery and retention](backend/docs/storage/01-storage-backup-and-disaster-recovery.md)

### Project guides

- [Frontend and DeepSpace guide](frontend/README.md)
- [Electron desktop guide](applications/desktop/README.md)
- [Mobile app guide](applications/mobile/README.md)
- [Self-Host CLI guide](packages/cli/README.md)
- [Support guide](SUPPORT.md)
- [Changelog](VERSION/CHANGELOG.md)

## License and community

AverQel is open source under the [Apache License 2.0](LICENSE). Third-party
dependencies and bundled runtimes retain their own licenses. The license does
not grant use of AverQel trademarks or logos for unrelated branding; see
[`TRADEMARKS.md`](TRADEMARKS.md), [`BRAND.md`](BRAND.md), and [`NOTICE`](NOTICE).

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Contributions are
welcome through reviewed pull requests.
