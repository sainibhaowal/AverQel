# realtime - Authenticated WebSocket event stream and Redis event bus

## Purpose
Application-wide real-time event delivery: mints short-lived WebSocket authentication tickets,
serves a per-user WebSocket endpoint backed by Redis Streams, and provides sync/async event
publishers used by domain APIs and background workers.

## Layout
```
realtime/
├── __init__.py          Package docstring ("Authenticated application-wide realtime events.")
├── api/
│   ├── __init__.py      Re-exports `router`
│   └── routes.py        APIRouter (prefix /realtime): ticket minting and /ws WebSocket endpoint
└── services/
    ├── __init__.py      Service package marker
    └── event_bus.py     Redis Streams helpers (stream_key, build_event, publish_event, publish_event_sync, decode_event)
```

## Public API / entry points
Registered in `app/main.py`: `from app.realtime.api import router as realtime_router` and
`app.include_router(realtime_router, prefix=settings.api_prefix)`.

Router prefix `/realtime` (`tags=["realtime"]`):
- `POST /ticket` -> mints a short-lived ticket for the authenticated user
- `WS /ws` -> authenticates via ticket (`_authenticate_realtime_ticket`) and streams events from Redis

Event bus helpers in `services/event_bus.py`:
- `stream_key(tenant_id, user_id)`
- `build_event(...)`
- `publish_event(...)` (async) and `publish_event_sync(...)` (for sync routes and Celery workers)
- `decode_event(fields)`

## Data models
None (uses Redis Streams rather than PostgreSQL tables).

## Background jobs / workers
None owned; Celery workers and services publish into it via `publish_event_sync`.

## Dependencies
- Imports: `app.auth.dependencies` (`AuthContext`, `get_auth_context`).
- Imported by: `app/main.py`, `app/automations/notifications.py`, `app/deepspace/api/chats.py`,
  `app/deepspace/services/chat/chat_service/`, `app/deepspace/services/chat/turn_queue.py`,
  `app/documents/api/documents.py`, `app/ingestion/services/pipeline/service.py`,
  `app/integrations/api/mcp.py`, `app/integrations/workers/tasks_mcp.py`, `app/system/api/storage.py`.
- External: `fastapi`, Redis Streams client.

## Security & tenancy notes
- `POST /ticket` requires `get_auth_context`.
- `WS /ws` validates the one-time/short-lived ticket via Redis before accepting events.
- Stream keys are scoped to both `tenant_id` and `user_id` via `stream_key(tenant_id, user_id)`.

## Tests
- `backend/tests/unit/test_realtime_websocket_auth.py`
- `backend/tests/unit/test_realtime_websocket_ticket.py`

## Related docs
- [docs/platform/04-realtime-events.md](../../docs/platform/04-realtime-events.md)
- [docs/platform/03-testing.md](../../docs/platform/03-testing.md)
