# Documents Hub frontend workflows

This guide follows the browser surfaces from the document list through upload,
processing status, preview, organization and deletion. The frontend is a
presentation and request layer: backend authentication, permission checks,
tenant RLS, scan results, and persisted document status remain authoritative.

## Browser surface map

```mermaid
flowchart TD
  User[Authenticated user] --> Hub[Documents Hub inventory]
  Hub --> Upload[UploadModal and upload API]
  Upload --> Backend[Authenticated Documents API]
  Backend --> Persist[Private object, document row and ingestion job]
  Persist --> Events[Ticketed document status stream]
  Events --> Hub
  Hub --> Poll[Status API reconciliation]
  Poll --> Hub
  Hub --> Detail[Document detail and inspector]
  Detail --> Preview[Authorized text, page, table or media preview]
  Hub --> Org[Organization pages]
  Org --> OrgAPI[Tags, folders, views, rules and schedule APIs]
  Detail --> Delete[Authorized delete request]
  Delete --> Backend
```

## Pages, components and API clients

| Responsibility | Frontend source |
| --- | --- |
| Inventory, filters, selection, upload entry and live status | `frontend/app/dashboard/documents/page.tsx` |
| Upload modal and upload UI | `frontend/components/dashboard/documents/UploadModal.tsx` |
| Typed document API calls and error extraction | `frontend/lib/api/documents.ts` |
| Status polling and stale event reconciliation | `frontend/app/dashboard/documents/_lib/status-polling.ts`, inventory status handlers in `page.tsx` |
| Document details, versions, preview and actions | `frontend/app/dashboard/documents/[id]/DocumentDetailClient.tsx` |
| Collection/document inspector | `frontend/components/dashboard/documents/DocumentInspector.tsx` |
| Tags, folders, saved views, smart collections and automation | `frontend/app/dashboard/documents/organization/` |
| Organization workspace shell and uploads | `frontend/app/dashboard/documents/organization/OrganizationPageClient.tsx` |
| Query upload progress surfaced in Documents Hub | `frontend/app/dashboard/documents/_components/QueryUploadActivity.tsx` and `frontend/app/dashboard/query/_lib/query-uploads.ts` |

The inventory uses authenticated API calls for data. Realtime notifications
are update hints; the UI reconciles authoritative document state with the
status API and protects against late events moving a document backward.

## Upload and indexing presentation

The upload UI sends the source through `/documents/upload`. It presents
accepted, rejected, quarantined, queued, processing, indexed, and failed states
using server results. It must not infer that a file is safe or searchable from
client-side MIME checks or an optimistic upload indicator. The backend owns
file validation, quota, idempotency, malware scanning, private object storage,
extraction, and indexing; see [upload security](02-upload-and-security-gate.md)
and [indexing recovery](04-indexing-jobs-and-recovery.md).

The inventory requests a short-lived ticket from
`GET /documents/events/ticket`, then opens the event stream with that ticket.
The ticket is one-time and user/tenant bound. Event delivery may be lost or
arrive late, so the browser uses the status endpoint to reconcile. The ticket
must not be put into persistent storage, application logs, or analytics.
Detailed backend behavior is in [events and webhooks](07-events-streams-and-webhooks.md).

Query attachment uploads have a shared in-tab activity store so the user can
navigate to Documents Hub while processing. That view is temporary UI state;
the persisted document list and status API are canonical. Canceling an
attachment removes it from the Query draft and does not delete the source file.

## Detail, previews and organization

The detail surface loads document metadata and uses authenticated endpoints for
full text, page rendering, CSV row windows, versions, comments, quality, and
actions. The browser should display backend-provided extraction method,
coverage, warnings, and OCR evidence as recorded; it should not derive quality
from extension or provider settings. Preview components must retain safe
failure states when a server renderer or a particular format preview is
unavailable.

Organization pages call the `/documents/organization/*` API for tags, folders,
saved views, smart collections, classification rules, and automation
schedules. Client filtering improves navigation but is not access control.
The API revalidates every document ID and permission. Collection membership,
direct grants, public share links, and encrypted collection chat have distinct
security models; do not model them as equivalent UI visibility flags.

## Frontend security invariants

- Use authenticated API clients for protected document and preview routes.
- Treat filenames, extracted text, labels, and event payloads as untrusted.
- Do not cache bearer share-link tokens or one-time SSE tickets in durable
  browser storage.
- Keep server permission errors generic where object existence would leak
  another user's or tenant's data.
- Do not let client selection, route parameters, collection filters, or stale
  status events override backend access decisions.
- When deleting, show the result of the backend operation; pending object
  cleanup is an operational backend state, not permission to expose the file.

## Frontend tests and change map

| Surface | Relevant tests |
| --- | --- |
| Inventory status stream and reconciliation | `frontend/tests/unit/features/documents/document-status-polling.test.ts`, inventory tests |
| Detail previews and versions | `frontend/tests/unit/features/documents/pdf-preview-modal.test.tsx`, document detail tests |
| Organization and rules | `frontend/tests/unit/features/documents/document-detail-classification-history.test.tsx`, `automation-schedules-page.test.tsx` |
| End-to-end upload and Documents Hub workflows | `frontend/e2e/documents-hub-workflows.spec.ts` |
| Query upload progress shared with the Hub | `frontend/tests/unit/features/query/query-upload-activity.test.tsx` |

Use the isolated frontend/browser instructions in
[`11-testing-and-operations.md`](11-testing-and-operations.md). For exact
backend route contracts, see [`10-api-route-and-schema-map.md`](10-api-route-and-schema-map.md).
