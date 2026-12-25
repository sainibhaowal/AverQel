import { runCompose } from "../lib/compose.mjs";
import { fail, info, ok } from "../lib/output.mjs";

export async function runStop(config, flags) {
  // Never pass -v: stopping must always preserve persistent database and storage volumes.
  const args = flags.down ? ["down"] : ["stop"];
  if (!flags.down && flags.service) args.push(String(flags.service));
  info(flags.down ? "Stopping and removing containers (volumes preserved)…" : "Stopping services…");
  const res = runCompose(config, args);
  if (res.status !== 0) {
    fail("Failed to stop AverQel services.");
    return res.status;
  }
  ok("Services stopped. Data volumes remain intact.");
  return 0;
}
