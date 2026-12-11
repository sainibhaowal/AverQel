# Documents Hub API route and schema map

The routers are mounted under `settings.api_prefix` (normally `/api/v1`). This
inventory is derived from the route decorators in the source files. Route
permissions, query parameters, exact response models, and validation are
authoritative in the linked modules and Pydantic schemas.

## Request and router flow

```mermaid
flowchart TD
  Client[Frontend or API client] --> Prefix[API prefix and route]
  Prefix --> Auth[Authentication and permission dependency]
  Auth --> Tenant[Request tenant and database RLS context]
  Tenant --> Router{Router boundary}
  Router -->|/documents| Docs[Document lifecycle and read APIs]
  Router -->|/collections| Coll[Collection and membership APIs]
  Router -->|/collections security| Sec[Device, block, report and push APIs]
  Router -->|/documents/organization| Org[Tags, folders, views and automation]
  Docs --> Schema[Pydantic validation and response contract]
  Coll --> Schema
  Sec --> Schema
  Org --> Schema
  Schema --> Services[Repositories, services, queues and storage]
```

## Documents router

The `/documents` router is in `backend/app/documents/api/documents.py`.
Authenticated document reads require the relevant read permission and resource
access. Mutations use their upload, organization, share, owner, or admin
permission checks as defined on each route.

| Method | Path |
| --- | --- |
| `GET` | `/documents/supported-formats` |
| `POST` | `/documents/upload` |
| `GET` | `/documents` |
| `GET` | `/documents/duplicates` |
| `GET` | `/documents/{document_id}` |
| `GET` | `/documents/{document_id}/status` |
| `GET` | `/documents/{document_id}/quality` |
| `GET` | `/documents/{document_id}/full-text` |
| `GET` | `/documents/{document_id}/chunks` |
| `GET` | `/documents/{document_id}/download` |
| `GET` | `/documents/{document_id}/view` |
| `GET` | `/documents/{document_id}/pages/{page_number}` |
| `GET` | `/documents/{document_id}/pages/{page_number}/thumbnail` |
| `GET` | `/documents/{document_id}/csv-page` |
| `GET` | `/documents/{document_id}/versions` |
| `GET` | `/documents/{document_id}/versions/diff` |
| `POST` | `/documents/{document_id}/versions/{version_id}/restore` |
| `POST` | `/documents/{document_id}/reingest` |
| `POST` | `/documents/{document_id}/resume` |
| `DELETE` | `/documents/{document_id}` |
| `POST` | `/documents/batch/delete` |
| `POST` | `/documents/bulk/resume` |
| `POST` | `/documents/bulk/retry` |
| `POST` | `/documents/bulk/reprocess` |
| `POST` | `/documents/bulk/export` |
| `POST` | `/documents/bulk/tag` |
| `POST` | `/documents/bulk/untag` |
| `POST` | `/documents/bulk/move` |
| `GET` | `/documents/ops/observability` |
| `POST` | `/documents/{document_id}/actions` |
| `GET` | `/documents/actions/{action_id}` |
| `GET` | `/documents/{document_id}/comments` |
| `POST` | `/documents/{document_id}/comments` |
| `PATCH` | `/documents/comments/{comment_id}` |
| `DELETE` | `/documents/comments/{comment_id}` |
| `GET` | `/documents/{document_id}/shares` |
| `POST` | `/documents/{document_id}/shares` |
| `DELETE` | `/documents/{document_id}/shares/{share_id}` |
| `POST` | `/documents/{document_id}/share-links` |
| `GET` | `/documents/{document_id}/share-links` |
| `DELETE` | `/documents/share-links/{link_id}` |
| `GET` | `/documents/share-links/{link_id}/resolve` |
| `GET` | `/documents/share-links/{link_id}/download` |
| `GET` | `/documents/share-links/{link_id}/pages/{page_number}` |
| `GET` | `/documents/events/ticket` |
| `GET` | `/documents/events/stream` |
| `GET` | `/documents/webhooks` |
| `POST` | `/documents/webhooks` |
| `PATCH` | `/documents/webhooks/{webhook_id}` |
| `DELETE` | `/documents/webhooks/{webhook_id}` |
| `POST` | `/documents/webhooks/{webhook_id}/rotate-secret` |
| `POST` | `/documents/webhooks/{webhook_id}/test` |
| `GET` | `/documents/webhooks/{webhook_id}/deliveries` |
| `POST` | `/documents/webhooks/{webhook_id}/deliveries/{delivery_id}/retry` |

## Collections router

`backend/app/documents/api/collections.py` mounts `/collections`. It owns
collection CRUD, member/permission flows, document membership, invitations,
notifications, websocket chat, media and expiry.

| Method | Path |
| --- | --- |
| `POST` | `/collections` |
| `GET` | `/collections` |
| `GET` | `/collections/invitations` |
| `POST` | `/collections/{collection_id}/invitations/respond` |
| `GET` | `/collections/notifications` |
| `GET` | `/collections/{collection_id}/notifications` |
| `POST` | `/collections/notifications/{notification_id}/read` |
| `POST` | `/collections/notifications/read-all` |
| `DELETE` | `/collections/notifications/{notification_id}` |
| `DELETE` | `/collections/notifications` |
| `GET` | `/collections/{collection_id}` |
| `DELETE` | `/collections/{collection_id}` |
| `POST` | `/collections/{collection_id}/documents` |
| `GET` | `/collections/{collection_id}/documents` |
| `DELETE` | `/collections/{collection_id}/documents` |
| `POST` | `/collections/{collection_id}/permissions` |
| `GET` | `/collections/{collection_id}/permissions` |
| `DELETE` | `/collections/{collection_id}/permissions` |
| `GET` | `/collections/{collection_id}/ws-ticket` |
| `WEBSOCKET` | `/collections/{collection_id}/ws` |
| `GET` | `/collections/{collection_id}/chats` |
| `POST` | `/collections/{collection_id}/chats` |
| `POST` | `/collections/{collection_id}/chats/media` |
| `GET` | `/collections/{collection_id}/chats/media/{media_id}/{filename}` |
| `POST` | `/collections/{collection_id}/chats/clear` |
| `POST` | `/collections/{collection_id}/chat-encryption/enable` |
| `POST` | `/collections/{collection_id}/chat-encryption/rotate` |
| `POST` | `/collections/{collection_id}/chat-encryption/device-key` |
| `GET` | `/collections/{collection_id}/presence` |
| `PUT` | `/collections/{collection_id}/expiry` |

## Collection security router

`backend/app/documents/api/collection_security.py` also mounts under
`/collections`; reports and admin routes have their own permission boundaries.

| Method | Path |
| --- | --- |
| `GET` | `/collections/security/push-config` |
| `GET` | `/collections/admin/security/reports` |
| `GET` | `/collections/admin/security/reports/{report_id}` |
| `GET` | `/collections/admin/security/reports/{report_id}/history` |
| `POST` | `/collections/admin/security/reports/{report_id}` |
| `GET` | `/collections/security/devices` |
| `POST` | `/collections/security/devices` |
| `DELETE` | `/collections/security/devices/{device_id}` |
| `POST` | `/collections/{collection_id}/security/blocks` |
| `DELETE` | `/collections/{collection_id}/security/blocks/{user_id}` |
| `POST` | `/collections/{collection_id}/security/reports` |
| `POST` | `/collections/security/push-subscriptions` |
| `DELETE` | `/collections/security/push-subscriptions` |

## Organization router

`backend/app/documents/api/organization.py` mounts
`/documents/organization`. It covers tenant organization primitives and durable
classification/smart-collection/schedule runs.

| Method | Path |
| --- | --- |
| `GET`, `POST` | `/documents/organization/tags` |
| `GET` | `/documents/organization/tags/assignments` |
| `PATCH`, `DELETE` | `/documents/organization/tags/{tag_id}` |
| `GET`, `POST` | `/documents/organization/folders` |
| `PATCH`, `DELETE` | `/documents/organization/folders/{folder_id}` |
| `GET` | `/documents/organization/folders/{folder_id}/documents` |
| `GET`, `POST` | `/documents/organization/saved-views` |
| `PATCH`, `DELETE` | `/documents/organization/saved-views/{view_id}` |
| `GET` | `/documents/organization/saved-views/{view_id}/documents` |
| `GET`, `POST` | `/documents/organization/smart-collections` |
| `PATCH`, `DELETE` | `/documents/organization/smart-collections/{collection_id}` |
| `GET` | `/documents/organization/smart-collections/{collection_id}/documents` |
| `POST` | `/documents/organization/smart-collections/{collection_id}/evaluate` |
| `GET` | `/documents/organization/smart-collections/{collection_id}/evaluations` |
| `GET`, `POST` | `/documents/organization/classification-rules` |
| `PATCH`, `DELETE` | `/documents/organization/classification-rules/{rule_id}` |
| `POST` | `/documents/organization/classification-rules/{rule_id}/preview` |
| `POST` | `/documents/organization/classification-rules/{rule_id}/run` |
| `GET` | `/documents/organization/classification-rules/runs/{run_id}` |
| `GET` | `/documents/organization/classification-rules/{rule_id}/runs` |
| `GET` | `/documents/organization/classification-rules/documents/{document_id}/history` |
| `GET`, `POST` | `/documents/organization/automation-schedules` |
| `PATCH`, `DELETE` | `/documents/organization/automation-schedules/{schedule_id}` |
| `POST` | `/documents/organization/automation-schedules/{schedule_id}/run` |
| `GET` | `/documents/organization/automation-schedules/runs/{run_id}` |
| `GET` | `/documents/organization/automation-schedules/{schedule_id}/runs` |

## Schema and dependency map

| Concern | Authoritative source |
| --- | --- |
| Document upload, status, list, previews, shares | `backend/app/documents/schemas/documents.py` |
| Collections, permissions, chat and invitations | `backend/app/documents/schemas/collection.py`, `collection_chat.py`, `collection_security.py` |
| Tags, folders, saved views, classification and schedules | Inline Pydantic/request models and validators in `backend/app/documents/api/organization.py` |
| Persistence tables | `backend/app/documents/models/`, `backend/app/ingestion/models/` |
| Auth, tenant and role dependencies | `backend/app/auth/`, API router decorators, `backend/app/platform/database/session.py` |

Use the generated OpenAPI schema for exact field-level request/response
definitions. This human route map is not a replacement for schema validation
or versioned API contracts.
