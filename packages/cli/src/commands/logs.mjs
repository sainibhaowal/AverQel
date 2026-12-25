import { runCompose } from "../lib/compose.mjs";

export async function runLogs(config, flags) {
  const args = ["logs", "--tail", String(flags.tail || "100")];
  if (flags.follow) args.push("-f");
  if (flags.service) args.push(String(flags.service));
  const res = runCompose(config, args);
  return res.status;
}
