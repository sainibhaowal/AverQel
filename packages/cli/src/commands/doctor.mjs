import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fail, ok, warn } from "../lib/output.mjs";
import { probeApiHealth } from "./status.mjs";

function checkBinary(cmd, args) {
  const res = spawnSync(cmd, args, { encoding: "utf8", shell: false });
  return {
    available: res.status === 0,
    version: (res.stdout || "").trim().split("\n")[0] || "",
  };
}

export async function runDoctor(config) {
  let issues = 0;

  const nodeMajor = Number(process.versions.node.split(".")[0]);
  if (nodeMajor >= 22) {
    ok(`Node.js ${process.versions.node}`);
  } else {
    warn(`Node.js ${process.versions.node} detected (22+ recommended)`);
    issues += 1;
  }

  const docker = checkBinary("docker", ["--version"]);
  if (docker.available) {
    ok(`Docker: ${docker.version}`);
  } else {
    fail("Docker is not installed or not in PATH.");
    issues += 1;
  }

  const compose = checkBinary("docker", ["compose", "version"]);
  if (compose.available) {
    ok(`Docker Compose: ${compose.version}`);
  } else {
    fail("Docker Compose v2 plugin is missing.");
    issues += 1;
  }

  if (existsSync(config.composeFile)) {
    ok(`Compose file found: ${config.composeFile}`);
  } else {
    fail(`Compose file missing: ${config.composeFile}`);
    issues += 1;
  }

  if (existsSync(config.envFile)) {
    ok(`Environment file found: ${config.envFile}`);
  } else {
    warn(`Environment file missing: ${config.envFile} (run 'averqel init')`);
  }

  const health = await probeApiHealth(config.apiUrl);
  if (health.reachable) {
    ok(`API live endpoint reachable: ${health.url}`);
  } else {
    warn(`API not reachable at ${health.url} (stack may be stopped)`);
  }

  return issues === 0 ? 0 : 1;
}
