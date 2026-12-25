# 18. Local Desktop Bridge

## Purpose

The Local Desktop Bridge lets a user’s AverQel Desktop app connect **outbound**
over an authenticated WebSocket to the AverQel backend so opted-in local tools
can be invoked safely without opening any inbound ports on the user’s machine.

## Architecture Diagram

### Current Single-Process Hub (in-memory per Uvicorn worker)

```mermaid
flowchart LR
    Laptop["AverQel Desktop\n(electron/bridge)"] -- "outbound WSS\nbridge.hello (JWT)" --> W1["API Worker 1\n(PID 55)"]
    Client["HTTP Client / Agent"] -- "POST /desktop-bridge/invoke" --> W1
    Client -- "POST /desktop-bridge/invoke" --> W2["API Worker 2\n(PID 56)"]
    W2 -. "BRIDGE_OFFLINE!\n(cannot see Worker 1 socket)" .-> W1
```

### Target Multi-Worker Architecture (Redis Pub/Sub)

```mermaid
flowchart LR
    Laptop["AverQel Desktop\n(electron/bridge)"] -- "outbound WSS\nbridge.hello (JWT)" --> W1["API Worker 1\n(holds WebSocket)"]
    Client["HTTP Client / Agent"] -- "POST /desktop-bridge/invoke" --> W2["API Worker 2\n(any worker)"]
    W2 -- "PUBLISH bridge:invoke:<worker_id>" --> Redis[("Redis\n(averqel-redis)")]
    Redis -- "DELIVER" --> W1
    W1 -- "bridge.invoke" --> Laptop
    Laptop -- "bridge.result" --> W1
    W1 -- "PUBLISH bridge:reply:<request_id>" --> Redis
    Redis -- "DELIVER" --> W2
```

## Live Worker Check Finding

Your local `averqel-api` container runs:

```text
uvicorn app.main:app --host 0.0.0.0 --port 1000 --workers 2
```

Because **2 Uvicorn workers** are already active (`--workers 2`):
- **Single-worker behavior (`--workers 1`):** `GET /status` and `POST /invoke` always hit the same Python process holding the WebSocket — everything works in memory.
- **Multi-worker behavior (`--workers 2+`, or multiple VPS replicas):** An HTTP request can land on Worker B while the Desktop WebSocket is attached to Worker A. Adding Redis pub/sub (reusing `averqel-redis`, no new services needed) makes **all** workers behave as one unified bridge.

## Real-World Multi-Worker Examples

| Scenario | What Happens Without Redis Pub/Sub | With Redis Pub/Sub |
| --- | --- | --- |
| **Local Docker (`--workers 2`)** | Desktop connects to Worker 1; 50% of `POST /invoke` calls hit Worker 2 and return `503 BRIDGE_OFFLINE`. | Worker 2 forwards the invoke over Redis to Worker 1 and returns the real result. |
| **VPS Rolling Deploy / 2+ API Replicas** | Load balancer sends WebSocket to Replica A and agent tool call to Replica B → fails. | Works transparently regardless of which replica holds the socket. |
| **Celery Background Automation Calling Desktop** | Celery worker has no direct access to any API worker's WebSocket memory. | Celery publishes to Redis; whichever API worker owns the desktop socket executes and replies. |

## Endpoints (`/api/v1/desktop-bridge`)

| Method & Path | Purpose | Auth |
| --- | --- | --- |
| `GET /status` | Connected status and declared capabilities for the calling user. | Bearer JWT |
| `POST /invoke` | Invokes one allowlisted tool on the caller’s own connected desktop. | Bearer JWT |
| `WS /ws` | Authenticated outbound desktop WebSocket (`bridge.hello` using `tenant_id` + `sub` claims). | JWT in handshake |

## Live Verification Commands (Local Port `1000`)

```bash
# Unauthenticated probe (should return HTTP 401)
curl -i http://127.0.0.1:1000/api/v1/desktop-bridge/status

# Authenticated status
curl -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:1000/api/v1/desktop-bridge/status

# Invoke allowlisted shared folder listing
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"tool":"fs.list","args":{"path":"/path/to/your/shared-folder"}}' \
  http://127.0.0.1:1000/api/v1/desktop-bridge/invoke
```

## Security Defaults

Every desktop capability starts **OFF**:
- `enabled: false`
- `sharedFolders: []`
- `allowFileWrite: false`
- `clipboardEnabled: false`
- `screenshotEnabled: false`
- `allowedApps: []`

Connections are keyed strictly by `(tenant_id, user_id)` in `DesktopBridgeHub`, preventing cross-tenant or cross-user invocation.

## Related Documentation

- [`backend/app/desktop_bridge/README.md`](../../app/desktop_bridge/README.md)
- [`applications/desktop/electron/bridge/README.md`](../../../applications/desktop/electron/bridge/README.md)
- [`applications/desktop/README.md`](../../../applications/desktop/README.md)
- Tests: `backend/tests/unit/test_desktop_bridge.py`, `applications/desktop/tests/bridge-*.test.cjs`, `backend/tests/integration/test_new_capabilities_e2e.py`
