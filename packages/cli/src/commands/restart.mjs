import { runCompose } from "../lib/compose.mjs";
import { fail, ok } from "../lib/output.mjs";

export async function runRestart(config, flags) {
  const args = ["restart"];
  if (flags.service) args.push(String(flags.service));
  const res = runCompose(config, args);
  if (res.status !== 0) {
    fail("Failed to restart AverQel services.");
    return res.status;
  }
  ok(flags.service ? `Restarted service '${flags.service}'.` : "Restarted AverQel services.");
  return 0;
}
