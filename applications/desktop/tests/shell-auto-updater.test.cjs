const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const test = require("node:test");

const { createAutoUpdaterController } = require("../electron/shell/auto-updater.cjs");

function createFakeUpdater() {
  const emitter = new EventEmitter();
  emitter.autoDownload = true;
  emitter.autoInstallOnAppQuit = true;
  emitter.calls = [];
  emitter.checkForUpdates = async () => {
    emitter.calls.push("checkForUpdates");
  };
  emitter.downloadUpdate = async () => {
    emitter.calls.push("downloadUpdate");
  };
  emitter.quitAndInstall = (isSilent, isForceRunAfter) => {
    emitter.calls.push(["quitAndInstall", isSilent, isForceRunAfter]);
  };
  return emitter;
}

test("auto-updater is unavailable when app is not packaged", async () => {
  const controller = createAutoUpdaterController({
    app: { isPackaged: false },
    dialog: { showMessageBox: async () => ({ response: 1 }) },
    getMainWindow: () => null,
    autoUpdater: createFakeUpdater(),
  });

  assert.equal(controller.getState().status, "unavailable");
  const result = await controller.checkForUpdates({ manual: true });
  assert.equal(result.ok, false);
});

test("auto-updater prompts before download and requires explicit install confirmation", async () => {
  const fakeUpdater = createFakeUpdater();
  const states = [];
  const dialogResponses = [0, 0]; // 1) Download Now, 2) Install & Restart
  const dialogTitles = [];
  const progressValues = [];

  const controller = createAutoUpdaterController({
    app: { isPackaged: true },
    dialog: {
      showMessageBox: async (_winOrOpts, maybeOpts) => {
        const opts = maybeOpts || _winOrOpts;
        dialogTitles.push(opts.title);
        return { response: dialogResponses.shift() ?? 1 };
      },
    },
    getMainWindow: () => ({
      isDestroyed: () => false,
      setProgressBar: (val) => progressValues.push(val),
    }),
    onStateChange: (next) => states.push(next),
    autoUpdater: fakeUpdater,
  });

  await controller.checkForUpdates({ manual: true });
  assert.equal(fakeUpdater.autoDownload, false);
  assert.equal(fakeUpdater.autoInstallOnAppQuit, false);

  fakeUpdater.emit("update-available", { version: "2.0.0" });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(dialogTitles[0], "Update Available");
  assert.ok(fakeUpdater.calls.includes("downloadUpdate"));

  fakeUpdater.emit("download-progress", { percent: 42.4 });
  assert.equal(controller.getState().status, "downloading");
  assert.equal(controller.getState().progress, 42);
  assert.ok(progressValues.includes(0.42));

  fakeUpdater.emit("update-downloaded", { version: "2.0.0" });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(dialogTitles[1], "Update Ready to Install");
  assert.deepEqual(fakeUpdater.calls.at(-1), ["quitAndInstall", false, true]);
  assert.ok(progressValues.includes(-1));
  assert.ok(states.some((s) => s.status === "downloaded" && s.version === "2.0.0"));
});

test("auto-updater does not install when user selects Later", async () => {
  const fakeUpdater = createFakeUpdater();
  const controller = createAutoUpdaterController({
    app: { isPackaged: true },
    dialog: { showMessageBox: async () => ({ response: 1 }) },
    getMainWindow: () => null,
    autoUpdater: fakeUpdater,
  });

  await controller.checkForUpdates();
  fakeUpdater.emit("update-downloaded", { version: "2.1.0" });
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(
    fakeUpdater.calls.some((call) => Array.isArray(call) && call[0] === "quitAndInstall"),
    false,
  );
  assert.equal(controller.getState().status, "downloaded");
});
