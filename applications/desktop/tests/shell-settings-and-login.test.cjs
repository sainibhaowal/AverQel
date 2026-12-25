const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const {
  readDesktopSettings,
  writeDesktopSettings,
} = require("../electron/shell/settings-store.cjs");
const {
  buildLinuxDesktopEntry,
  escapeDesktopExec,
  getLaunchAtLogin,
  linuxAutostartPath,
  setLaunchAtLogin,
} = require("../electron/shell/launch-at-login.cjs");

function createTempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "averqel-desktop-shell-"));
}

test("settings store reads defaults when missing and persists updates atomically", () => {
  const dir = createTempDir();
  const fakeApp = { getPath: () => dir };
  try {
    assert.deepEqual(readDesktopSettings(fakeApp), { launchAtLogin: false, bridge: null });
    const updated = writeDesktopSettings(fakeApp, { launchAtLogin: true });
    assert.deepEqual(updated, { launchAtLogin: true, bridge: null });
    assert.deepEqual(readDesktopSettings(fakeApp), { launchAtLogin: true, bridge: null });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("linux launch-at-login writes and removes XDG autostart desktop entry", () => {
  const dir = createTempDir();
  const fakeApp = { getPath: () => dir };
  const env = { XDG_CONFIG_HOME: path.join(dir, "config") };
  try {
    assert.equal(getLaunchAtLogin({ app: fakeApp, platform: "linux", env }), false);

    const enabled = setLaunchAtLogin({
      app: fakeApp,
      enabled: true,
      platform: "linux",
      env,
      execPath: "/opt/AverQel/averqel app",
    });
    assert.deepEqual(enabled, { enabled: true, supported: true });
    const entryPath = linuxAutostartPath(env);
    assert.equal(fs.existsSync(entryPath), true);
    const content = fs.readFileSync(entryPath, "utf8");
    assert.ok(content.includes("Name=AverQel"));
    assert.ok(content.includes(escapeDesktopExec("/opt/AverQel/averqel app")));
    assert.equal(getLaunchAtLogin({ app: fakeApp, platform: "linux", env }), true);

    setLaunchAtLogin({ app: fakeApp, enabled: false, platform: "linux", env });
    assert.equal(fs.existsSync(entryPath), false);
    assert.equal(getLaunchAtLogin({ app: fakeApp, platform: "linux", env }), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("non-linux launch-at-login delegates to Electron login item settings", () => {
  const dir = createTempDir();
  let stored = false;
  const fakeApp = {
    getPath: () => dir,
    getLoginItemSettings: () => ({ openAtLogin: stored }),
    setLoginItemSettings: ({ openAtLogin }) => {
      stored = Boolean(openAtLogin);
    },
  };
  try {
    assert.equal(getLaunchAtLogin({ app: fakeApp, platform: "darwin" }), false);
    setLaunchAtLogin({ app: fakeApp, enabled: true, platform: "darwin", execPath: "/Applications/AverQel.app" });
    assert.equal(stored, true);
    assert.equal(getLaunchAtLogin({ app: fakeApp, platform: "darwin" }), true);
    assert.equal(buildLinuxDesktopEntry("/bin/averqel").startsWith("[Desktop Entry]"), true);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
