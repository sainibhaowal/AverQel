import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { parseArgs } from "../src/lib/args.mjs";
import { buildComposeArgs } from "../src/lib/compose.mjs";
import { resolveStackConfig } from "../src/lib/config.mjs";
import { runInit } from "../src/commands/init.mjs";
import { runRestore } from "../src/commands/restore.mjs";
import { helpText, runCli } from "../src/index.mjs";

test("parseArgs handles commands, flags, short flags, and equals syntax", () => {
  const parsed = parseArgs([
    "logs",
    "--prod",
    "--service",
    "api",
    "--tail=50",
    "-f",
  ]);
  assert.equal(parsed.command, "logs");
  assert.equal(parsed.flags.prod, true);
  assert.equal(parsed.flags.service, "api");
  assert.equal(parsed.flags.tail, "50");
  assert.equal(parsed.flags.follow, true);
});

test("resolveStackConfig picks prod compose and env template", () => {
  const cfg = resolveStackConfig({ prod: true });
  assert.ok(cfg.composeFile.endsWith(path.join("backend", "docker-compose.prod.yml")));
  assert.ok(cfg.envTemplate.endsWith(path.join("backend", ".env.vps.example")));
  const args = buildComposeArgs(cfg, ["ps"]);
  assert.equal(args[0], "compose");
  assert.equal(args[1], "-f");
  assert.equal(args.at(-1), "ps");
});

test("init copies template and refuses to overwrite existing env without --force", async () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "averqel-cli-init-"));
  const template = path.join(dir, ".env.example");
  const target = path.join(dir, ".env");
  writeFileSync(template, "KEY=template\n", "utf8");
  try {
    const cfg = { envTemplate: template, envFile: target, dryRun: false };
    assert.equal(await runInit(cfg, {}), 0);
    assert.equal(readFileSync(target, "utf8"), "KEY=template\n");

    writeFileSync(target, "KEY=custom\n", "utf8");
    assert.equal(await runInit(cfg, {}), 0);
    assert.equal(readFileSync(target, "utf8"), "KEY=custom\n");

    assert.equal(await runInit(cfg, { force: true }), 0);
    assert.equal(readFileSync(target, "utf8"), "KEY=template\n");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("restore fails closed without --yes and succeeds in --dry-run", async () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "averqel-cli-restore-"));
  const sqlFile = path.join(dir, "backup.sql");
  writeFileSync(sqlFile, "-- dump\n", "utf8");
  try {
    const baseCfg = {
      composeFile: path.join(dir, "docker-compose.yml"),
      envFile: path.join(dir, ".env"),
      backendDir: dir,
      dryRun: false,
    };
    assert.equal(await runRestore(baseCfg, { file: sqlFile }), 1);
    assert.equal(await runRestore({ ...baseCfg, dryRun: true }, { file: sqlFile }), 0);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("CLI help lists every self-host command and rejects unknown commands", async () => {
  const help = helpText();
  for (const cmd of [
    "init",
    "up",
    "stop",
    "restart",
    "status",
    "logs",
    "doctor",
    "backup",
    "restore",
    "update",
  ]) {
    assert.ok(help.includes(cmd), `Missing command ${cmd} in help text`);
  }
  assert.equal(await runCli(["--version"]), 0);
  assert.equal(await runCli(["does-not-exist"]), 1);
});
