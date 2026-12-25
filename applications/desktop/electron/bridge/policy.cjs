const fs = require("node:fs");
const path = require("node:path");

const ALLOWED_BRIDGE_TOOLS = new Set([
  "fs.list",
  "fs.read",
  "fs.write",
  "clipboard.read",
  "clipboard.write",
  "screenshot.capture",
  "apps.launch",
]);

const DEFAULT_BRIDGE_CONFIG = Object.freeze({
  enabled: false,
  sharedFolders: [],
  allowFileWrite: false,
  clipboardEnabled: false,
  screenshotEnabled: false,
  allowedApps: [],
  serverUrl: "",
});

function normalizeBridgeConfig(raw) {
  const src = raw && typeof raw === "object" ? raw : {};
  return {
    enabled: Boolean(src.enabled),
    sharedFolders: Array.isArray(src.sharedFolders)
      ? [...new Set(src.sharedFolders.filter((p) => typeof p === "string" && p.trim()))]
      : [],
    allowFileWrite: Boolean(src.allowFileWrite),
    clipboardEnabled: Boolean(src.clipboardEnabled),
    screenshotEnabled: Boolean(src.screenshotEnabled),
    allowedApps: Array.isArray(src.allowedApps)
      ? [...new Set(src.allowedApps.filter((a) => typeof a === "string" && a.trim()))]
      : [],
    serverUrl: typeof src.serverUrl === "string" ? src.serverUrl.trim() : "",
  };
}

function isPathInsideRoot(candidateRealPath, rootRealPath) {
  const rel = path.relative(rootRealPath, candidateRealPath);
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

/**
 * Resolve a user-supplied file/directory path strictly inside one of the
 * approved shared folders. Blocks traversal (`..`) and symlink escapes.
 */
function resolveSharedPath(targetPath, sharedFolders, fsImpl = fs) {
  if (typeof targetPath !== "string" || !targetPath.trim()) {
    throw new Error("A file path is required.");
  }
  if (!Array.isArray(sharedFolders) || sharedFolders.length === 0) {
    throw new Error("No shared folders are configured for the desktop bridge.");
  }

  const absoluteTarget = path.resolve(targetPath);
  for (const folder of sharedFolders) {
    let realRoot;
    try {
      realRoot = fsImpl.realpathSync(path.resolve(folder));
    } catch {
      continue;
    }

    // Check existing path directly; for new files (fs.write), validate parent directory.
    let candidateReal;
    try {
      candidateReal = fsImpl.realpathSync(absoluteTarget);
    } catch {
      const parentDir = path.dirname(absoluteTarget);
      let realParent;
      try {
        realParent = fsImpl.realpathSync(parentDir);
      } catch {
        continue;
      }
      candidateReal = path.join(realParent, path.basename(absoluteTarget));
    }

    if (isPathInsideRoot(candidateReal, realRoot)) {
      return candidateReal;
    }
  }

  throw new Error("Path is outside all approved shared folders.");
}

function isBridgeToolAllowed(toolName, config) {
  const cfg = normalizeBridgeConfig(config);
  if (!cfg.enabled || !ALLOWED_BRIDGE_TOOLS.has(toolName)) return false;
  if (toolName === "fs.list" || toolName === "fs.read") return cfg.sharedFolders.length > 0;
  if (toolName === "fs.write") return cfg.sharedFolders.length > 0 && cfg.allowFileWrite;
  if (toolName === "clipboard.read" || toolName === "clipboard.write") return cfg.clipboardEnabled;
  if (toolName === "screenshot.capture") return cfg.screenshotEnabled;
  if (toolName === "apps.launch") return cfg.allowedApps.length > 0;
  return false;
}

module.exports = {
  ALLOWED_BRIDGE_TOOLS,
  DEFAULT_BRIDGE_CONFIG,
  isBridgeToolAllowed,
  isPathInsideRoot,
  normalizeBridgeConfig,
  resolveSharedPath,
};
