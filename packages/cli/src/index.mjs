import { parseArgs } from "./lib/args.mjs";
import { resolveStackConfig } from "./lib/config.mjs";
import { fail } from "./lib/output.mjs";
import { runBackup } from "./commands/backup.mjs";
import { runDoctor } from "./commands/doctor.mjs";
import { runInit } from "./commands/init.mjs";
import { runLogs } from "./commands/logs.mjs";
import { runRestart } from "./commands/restart.mjs";
import { runRestore } from "./commands/restore.mjs";
import { runStatus } from "./commands/status.mjs";
import { runStop } from "./commands/stop.mjs";
import { runUp } from "./commands/up.mjs";
import { runUpdate } from "./commands/update.mjs";

const VERSION = "1.0.0";

export function helpText() {
  return `AverQel Self-Host CLI v${VERSION}

Usage:
  averqel <command> [options]

Commands:
  init       Copy env template to .env / .env.vps (never overwrites without --force)
  up         Start the AverQel Docker Compose stack (--build, --service <name>)
  stop       Stop services without deleting volumes (--down to remove containers)
  restart    Restart all services or a single service (--service <name>)
  status     Show container status and probe /api/v1/health/live
  logs       Stream service logs (--service <name>, --tail <n>, --follow)
  doctor     Verify Node, Docker, Compose v2, compose file, .env, and API health
  backup     Dump PostgreSQL database to a timestamped SQL file (--out <path>)
  restore    Restore PostgreSQL from SQL backup (--file <path> --yes)
  update     Pull latest images and recreate services safely

Global Options:
  --prod               Use backend/docker-compose.prod.yml and .env.vps
  --compose-file <p>   Override Docker Compose file path
  --env-file <p>       Override environment file path
  --url <origin>       Override API origin for health probes (default http://127.0.0.1:1000)
  --dry-run            Print commands without executing them
  -h, --help           Show this help message
  -v, --version        Show CLI version
`;
}

const COMMANDS = {
  init: runInit,
  up: runUp,
  stop: runStop,
  restart: runRestart,
  status: runStatus,
  logs: runLogs,
  doctor: runDoctor,
  backup: runBackup,
  restore: runRestore,
  update: runUpdate,
};

export async function runCli(argv = []) {
  const { command, positionals, flags } = parseArgs(argv);

  if (flags.version) {
    console.log(VERSION);
    return 0;
  }
  if (!command || flags.help || command === "help") {
    console.log(helpText());
    return 0;
  }

  const handler = COMMANDS[command];
  if (!handler) {
    fail(`Unknown command: '${command}'. Run 'averqel --help' for usage.`);
    return 1;
  }

  const config = resolveStackConfig(flags);
  return await handler(config, flags, positionals);
}
