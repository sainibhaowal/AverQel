import { runCompose } from "../lib/compose.mjs";
import { ok, warn } from "../lib/output.mjs";

export async function probeApiHealth(apiUrl, fetchImpl = globalThis.fetch) {
  const url = `${apiUrl}/api/v1/health/live`;
  try {
    const res = await fetchImpl(url, { signal: AbortSignal.timeout(4000) });
    return { reachable: res.ok, status: res.status, url };
  } catch (err) {
    return {
      reachable: false,
      status: null,
      url,
      error: err instanceof Error ? err.message : "unreachable",
    };
  }
}

export async function runStatus(config) {
  runCompose(config, ["ps"]);
  if (config.dryRun) return 0;
  const health = await probeApiHealth(config.apiUrl);
  if (health.reachable) {
    ok(`API live check healthy: ${health.url} (HTTP ${health.status})`);
  } else {
    warn(`API live check unreachable: ${health.url} (${health.error || `HTTP ${health.status}`})`);
  }
  return 0;
}
