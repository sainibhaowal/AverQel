# Backend Operations (`backend/ops/`)

Infrastructure and operational config files for running, proxying, and testing the AverQel backend.

## Layout

| Path | Purpose |
| --- | --- |
| `caddy/Caddyfile` | Production/staging reverse-proxy configuration |
| `caddy/Caddyfile.localprod` | Local production-like reverse-proxy configuration |
| `docker/Dockerfile.averqel-executor` | Executor container image definition |
| `test/compose.yml` | Disposable isolated service stack used by `backend/scripts/test-isolated.sh` |

## Notes

- Never point `ops/test/compose.yml` at active development, staging, or production volumes.
- Changes to `ops/caddy/` or `ops/docker/` should be verified against `docker-compose.prod.yml` and `.github/workflows/deploy-vps.yml`.

## Related docs

- [backend/docs/security/isolated-test-runs.md](../docs/security/isolated-test-runs.md)
- [backend/docs/release/04-vps-deployment.md](../docs/release/04-vps-deployment.md)
