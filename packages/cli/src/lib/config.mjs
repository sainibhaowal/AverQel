import { existsSync } from "node:fs";
import path from "node:path";

export function findRepoRoot(startDir = process.cwd()) {
  let current = path.resolve(startDir);
  while (true) {
    if (
      existsSync(path.join(current, "backend", "docker-compose.yml")) ||
      existsSync(path.join(current, "backend", "docker-compose.prod.yml"))
    ) {
      return current;
    }
    const parent = path.dirname(current);
    if (parent === current) return path.resolve(startDir);
    current = parent;
  }
}

export function resolveStackConfig(flags = {}, cwd = process.cwd()) {
  const repoRoot = findRepoRoot(cwd);
  const backendDir = path.join(repoRoot, "backend");
  const isProd = Boolean(flags.prod);
  const composeFile = flags["compose-file"]
    ? path.resolve(cwd, String(flags["compose-file"]))
    : path.join(backendDir, isProd ? "docker-compose.prod.yml" : "docker-compose.yml");
  const envFile = flags["env-file"]
    ? path.resolve(cwd, String(flags["env-file"]))
    : path.join(backendDir, isProd ? ".env.vps" : ".env");
  const envTemplate = path.join(
    backendDir,
    isProd ? ".env.vps.example" : ".env.localprod.example",
  );
  const apiUrl = String(flags.url || process.env.AVERQEL_API_URL || "http://127.0.0.1:1000").replace(
    /\/+$/,
    "",
  );
  return {
    repoRoot,
    backendDir,
    isProd,
    composeFile,
    envFile,
    envTemplate,
    apiUrl,
    dryRun: Boolean(flags["dry-run"]),
  };
}
