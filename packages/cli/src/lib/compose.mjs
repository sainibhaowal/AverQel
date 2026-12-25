import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";

export function buildComposeArgs(config, subArgs = []) {
  const args = ["compose", "-f", config.composeFile];
  if (config.envFile && existsSync(config.envFile)) {
    args.push("--env-file", config.envFile);
  }
  return [...args, ...subArgs];
}

export function formatCommand(cmd, args) {
  return [cmd, ...args].join(" ");
}

export function runCompose(config, subArgs, options = {}) {
  const args = buildComposeArgs(config, subArgs);
  if (config.dryRun) {
    console.log(`[dry-run] ${formatCommand("docker", args)}`);
    return { status: 0, stdout: "", stderr: "", dryRun: true };
  }
  const result = spawnSync("docker", args, {
    cwd: config.backendDir,
    stdio: options.capture ? "pipe" : "inherit",
    encoding: "utf8",
    shell: false,
  });
  return {
    status: result.status ?? 1,
    stdout: result.stdout ?? "",
    stderr: result.stderr ?? "",
    error: result.error ?? null,
    dryRun: false,
  };
}
