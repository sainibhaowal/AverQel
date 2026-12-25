import { runCompose } from "../lib/compose.mjs";
import { fail, info, ok } from "../lib/output.mjs";

export async function runUpdate(config) {
  info("Pulling latest images…");
  const pull = runCompose(config, ["pull"]);
  if (pull.status !== 0) {
    fail("Image pull failed.");
    return pull.status;
  }
  info("Recreating services with updated images…");
  const up = runCompose(config, ["up", "-d", "--remove-orphans"]);
  if (up.status !== 0) {
    fail("Service update failed.");
    return up.status;
  }
  ok("AverQel updated. Run 'averqel doctor' or 'averqel status' to verify health.");
  return 0;
}
