# 20. Self-Host CLI (`packages/cli`)

## Purpose

The zero-dependency `@averqel/cli` (`averqel`) streamlines operating self-hosted
AverQel Docker Compose deployments without requiring manual Compose flags.

## Commands

| Command | Purpose | Safety notes |
| --- | --- | --- |
| `init` | Copies `.env.localprod.example` or `.env.vps.example` | Never overwrites without `--force`. |
| `up` | Starts the stack (`--build`, `--service`) | Supports `--dry-run`. |
| `stop` | Stops services (`--down` removes containers) | Never passes `-v` (volumes preserved). |
| `restart` | Restarts all or one service (`--service`) | — |
| `status` | Runs `docker compose ps` and probes `/api/v1/health/live` | — |
| `logs` | Streams logs (`--service`, `--tail`, `--follow`) | — |
| `doctor` | Checks Node, Docker, Compose v2, compose file, `.env`, API live probe | Returns exit code `1` on missing prerequisites. |
| `backup` | Dumps PostgreSQL via `pg_dump` to a timestamped SQL file | Supports `--out` and `--dry-run`. |
| `restore` | Restores PostgreSQL from SQL backup via `psql` | Fails closed unless `--yes` is passed; previews command on `--dry-run`. |
| `update` | Pulls updated images and recreates services | Supports `--dry-run`. |

## Security & Defaults

- All subprocess invocations use `shell: false` (no shell interpolation).
- Default API health-probe URL is `http://127.0.0.1:1000` (matching AverQel's
  `averqel-api` listener port).
- `stop` never passes `-v` so database and object-storage volumes are preserved.
- `restore` refuses to execute without `--yes`; passing `--dry-run` previews the
  restore command safely even when the target file is only a placeholder.

## Usage

```bash
npm run cli -- doctor --prod
npm run cli -- up --prod --dry-run
node packages/cli/bin/averqel.mjs status --prod
```

## Related Documentation

- [`packages/cli/README.md`](../../../packages/cli/README.md)
- [`backend/docs/architecture/platform-capabilities-master-guide.md`](../architecture/platform-capabilities-master-guide.md)
- [`backend/docs/storage/01-storage-backup-and-disaster-recovery.md`](../storage/01-storage-backup-and-disaster-recovery.md)
- [`backend/docs/release/04-vps-deployment.md`](../release/04-vps-deployment.md)
