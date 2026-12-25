const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { readDesktopSettings, writeDesktopSettings } = require("./settings-store.cjs");

const LINUX_DESKTOP_FILENAME = "averqel.desktop";

function linuxAutostartPath(env = process.env, homeDir = os.homedir()) {
  const configHome = env.XDG_CONFIG_HOME && env.XDG_CONFIG_HOME.trim()
    ? env.XDG_CONFIG_HOME.trim()
    : path.join(homeDir, ".config");
  return path.join(configHome, "autostart", LINUX_DESKTOP_FILENAME);
}

function escapeDesktopExec(execPath) {
  return `"${String(execPath).replace(/["\\`$]/g, "\\$&")}"`;
}

function buildLinuxDesktopEntry(execPath) {
  return [
    "[Desktop Entry]",
    "Type=Application",
    "Version=1.0",
    "Name=AverQel",
    "Comment=AverQel AI Workspace",
    `Exec=${escapeDesktopExec(execPath)}`,
    "Terminal=false",
    "Hidden=false",
    "X-GNOME-Autostart-enabled=true",
    "",
  ].join("\n");
}

function getLaunchAtLogin({
  app,
  platform = process.platform,
  fsImpl = fs,
  env = process.env,
  homeDir = os.homedir(),
}) {
  if (platform === "linux") {
    const entryPath = linuxAutostartPath(env, homeDir);
    if (fsImpl.existsSync(entryPath)) return true;
    return readDesktopSettings(app, fsImpl).launchAtLogin;
  }
  try {
    return Boolean(app.getLoginItemSettings?.().openAtLogin);
  } catch {
    return readDesktopSettings(app, fsImpl).launchAtLogin;
  }
}

function setLaunchAtLogin({
  app,
  enabled,
  platform = process.platform,
  fsImpl = fs,
  env = process.env,
  homeDir = os.homedir(),
  execPath = process.execPath,
}) {
  const nextEnabled = Boolean(enabled);
  if (platform === "linux") {
    const entryPath = linuxAutostartPath(env, homeDir);
    if (nextEnabled) {
      fsImpl.mkdirSync(path.dirname(entryPath), { recursive: true });
      fsImpl.writeFileSync(entryPath, buildLinuxDesktopEntry(execPath), "utf8");
    } else if (fsImpl.existsSync(entryPath)) {
      fsImpl.unlinkSync(entryPath);
    }
  } else {
    app.setLoginItemSettings?.({
      openAtLogin: nextEnabled,
      path: execPath,
    });
  }
  writeDesktopSettings(app, { launchAtLogin: nextEnabled }, fsImpl);
  return { enabled: nextEnabled, supported: true };
}

module.exports = {
  LINUX_DESKTOP_FILENAME,
  buildLinuxDesktopEntry,
  escapeDesktopExec,
  getLaunchAtLogin,
  linuxAutostartPath,
  setLaunchAtLogin,
};
