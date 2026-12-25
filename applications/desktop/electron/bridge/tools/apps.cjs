const { spawn } = require("node:child_process");

/**
 * Launch ONLY an exact-match entry from the user's allowlist.
 * Never invokes a shell and never accepts arbitrary command-line arguments.
 */
function launchAllowlistedApp(args, config, spawnImpl = spawn) {
  const requested = typeof args?.app === "string" ? args.app.trim() : "";
  if (!requested) {
    throw new Error("An allowlisted app identifier is required.");
  }
  const allowlist = Array.isArray(config.allowedApps) ? config.allowedApps : [];
  if (!allowlist.includes(requested)) {
    throw new Error(`App '${requested}' is not in your Desktop Bridge allowlist.`);
  }
  const child = spawnImpl(requested, [], {
    detached: true,
    stdio: "ignore",
    shell: false,
  });
  if (typeof child?.unref === "function") child.unref();
  return { launched: true, app: requested };
}

module.exports = { launchAllowlistedApp };
