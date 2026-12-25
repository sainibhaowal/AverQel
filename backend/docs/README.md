# AverQel backend documentation

This directory contains the implementation contracts, operational runbooks,
verification evidence, and release policies for AverQel. Read this file first;
the documents are grouped by the order in which the system is understood and
operated.

For end-user guides, open `/documentation` in the running application; its
source is [`frontend/app/documentation/`](../../frontend/app/documentation/).
It is organized by Documents Hub, Query, DeepSpace, Qel Connect, Providers and
Connections, Account and Trust, and Help. This backend index is primarily
for developers and operators. Several entries contain commit-specific local
verification or deployment evidence; those records are not public promises
and must be checked against their target and date before release decisions.

## Documentation map

### 00. Architecture & engineering standards

- [Backend engineering standard](architecture/engineering-standard.md) — module
  layout, splitting and naming rules, typing, security, testing, and doc
  standards (plus completed refactors vs. future backlog).
- [Backend application layout](architecture/app-layout.md) — complete map of
  all 22 packages under `backend/app/`, runtime topology, and asset placement.
- [Package README index](../app/README.md) — co-located index linking to every
  domain package `README.md`.

### 00a. Release status

- [End-to-end handoff](release/01-end-to-end-handoff.md) — overall system,
  current capability status, migrations, and release gates.
- [Production E2E verification](release/02-production-e2e-verification.md)
  — reproducible local evidence and remaining staging/VPS gates.
- [Current worktree change index](release/03-current-worktree-change-index.md)
  — feature families, source areas, migrations, and current verification
  (historical; migration-head statements superseded by the next entry).
- [Post-v1.8.0 change index](release/05-post-v1-8-0-change-index.md) —
  committed changes since `v1.8.0`, working-tree feature families (browser
  use, Daily Briefing/OpenUI, automations), migration chain to source head
  `20261222_0001`, configuration delta, and open verification items.
- [Electron desktop guide](../../applications/desktop/README.md) — local setup,
  package targets, app-icon assets, and desktop window lifecycle.

### 01. Capabilities

- [Sandbox execution](capabilities/01-sandbox-execution.md)
- [Document intelligence](capabilities/02-document-intelligence.md)
- [Browser research](capabilities/03-browser-research.md)
- [Artifact generation](capabilities/04-artifact-generation.md)
- [Scheduled jobs](capabilities/05-scheduled-jobs.md)
- [Workspace productivity, briefing, and desktop controls](capabilities/13-workspace-productivity-and-desktop.md)
- [Proactive automations and Aevora alerts](capabilities/14-proactive-automations-and-aevora.md)
- [Native browser use (DeepSpace + Aevora)](capabilities/15-native-browser-use.md)
- [Daily Briefing and OpenUI generation](capabilities/16-daily-briefing-openui.md)
- [Agent Skills (`SKILL.md` registry & installer)](capabilities/17-agent-skills.md)
- [Local Desktop Bridge](capabilities/18-desktop-bridge.md)
- [Mobile app (Native Android Kotlin/Gradle + React Native)](capabilities/19-mobile-app.md)
- [Self-Host CLI (`packages/cli`)](capabilities/20-self-host-cli.md)
- [Master Architecture & Engineering Guide (Diagrams + Timeline)](architecture/platform-capabilities-master-guide.md)
- [MCP connections](capabilities/06-mcp-connections.md)
- [MCP documentation index](capabilities/mcp/README.md)
- [MCP current release status](capabilities/mcp/01-current-release-status.md)
- [Composio hosted MCP apps](capabilities/mcp/03-composio-hosted-mcp.md)
- [OCR, RAG, Library, sandbox, and artifacts](capabilities/07-ocr-rag-library-sandbox-artifacts.md)
- [Public landing and capability directory](capabilities/08-public-landing-and-capabilities.md)
- [Advanced capability index](capabilities/09-advanced-capabilities-index.md)
- [Advanced workspace capabilities](capabilities/10-advanced-workspace-capabilities.md)
- [Voice and realtime audio](capabilities/11-voice-and-realtime-audio.md)
- [Rich Markdown, interactive cards, and QelConnect UI](capabilities/12-rich-markdown-and-interactive-ui.md)
- [Aevora native voice architecture (pipeline, VAD, interruption, local ONNX, Orb)](aevora/README.md)

### 02. DeepSpace

- [Low-latency execution](deepspace/01-deepspace-low-latency.md)
- [Agent harness implementation plan](deepspace/02-deepspace-agent-harness-implementation-plan.md)
- [Agent task loop](deepspace/03-deepspace-agent-loop.md)
- [Runtime agent loop](deepspace/04-deepspace-agent-runtime.md)
- [Operations runbook](deepspace/05-deepspace-operations-runbook.md)
- [Plans and tenant storage](deepspace/06-deepspace-plan-storage.md)
- [Retention policy](deepspace/07-deepspace-retention-policy.md)
- [Selective context retrieval](deepspace/08-selective-context-retrieval.md)
- [Composer Library attachments](deepspace/09-composer-library-attachments.md)
- [Memory moderation lifecycle](deepspace/10-deepspace-memory-moderation.md)
- [Library filesystem notes](deepspace/library_filesystem.md)
- [Universal tools contract](deepspace/universal_tools.md)

### 03. Library and document processing

- [Heavy-file processing architecture](library/01-heavy-file-processing-architecture.md)
- [Library Office preview](library/02-library-office-preview.md)
- [Library editing and exports](library/03-library-editing-and-exports.md)
- [Large Library imports](library/04-large-library-imports.md)
- [Documents production contract](library/05-documents-production.md)
- [OCR ingestion](library/06-ingestion-ocr.md)
- [Documents Hub workflows](library/07-documents-hub-workflows.md)
- [Ingestion recovery, security, and observability](library/08-ingestion-recovery-security-observability.md)
- [Documents Hub user guide](library/09-documents-hub-user-guide.md)
- [Documents Hub production capabilities](library/documents-hub-production-capabilities.md)
- [Collection chat encryption and custody boundaries](library/10-collection-chat-encryption.md)
- [Collection chat contract](library/11-collection-chat.md)
- [Collection rooms: connect, chat, and share](library/12-collection-rooms.md)

### 04. Providers

- [Built-in ONNX embedding and reranking models](providers/01-local-onnx-models.md)

### 05. Platform foundations

- [API reliability](platform/01-api-reliability.md)
- [OAuth login](platform/02-auth-oauth-login.md)
- [Pillow ImageMath advisory and temporary exception](security/pillow-imagemath-advisory.md)
- [Linked-session security and rollout](security/linked-sessions-production-hardening.md)
- [Backend testing](platform/03-testing.md)
- [Historical Documents Hub end-to-end verification (2026-09-27)](platform/04-end-to-end-verification.md)
- [Realtime websocket events](platform/04-realtime-events.md)
- [Feedback, support, and durable notifications](platform/05-feedback-support-notifications.md)
- [Notification preferences production plan](platform/notification-preferences-production-plan.md)
- [Platform administration: access, audit, and operational modules](platform/06-platform-administration.md)

### 06. Storage and recovery

- [Backup and disaster recovery](storage/01-storage-backup-and-disaster-recovery.md)
- [Storage retention production guide](storage/02-storage-retention-production-guide.md)
- [Storage retention planning records](storage/retention/README.md)

### Query and Documents Hub backend engineering

- [Query backend engineering guide](query/README.md) — request/API contract,
  SSE streaming lifecycle, retrieval, citations, providers, conversations,
  attachments, tables, multilingual-search rollout, tests, and public-corpus
  benchmarking.
- [Documents Hub backend engineering guide](documents_hub/README.md) — source
  upload, scan, extraction, OCR, indexing, permissions, organization, events,
  previews, deletion, route map, tests, and operations.

### Workspace backend engineering

- [Workspace documentation index](workspace/README.md) — architecture and API
  reference, data model and migrations, service layer, DeepSpace/Aevora tool
  integration, frontend surfaces, testing, and tenant isolation.

### Roadmap

- [Roadmap documents index](roadmap/README.md)
- [DeepSpace document attachments and conversion](roadmap/01-deepspace-document-attachments-and-conversion.md)

## Product-area orientation

- **Documents Hub** owns source-document upload, processing, OCR, organization,
  preview, and document access/sharing.
- **Query** is the retrieval-first question-answering surface over authorized
  document sources. See [Query retrieval and evaluation](query/09-evaluation-and-retrieval-notes.md)
  for its current path, multilingual keyword index, and evaluation limits.
- **DeepSpace** is the broader conversational work area. Its workspace Library
  contains files associated with DeepSpace work and is distinct from Documents
  Hub.
- **Aevora** is the real-time voice assistant and workspace agent. It runs
  natively in the FastAPI backend and Next.js/Electron frontend over WebSocket
  PCM16 streaming with no external LiveKit SFU server. It supports native Live
  mode (Gemini Live, OpenAI Realtime, Groq) and cross-platform pipeline mode
  (any STT + any LLM + any TTS), with built-in local CPU ONNX models for offline
  dictation and speech synthesis. See
  [`aevora/README.md`](aevora/README.md) for the complete architecture.
- **Workspace productivity** provides persistent todos, proactive daily
  briefing, explicit user memory manager, unified mail and calendar triage,
  custom personas and playbooks, pinned bookmarks, desktop quick spotlight,
  and hands-free Aevora wake word. All workspace endpoints enforce tenant and
  user isolation. See
  [`workspace/README.md`](workspace/README.md) for the complete technical
  documentation and
  [`capabilities/13-workspace-productivity-and-desktop.md`](capabilities/13-workspace-productivity-and-desktop.md)
  for the product overview.
- **Daily Briefing (OpenUI)** renders an LLM-authored, lane-assembled page
  (todos, inbox, calendar, analytics, alerts, pins, focus plan, automations,
  memory, drafts, weather, news, discover) from OpenUI Lang — a format
  separate from chat rich-Markdown fences — streamed over SSE and persisted
  as a single snapshot row per user. See
  [`capabilities/16-daily-briefing-openui.md`](capabilities/16-daily-briefing-openui.md).
- **Proactive automations** run time- and event-triggered (Composio) workflows
  into isolated DeepSpace sessions, Query, or Aevora sessions, with
  fail-closed event confirmation and spoken completion announcements via
  `AutomationAnnouncer`. See
  [`capabilities/14-proactive-automations-and-aevora.md`](capabilities/14-proactive-automations-and-aevora.md)
  and [`capabilities/05-scheduled-jobs.md`](capabilities/05-scheduled-jobs.md).
- **Native browser use** lets DeepSpace and Aevora drive an isolated headless
  Chromium worker (per-site approvals, human handoff, fill redaction,
  Squid-egress SSRF guards) and lets the user co-drive the same session from
  a right-sidebar panel fed by polling screenshots. It is disabled by default
  and distinct from the read-only research renderer. See
  [`capabilities/15-native-browser-use.md`](capabilities/15-native-browser-use.md).
- **Quiet hours & urgency break-through** hold routine proactive alerts during
  user-local quiet hours (default `22:00`–`08:00`) while allowing `urgent`
  alerts through. See
  [`platform/05-feedback-support-notifications.md`](platform/05-feedback-support-notifications.md)
  and [`../app/notifications/README.md`](../app/notifications/README.md).
- **Agent Skills (`SKILL.md`)** bundle 8 built-in recipes with custom creation,
  SSRF-safe GitHub install, DeepSpace/Aevora prompt injection, and web/mobile
  management UI. See [`capabilities/17-agent-skills.md`](capabilities/17-agent-skills.md).
- **Tool-loop guardrail (`loop_guard.py`)** protects DeepSpace runs from
  identical failures, same-tool failure streaks, repeated non-read calls, and
  redundant read-only calls via a per-run LRU cache. See
  [`../app/deepspace/services/runtime/README.md`](../app/deepspace/services/runtime/README.md).
- **Local Desktop Bridge** connects opted-in desktop tools (shared folders,
  clipboard, screenshot, allowlisted apps) over an outbound authenticated
  WebSocket with default-deny controls. See
  [`capabilities/18-desktop-bridge.md`](capabilities/18-desktop-bridge.md).
- **Mobile app** (`applications/mobile/`) provides an Expo / React Native client
  for iOS and Android. See [`capabilities/19-mobile-app.md`](capabilities/19-mobile-app.md).
- **Self-Host CLI** (`packages/cli/`) provides zero-dependency `init`, `up`,
  `stop`, `restart`, `status`, `logs`, `doctor`, `backup`, `restore`, and
  `update` commands over AverQel's Compose stacks. See
  [`capabilities/20-self-host-cli.md`](capabilities/20-self-host-cli.md).
- **Qel Connect** shares selected content with explicitly invited members; it
  is currently experimental beta. Qel Connect chat must not be described as
  zero-knowledge or server-blind end-to-end encryption.
- **Providers and MCP** are separate: model providers generate or embed
  content, while MCP connections expose policy-controlled remote tools.
- **Support and feedback** are stored as readable content for access by
  authorized platform administrators. Existing browser-encrypted records
  remain encrypted and are not readable in the current interface. See
  [`platform/05-feedback-support-notifications.md`](platform/05-feedback-support-notifications.md).

## Release-status convention

“Available locally” means the implementation and local verification are
complete. “Deployment gate remains” means the feature still needs isolated
VPS/staging proof, real external credentials, or a physical-device test. These
labels are intentional and must not be replaced with a production claim until
the documented gate is completed.

For the latest checked source migration head and known environment evidence,
use the [post-v1.8.0 change index](release/05-post-v1-8-0-change-index.md)
(current source head `20261222_0001`; earlier heads in
[release/03](release/03-current-worktree-change-index.md) are historical).
Other verification reports are snapshots: their date and environment define
what they prove. A source migration head is not evidence that staging or
production has applied it. Working-tree features documented in capabilities
14–16 are **uncommitted** and are not part of any released version until
committed and released.

Automatic archive is opt-in per tenant and archive-first. Permanent purge is
disabled. Existing authentication, tenant isolation, DeepSpace chat/queue
behavior, provider behavior, and storage contracts remain separate from this
documentation organization.
