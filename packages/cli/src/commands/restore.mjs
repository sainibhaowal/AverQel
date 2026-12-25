import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { buildComposeArgs } from "../lib/compose.mjs";
import { fail, info, ok, warn } from "../lib/output.mjs";

export async function runRestore(config, flags, positionals = []) {
  const rawFile = flags.file || positionals[0];
  if (!rawFile) {
    fail("Specify a backup file with --file <path>.");
    return 1;
  }
  const backupFile = path.resolve(process.cwd(), String(rawFile));
  const exists = existsSync(backupFile);
  if (!exists && !config.dryRun) {
    fail(`Backup file not found: ${backupFile}`);
    return 1;
  }
  if (!flags.yes && !config.dryRun) {
    warn("Restore modifies the target PostgreSQL database.");
    fail("Re-run with --yes after confirming you are targeting the intended database.");
    return 1;
  }

  const restoreArgs = buildComposeArgs(config, [
    "exec",
    "-T",
    "postgres",
    "sh",
    "-c",
    'psql -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-averqel}"',
  ]);

  if (config.dryRun) {
    if (!exists) warn(`Backup file does not exist yet: ${backupFile}`);
    info(`[dry-run] Would restore ${backupFile} via: docker ${restoreArgs.join(" ")}`);
    return 0;
  }

  const sql = readFileSync(backupFile, "utf8");
  const res = spawnSync("docker", restoreArgs, {
    cwd: config.backendDir,
    input: sql,
    stdio: ["pipe", "inherit", "inherit"],
    encoding: "utf8",
    shell: false,
  });
  if (res.status !== 0) {
    fail("Database restore failed.");
    return res.status ?? 1;
  }
  ok(`Restored database from ${backupFile}`);
  return 0;
}
