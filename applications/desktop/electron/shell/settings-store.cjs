const fs = require("node:fs");
const path = require("node:path");

const SETTINGS_FILENAME = "desktop-settings.json";
const DEFAULT_SETTINGS = Object.freeze({
  launchAtLogin: false,
  bridge: null,
});

function settingsFilePath(app) {
  return path.join(app.getPath("userData"), SETTINGS_FILENAME);
}

function readDesktopSettings(app, fsImpl = fs) {
  const filePath = settingsFilePath(app);
  try {
    const raw = fsImpl.readFileSync(filePath, "utf8");
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return { ...DEFAULT_SETTINGS };
    return {
      ...DEFAULT_SETTINGS,
      launchAtLogin: Boolean(parsed.launchAtLogin),
      bridge: parsed.bridge && typeof parsed.bridge === "object" ? parsed.bridge : null,
    };
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

function writeDesktopSettings(app, patch, fsImpl = fs) {
  const current = readDesktopSettings(app, fsImpl);
  const next = {
    ...current,
    ...(patch && typeof patch === "object" ? patch : {}),
  };
  const filePath = settingsFilePath(app);
  fsImpl.mkdirSync(path.dirname(filePath), { recursive: true });
  const tempPath = `${filePath}.tmp`;
  fsImpl.writeFileSync(tempPath, JSON.stringify(next, null, 2), "utf8");
  fsImpl.renameSync(tempPath, filePath);
  return next;
}

module.exports = {
  DEFAULT_SETTINGS,
  SETTINGS_FILENAME,
  readDesktopSettings,
  settingsFilePath,
  writeDesktopSettings,
};
