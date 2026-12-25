import { copyFileSync, existsSync } from "node:fs";
import { fail, info, ok, warn } from "../lib/output.mjs";

export async function runInit(config, flags) {
  if (!existsSync(config.envTemplate)) {
    fail(`Template not found: ${config.envTemplate}`);
    return 1;
  }
  if (existsSync(config.envFile) && !flags.force) {
    warn(`${config.envFile} already exists. Refusing to overwrite (use --force to replace).`);
    return 0;
  }
  if (config.dryRun) {
    info(`[dry-run] Would copy ${config.envTemplate} -> ${config.envFile}`);
    return 0;
  }
  copyFileSync(config.envTemplate, config.envFile);
  ok(`Created ${config.envFile} from ${config.envTemplate}`);
  info("Review and fill in secrets before running: averqel up");
  return 0;
}
