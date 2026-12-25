# Backend Sidecar Services (`backend/services/`)

Containerized auxiliary services built and run alongside the AverQel backend API and workers via `docker-compose.yml` and `docker-compose.prod.yml`.

## Services

| Directory | Purpose | Key Files |
| --- | --- | --- |
| `browser-worker/` | Isolated headless browser automation worker with egress proxy (`squid.conf`) | `Dockerfile`, `package.json`, `server.mjs`, `squid.conf` |
| `research-renderer/` | Isolated web page renderer for research fetches with egress proxy (`squid.conf`) | `Dockerfile`, `package.json`, `server.mjs`, `squid.conf` |
| `sandbox-executor/` | Sandboxed code execution service (Python runtime) | `Dockerfile`, `server.py` |
| `searxng/` | Self-hosted SearXNG meta-search configuration | `settings.yml` |

## Notes

- All sidecars are isolated from the main FastAPI process (`backend/app/`).
- Deployment and VPS workflow references point to `backend/services/<name>/`.
- Keep egress proxy configs (`squid.conf`) and sandbox restrictions intact when modifying sidecars.

## Related docs

- [backend/docs/architecture/app-layout.md](../docs/architecture/app-layout.md)
- [backend/docs/architecture/engineering-standard.md](../docs/architecture/engineering-standard.md)
