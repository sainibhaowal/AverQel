# automations - Time- and event-triggered user automations

## Purpose
Lets a user define automations that run a prompt against Query, DeepSpace or Aevora, either on a
schedule (`trigger_kind="time"`) or when a Composio trigger event arrives (`trigger_kind="event"`).
Includes a natural-language drafter, confirmation flow, durable run records, Composio webhook
ingestion and proactive notifications (todos / meetings).

## Layout
```
automations/
├── __init__.py
├── api/
│   ├── __init__.py       Re-exports `router`
│   └── router.py         FastAPI router (prefix /automations)
├── models/               SQLAlchemy models (automation, automation_run, automation_webhook_event,
│                         composio_webhook_subscription)
├── schemas/
│   ├── __init__.py       Re-exports all Pydantic schemas
│   └── automation.py     Request/response models
├── services/
│   ├── __init__.py       Service package marker
│   ├── service.py        AutomationService: CRUD, runs, next-run computation, webhook verify/record
│   ├── drafter.py        Text -> automation draft (rule-based, optional LLM refinement)
│   ├── notifications.py  Run/proactive notifications: speech text, persistence, realtime events
│   └── system_workflows/ Zero-config default workflows auto-provisioned on Mail/Calendar connect
└── workers/
    ├── __init__.py
    └── tasks.py          Celery tasks (dispatch, run, proactive checks)
```

## Public API / entry points
Registered in `app/main.py`: `app.include_router(automations_router, prefix=settings.api_prefix)`.
Router prefix `/automations`:
- `GET ""`, `POST ""`, `GET|PATCH|DELETE /{automation_id}`; `POST /draft`
- `POST /{automation_id}/confirm|pause|resume|run` (`run` returns 202 and a queued run)
- `GET /{automation_id}/runs`, `GET /runs/{run_id}`
- `GET /triggers/catalog`, `GET /triggers/{slug}`, `GET /connected-accounts`, `GET /active-triggers`
- `GET|POST|DELETE /webhook-subscription` (Composio webhook subscription management)
- `POST /webhooks/composio` (public, `include_in_schema=False`; HMAC-verified)

Key classes/functions: `AutomationService`, `draft_automation_with_optional_llm`,
`draft_automation_from_text`, `persist_run_notification`, `publish_proactive_alert`, `publish_run_event`.

## Data models
- `automations` (`Automation`) - FK `tenants.id`, `users.id`, optional `conversations.id`; checks on
  `trigger_kind` (time/event), `status` (active/paused/pending_confirmation/deleted),
  `confirmation_state`, `target_product` (query/deepspace/aevora).
- `automation_runs` (`AutomationRun`) - per-execution record (FK automations/tenants/users).
- `automation_webhook_events` (`AutomationWebhookEvent`) - dedup of webhook deliveries (unique constraint).
- `composio_webhook_subscriptions` (`ComposioWebhookSubscription`) - per tenant/user subscription; secret stored as `LargeBinary` (decrypted via `crypto_decrypt_webhook_secret`).

## Background jobs / workers
Celery tasks in `workers/tasks.py` (module listed in `app/infra/worker/celery_app.py`), all routed to
queue `deepspace`:
- `automations.dispatch_due` - beat `automations-dispatch-due`, every minute; claims due time automations.
- `automations.run` - executes a queued run against Query, DeepSpace or Aevora.
- `automations.check_proactive_todos` - beat every 15 min.
- `automations.check_proactive_meetings` - beat every 10 min.

## Dependencies
- Imports: `app.auth.dependencies`, `app.core.config`/`errors`, `app.infra.database.session`,
  `app.infra.worker.celery_app`, `app.deepspace` (Conversation model, `run_deepspace_task`),
  `app.query.services.orchestration.service.QueryService`, `app.integrations.services.composio.composio_service`,
  `app.realtime.event_bus`, `app.system.services` (`cache_service`, `user_notifications`).
- Imported by: `app/main.py`, `app/infra/worker/celery_app.py`, `app/infra/database/model_registry.py`,
  `app/deepspace/workers/{tasks,schedules}.py`, `app/integrations/services/composio/composio_service.py`,
  `app/workspace/agent_tools.py`, `app/workspace/briefing_openui/enrichment.py`.
- External: Composio (triggers, webhooks), Redis, Celery, optional LLM for drafting/speech.
- Settings used: `redis_url`, `averqel_public_origin` (no dedicated automation settings found).

## Security & tenancy notes
- Authenticated routes use `get_auth_context`; no `require_permissions` is applied in this router.
- Service queries filter by `tenant_id` and `user_id` of the caller and set DB tenant/user context
  (`set_db_tenant_context`, `set_db_user_context`); workers re-bind the owner's context before running.
- Webhook endpoint has no session auth: it verifies Composio's HMAC-SHA256 signature
  (`webhook-id`, `webhook-timestamp`, `webhook-signature` headers) and records event IDs for idempotency.
- Webhook secrets are stored encrypted in the DB.

## Tests
`backend/tests/unit/`: `test_automations_logic.py`, `test_automations_drafter.py`,
`test_automations_worker_routing.py`, `test_automation_schedule_service.py`, `test_proactive_automations.py`,
`test_system_workflows.py`;
`backend/tests/integration/test_automations_crud.py` (DB-backed; use `backend/scripts/test-isolated.sh`).

## Related docs
- [docs/capabilities/05-scheduled-jobs.md](../../docs/capabilities/05-scheduled-jobs.md)
- [docs/capabilities/14-proactive-automations-and-aevora.md](../../docs/capabilities/14-proactive-automations-and-aevora.md)
- [docs/platform/03-testing.md](../../docs/platform/03-testing.md)
