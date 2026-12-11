# Documents Hub collections and organization

Collections and organization APIs manage how authorized users group, find,
share, classify, and automate work on documents. They do not replace the
document's tenant ownership or original file record.

## Organization map

```mermaid
flowchart TD
  Docs[Accessible Documents] --> Tags[Tags and assignments]
  Docs --> Folders[Folders and assignments]
  Docs --> Views[Saved views with validated filters]
  Docs --> Smart[Smart collections and evaluation history]
  Docs --> Classify[Classification rules and applications]
  Classify --> History[Per-document classification history]
  Schedules[Automation schedules] --> Rules[Schedule rule set]
  Rules --> Runs[Durable schedule run history]
  Runs --> Tags
  Runs --> Folders
  Runs --> Classify
  Collection[Document collection] --> Members[Member permissions and invitations]
  Collection --> Contents[Collection document links]
  Members --> Access[Repository accessibility resolution]
  Contents --> Access
```

## Collections

`/api/v1/collections` owns collection creation/list/read/delete, membership,
invitations, document membership, per-member permissions, notifications,
presence, expiry, websocket ticketing, and collection chat. The collection
model is tenant-scoped. Membership and role checks are performed in
`collections.py`; access must not be inferred from a visible collection name.
Document membership affects the repository's document access set only for
authorized members.

Collection chat messages, media, realtime websocket events, security reports,
device registration, blocks, and push subscriptions are separate from regular
documents and Query chats. Their persistence, optional encryption and expiry
rules are in the [collection chat contracts](../library/11-collection-chat.md)
and [encryption boundary](../library/10-collection-chat-encryption.md).

## Organization primitives

`/api/v1/documents/organization` exposes:

- **Tags:** tenant-level labels and per-document assignments.
- **Folders:** tenant-scoped hierarchy and document placement.
- **Saved views:** named, validated filters over the user's accessible set.
- **Smart collections:** persistent rule definition and recorded evaluation
  results over accessible documents.
- **Classification rules:** preview, run, rule update/delete, run state, and
  per-document history/application records.
- **Automation schedules:** durable schedule and rule configuration, explicit
  run request, run history, and status inspection.

Every operation validates document scope where a document ID is involved. A
saved view or smart collection filters an already authorized corpus; it must
not create additional access.

## Classification and automation lifecycle

```mermaid
sequenceDiagram
  participant U as Authorized editor/admin
  participant API as Organization API
  participant Rule as Classification/automation rule
  participant Worker as Document workers
  participant DB as Tenant-scoped database
  U->>API: Create or update rule/schedule
  API->>API: Validate fields, targets, scope and permissions
  API->>DB: Persist configuration
  U->>API: Preview or request a run
  API->>Rule: Evaluate permitted documents
  Rule->>Worker: Queue bounded work where applicable
  Worker->>DB: Persist run and per-document outcomes
  API-->>U: Run status/history and document assignments
```

Preview and run are distinct operations. Run records need durable status and
per-document outcomes so a partial failure is visible. Scheduled execution
depends on the scheduler and its migrations being present in the target
deployment; a local schedule row alone does not prove a running scheduler.

## Permissions and limits

The API defines route permission dependencies and service checks, including
basic organization access and higher editor/admin capabilities. Consult
`backend/app/documents/api/organization.py`, `collections.py`, and the current
RBAC definitions before documenting a role matrix. Keep batch limits and
filter validation in the route/schema as the source of truth.

## UI integration

The frontend organization pages are under
`frontend/app/dashboard/documents/organization/` (tags, folders, saved views,
smart collections, classification rules, automation schedules, and webhooks).
The main Documents Hub organization panel is
`frontend/app/dashboard/documents/DocumentOrganizationPanel.tsx`. Hiding a
control in React is not permission enforcement.

## Source references

- `backend/app/documents/api/collections.py`
- `backend/app/documents/api/organization.py`
- `backend/app/documents/models/collection.py`
- `backend/app/documents/models/organization.py`
- `backend/app/documents/services/smart_collection_service.py`
- `backend/app/documents/services/classification_service.py`
- `backend/app/documents/services/schedule_service.py`
- [Documents Hub user workflows](../library/07-documents-hub-workflows.md)
