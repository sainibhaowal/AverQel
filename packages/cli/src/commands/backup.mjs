import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { runCompose } from "../lib/compose.mjs";
import { fail, info, ok } from "../lib/output.mjs";

export function defaultBackupFilename(now = new Date()) {
  const stamp = now.toISOString().replace(/[:.]/g, "-");
  return `averqel-postgres-${stamp}.sql`;
}

export async function runBackup(config, flags) {
  const outPath = flags.out
    ? path.resolve(process.cwd(), String(flags.out))
    : path.join(config.repoRoot, "backups", defaultBackupFilename());

  info(`Backing up PostgreSQL database to ${outPath}…`);
  const dumpArgs = [
    "exec",
    "-T",
    "postgres",
    "sh",
    "-c",
    'pg_dump -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-averqel}"',
  ];

  if (config.dryRun) {
    runCompose(config, dumpArgs);
    return 0;
  }

  const res = runCompose(config, dumpArgs, { capture: true });
  if (res.status !== 0) {
    fail("Database backup failed. Ensure the 'postgres' service is running.");
    if (res.stderr) console.error(res.stderr.trim());
    return res.status;
  }

  mkdirSync(path.dirname(outPath), { recursive: true });
  writeFileSync(outPath, res.stdout, "utf8");
  ok(`Backup saved: ${outPath}`);
  return 0;
}
