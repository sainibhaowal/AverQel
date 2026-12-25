import { runCompose } from "../lib/compose.mjs";
import { fail, info, ok } from "../lib/output.mjs";

export async function runUp(config, flags) {
  const args = ["up", "-d"];
  if (flags.build) args.push("--build");
  if (flags.service) args.push(String(flags.service));
  info(`Starting AverQel stack (${config.composeFile})…`);
  const res = runCompose(config, args);
  if (res.status !== 0) {
    fail("Failed to start AverQel services.");
    return res.status;
  }
  ok("AverQel stack started. Run 'averqel status' to verify health.");
  return 0;
}
