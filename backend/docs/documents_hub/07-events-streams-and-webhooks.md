# Documents Hub events, streams and webhooks

The Documents Hub uses two different notification mechanisms. Browser status
updates are private user-scoped Redis Pub/Sub events over SSE. Lifecycle
webhooks are tenant-managed signed HTTP deliveries with durable attempts and
bounded retries. Neither transport is the database source of truth.

## Browser event stream

```mermaid
sequenceDiagram
  participant UI as Documents Hub UI
  participant API as Documents API
  participant Redis as Redis ticket and Pub/Sub
  participant Worker as Ingestion worker
  UI->>API: GET /documents/events/ticket with authenticated session
  API->>Redis: Store short-lived ticket bound to user, tenant and permissions
  API-->>UI: One-time ticket and expiry
  UI->>API: GET /documents/events/stream?ticket=...
  API->>Redis: Consume ticket once and subscribe user channel
  Worker->>Redis: Publish document status/progress update
  Redis-->>API: User-channel payload
  API-->>UI: SSE data frame or keep-alive comment
  UI->>API: GET /documents/{id}/status for reconciliation
```

`GET /api/v1/documents/events/ticket` requires `documents:read`. The ticket is
short-lived and consumed once; it is bound to the authenticated user and tenant
so bearer JWTs need not appear in the stream URL. A backward-compatible
API-key token path remains in the stream implementation. The stream subscribes
to `document_updates:{tenant_id}:{user_id}`, checks client disconnect, and
sends keep-alive comments. Pub/Sub is ephemeral; clients reconcile against the
status API after reconnect or missed events.

Upload emits `document.uploaded`; ingestion publishes status/progress changes.
Frontend events indicate which document may have changed, not a fully trusted
status record. Reload the document status endpoint for authoritative state.

## Lifecycle webhook delivery

```mermaid
flowchart LR
  Lifecycle[Committed document lifecycle change] --> Event[Build allowlisted event payload]
  Event --> Sign[HMAC-SHA256 signature]
  Sign --> Queue[Maintenance Celery queue]
  Queue --> Send[HTTPS webhook request]
  Send --> Result{2xx response?}
  Result -->|Yes| Delivered[Persist delivery success]
  Result -->|No or timeout| Retry[Persist attempt and bounded backoff]
  Retry -->|Attempts remain| Queue
  Retry -->|Repeated failure| Disable[Disable subscription per policy]
  Delivered --> Audit[Delivery history API]
```

Webhook subscriptions are tenant-scoped. Secrets use the existing encrypted
credential backend and are returned only once at creation/rotation; do not
store plaintext in logs or documentation. Production destination URLs require
HTTPS. Payloads are signed with HMAC-SHA256. Delivery attempts, response
metadata and retry state are persisted; repeated failures can disable the
subscription. Delivery is best-effort and must not roll back upload, indexing,
or deletion.

## Event and webhook APIs

| Route family | Responsibility |
| --- | --- |
| `GET /documents/events/ticket` | Issue short-lived user-bound SSE ticket |
| `GET /documents/events/stream` | Stream the current user's updates |
| `GET/POST /documents/webhooks` | List or create lifecycle subscriptions |
| `PATCH/DELETE /documents/webhooks/{webhook_id}` | Change or remove a subscription |
| `POST /documents/webhooks/{webhook_id}/rotate-secret` | Rotate webhook signing secret |
| `POST /documents/webhooks/{webhook_id}/test` | Submit a diagnostic delivery |
| `GET /documents/webhooks/{webhook_id}/deliveries` | Read delivery attempts |
| `POST /documents/webhooks/{webhook_id}/deliveries/{delivery_id}/retry` | Retry an eligible failed delivery |

## Operational behavior

- Redis ticket or Pub/Sub failure affects live updates, not persisted document
  state. The UI must have bounded polling/reconciliation fallback.
- Worker event publish failure should be logged with safe identifiers and
  recovered by status polling; do not log file content.
- Webhook endpoint failures are isolated from ingestion and use durable retry
  state. Inspect delivery history before manually retrying repeatedly.
- Event payloads must be tenant-safe and contain only necessary metadata.
- Never include access tokens, share-link bearer tokens, raw source bytes, or
  extraction text in stream or webhook diagnostics.

## Source references

- `backend/app/documents/api/documents.py`
- `backend/app/ingestion/services/ingestion_service.py`
- `backend/app/realtime/event_bus.py`
- `backend/app/documents/workers/tasks_webhooks.py`
- `backend/app/documents/services/webhook_security.py`
- `backend/app/documents/models/organization.py`
- [Platform realtime event notes](../platform/04-realtime-events.md)
