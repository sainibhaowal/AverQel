# AverQel Self-Host CLI (`packages/cli`)

Zero-dependency Node.js (`>=22`) CLI for operating a self-hosted AverQel Docker
Compose stack.

## Layout

```text
packages/cli/
├── bin/averqel.mjs            Executable entrypoint
├── src/
│   ├── index.mjs              Command router + help/version output
│   ├── lib/
│   │   ├── args.mjs           Flag & positional argument parser
│   │   ├── compose.mjs        Safe argv-based docker compose runner (shell: false)
│   │   ├── config.mjs         Repo root, compose file, and env file resolver
│   │   └── output.mjs         Consistent status output helpers
│   └── commands/
│       ├── init.mjs           Copy env template safely (never overwrites without --force)
│       ├── up.mjs             Start stack (`--build`, `--service`)
│       ├── stop.mjs           Stop services (preserves volumes)
│       ├── restart.mjs        Restart all services or one service
│       ├── status.mjs         Container status + `/api/v1/health/live` probe
│       ├── logs.mjs           Stream logs (`--service`, `--tail`, `--follow`)
│       ├── doctor.mjs         Check Node, Docker, Compose v2, files, API health
│       ├── backup.mjs         Timestamped PostgreSQL `pg_dump` backup
│       ├── restore.mjs        PostgreSQL restore (fails closed without `--yes`)
│       └── update.mjs         Pull latest images & recreate services
└── tests/cli.test.mjs         Unit tests (`node --test`)
```

## Quick Start

```bash
# Run from the repository root
node packages/cli/bin/averqel.mjs --help
node packages/cli/bin/averqel.mjs init --prod
node packages/cli/bin/averqel.mjs doctor --prod
node packages/cli/bin/averqel.mjs up --prod
node packages/cli/bin/averqel.mjs status --prod
node packages/cli/bin/averqel.mjs backup --prod --out backups/pre-upgrade.sql
node packages/cli/bin/averqel.mjs restore --prod --file backups/pre-upgrade.sql --yes
node packages/cli/bin/averqel.mjs update --prod
```

## Safety Guarantees

- Every `docker compose` call uses explicit argv arrays with `shell: false`.
- `init` never overwrites an existing `.env` / `.env.vps` unless `--force` is given.
- `stop` never passes `-v` — database and object-storage volumes are always preserved.
- `restore` refuses to run without explicit `--yes` (supports `--dry-run` for preview).
- Use `--dry-run` with any mutating command to inspect the exact command first.

## Verification

```bash
node --test packages/cli/tests/*.test.mjs
```
