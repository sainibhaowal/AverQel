# documents - Document library, organization, collections (Qel Connect) and webhooks

## Purpose
Owns the tenant-scoped document library API (upload, view, versions, shares, comments, bulk ops),
document organization (tags, folders, saved views, smart collections, classification rules,
automation schedules), outbound document webhooks, and "collections" (shared document spaces with
permissions, invitations, realtime chat, optional end-to-end chat encryption, moderation and web push).
Extraction/indexing itself lives in `app.ingestion`; this package only enqueues/reads it.

## Layout
```
documents/
├── __init__.py          # "Documents feature package"
├── api/
│   ├── __init__.py          # re-exports collection_security, collections, documents, organization
│   ├── documents.py         # /documents routes (library, webhooks, share links, events, bulk, versions)
│   ├── organization.py      # /documents/organization routes
│   ├── collections.py       # /collections routes (+ websocket, chats, notifications)
│   └── collection_security.py  # /collections device/block/report/push/moderation routes
├── models/              # SQLAlchemy models: document, document_chunk, chunk_embedding, collection,
│                        #   collection_security, collection_notification, organization, data_deletion
├── repositories/        # collections, documents, chunks, collection_notifications, data_deletions
├── schemas/             # Pydantic: documents, collection, collection_chat, collection_security, collection_expiry
├── services/            # classification, smart_collection, schedule, deletion, webhook_security,
│                        #   collection_chat_crypto, collection_chat_encryption, pdf_render, query_search_index
└── workers/             # Celery tasks: tasks_webhooks, tasks_classification, tasks_collection_security
```
No non-code assets.

## Public API / entry points
All four routers are imported in `app/main.py` (`from app.documents.api import collection_security,
collections, documents, organization`) and registered with `prefix=settings.api_prefix`.

| Router | Prefix | Main endpoints |
|---|---|---|
| `documents.py` | `/documents` | `POST /upload`, `GET /supported-formats`, `GET /{id}`, `/view`, `/download`, `/full-text`, `/csv-page`, `/pages/{n}` (+`/thumbnail`), `/versions` (+`/diff`, `POST .../restore`), `/actions`, `/comments`, `/shares`, `/quality`, `/status`, `/resume`, `/chunks`, `/reingest`, `DELETE /{id}`, `POST /batch/delete`, `POST /bulk/{resume,retry,reprocess,export,tag,untag,move}`, `GET /duplicates`, `GET /ops/observability` |
| (same) | `/documents` | Webhooks: `/webhooks` CRUD, `/{id}/rotate-secret`, `/test`, `/deliveries`, delivery retry. Share links: `/{id}/share-links`, `/share-links/{link_id}/{resolve,download,pages/{n}}`. Events: `GET /events/ticket`, `GET /events/stream` |
| `organization.py` | `/documents/organization` | `/tags`, `/folders`, `/saved-views`, `/smart-collections` (+evaluate/evaluations), `/classification-rules` (+preview/run/runs/history), `/automation-schedules` (+run/runs) |
| `collections.py` | `/collections` | CRUD, `/{id}/documents`, `/{id}/permissions`, `/invitations`, `/{id}/invitations/respond`, `/notifications*`, `/{id}/ws-ticket`, `WS /{id}/ws`, `/{id}/chats` (+`/media`, `/clear`), `/{id}/chat-encryption/{enable,rotate,device-key}`, `/{id}/presence`, `PUT /{id}/expiry` |
| `collection_security.py` | `/collections` | `/security/devices`, `/security/push-config`, `/security/push-subscriptions`, `/{id}/security/blocks`, `/{id}/security/reports`, `/admin/security/reports*` |

Other callers import services directly (e.g. `app.documents.workers.tasks_webhooks` from `app.ingestion.services.pipeline.service`).

## Data models
Tables (from `__tablename__`):
- Library: `documents`, `document_chunks`, `chunk_embeddings`, `data_deletions`
- Collections: `document_collections`, `collection_permissions`, `collection_documents`, `collection_chat_messages`, `collection_chat_media`, `collection_chat_deliveries`, `collection_chat_epochs`, `user_presence`, `collection_notifications`
- Collection security: `collection_devices`, `collection_chat_blocks`, `collection_chat_reports`, `collection_moderation_actions`, `collection_push_subscriptions`, `collection_push_deliveries`
- Organization (`models/organization.py`): `document_tags`, `document_tag_assignments`, `document_folders`, `document_folder_assignments`, `document_saved_views`, `document_smart_collections`, `document_smart_collection_evaluations`, `document_shares`, `document_webhook_subscriptions`, `document_webhook_deliveries`, `document_share_links`, `document_ai_actions`, `document_classification_rules`, `document_classification_runs`, `document_classification_applications`, `document_automation_schedules`, `document_automation_schedule_rules`, `document_automation_schedule_runs`

## Background jobs / workers
Modules are registered in `app/infra/worker/celery_app.py`; all `documents.*` tasks route to queue `maintenance`.
- `tasks_webhooks.py`: `documents.dispatch_webhooks`, `documents.dispatch_pending_webhook_deliveries` (beat `documents-webhook-outbox`, every minute), `documents.deliver_webhook` (`max_retries=5`)
- `tasks_classification.py`: `documents.run_classification_rule`, `documents.run_automation_schedule`, `documents.apply_classification_schedules` (beat `documents-classification-schedules`, every 5 min)
- `tasks_collection_security.py`: `collections.dispatch_push_outbox` (queue `collection_push`; beat `documents-collection-push-outbox`, every minute)

## Dependencies
- Imports from: `app.auth` (most), `app.core`, `app.infra`, `app.system`, `app.query`, `app.ingestion`, `app.integrations`, `app.deepspace`, `app.providers`, `app.realtime`.
- Imported by: `app.query`, `app.system`, `app.ingestion`, `app.deepspace`, `app.voice`, `app.integrations`, `app.analytics`, `app.infra` (database/worker).
- External: Celery, MinIO (`settings.minio_bucket`), Web Push (VAPID).
- Settings used: `document_event_stream_ticket_ttl_seconds`, `collection_ws_connections_per_user`, `collection_ws_messages_per_user_per_minute`, `collection_chat_keyring_json`, `collection_chat_active_kid`, `web_push_subject`, `web_push_vapid_public_key`, `web_push_vapid_private_key`, `upload_max_bytes`, `upload_allowed_mime_types`, `ingestion_max_attempts`, `ocr_max_pages`, `pdf_image_dpi`, `legacy_conversion_enabled`, `embedding_dimension`, `admin_single_owner_deletion_delay_hours`, `minio_bucket`.

## Security & tenancy notes
- Routes use `require_permissions(...)` from `app.auth.rbac`: `documents:{read,upload,delete}`, `documents:organization:{basic,advanced,admin}`, `collections:{read,write}`, `collections:moderation:{read,write}`.
- Tenant scoping comes from `AuthContext.tenant_id` (see `app/auth/README.md`); DB tenant context is applied via `app.auth.tenancy`.
- Webhook signing/validation: `services/webhook_security.py`. Collection chat crypto: `collection_chat_crypto.py`, `collection_chat_encryption.py` (keyring from settings).
- Websocket and event stream use short-lived tickets (`/ws-ticket`, `/events/ticket`) rather than bearer headers.

## Tests
Under `backend/tests`: `api/` (`test_collection_chat_encryption.py`, `test_collection_chat_hardening.py`, `test_collection_moderation_admin.py`, `test_collections_admin_management.py`, `test_document_status_and_delete_api.py`, `test_documents_upload_ingestion.py`, `test_webhooks_security.py`), `unit/` (`test_classification_service.py`, `test_collection_chat_crypto.py`, `test_collection_push_delivery_routing.py`, `test_collection_security_controls.py`, `test_collections_repository.py`, `test_smart_collection_service.py`, `test_webhook_security.py`, `test_automation_schedule_service.py`, `test_pdf_ocr_fallback.py`), `integration/` and `security/` (e.g. `test_deletion_tenant_isolation.py`, `test_upload_security_tenancy.py`). Database tests: `backend/scripts/test-isolated.sh`.

## Related docs
- [docs/documents_hub/](../../docs/documents_hub/README.md) (architecture, upload, collections, webhooks, API route map, testing)
- [docs/library/](../../docs/library/05-documents-production.md)
- [docs/security/account-erasure.md](../../docs/security/account-erasure.md)
- [docs/platform/03-testing.md](../../docs/platform/03-testing.md)
