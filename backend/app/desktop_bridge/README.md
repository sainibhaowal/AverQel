# desktop_bridge - Authenticated Local Desktop Bridge Control Plane

## Purpose
Tenant- and user-scoped outbound WebSocket hub allowing an authenticated user's
AverQel Desktop app to expose opted-in local tools (`fs.list`, `fs.read`,
`fs.write`, `clipboard.read`, `clipboard.write`, `screenshot.capture`,
`apps.launch`) without opening any inbound ports.

## Layout
```text
desktop_bridge/
├── __init__.py          Public exports
├── api/
│   ├── __init__.py
│   └── router.py        GET /status, POST /invoke, WS /ws under /api/v1/desktop-bridge
└── services/
    ├── __init__.py
    └── hub.py           Tenant+user-isolated DesktopBridgeHub & request/response correlation
```

## Security boundaries
- Connections authenticate during the `bridge.hello` WebSocket handshake using a valid AverQel access token (`tenant_id` + `sub` claims).
- `DesktopBridgeHub` keys every connection by `(tenant_id, user_id)` — cross-tenant or cross-user invocation is structurally impossible.
- Every tool is additionally gated on the desktop client by `applications/desktop/electron/bridge/policy.cjs` (all capabilities default to OFF).
- Note: the current hub is in-memory per API worker process. Your local `averqel-api` runs `--workers 2`, so **for reliable cross-worker routing (and Celery → Desktop calls), add Redis pub/sub routing** using the existing `averqel-redis` service. See [`backend/docs/capabilities/18-desktop-bridge.md`](../../docs/capabilities/18-desktop-bridge.md) for architecture diagrams and real-world multi-worker examples.

## Tests
- `backend/tests/unit/test_desktop_bridge.py`
- `applications/desktop/tests/bridge-*.test.cjs`
