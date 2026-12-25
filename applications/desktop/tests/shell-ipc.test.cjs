const assert = require("node:assert/strict");
const test = require("node:test");

const { registerShellIpcHandlers } = require("../electron/shell/shell-ipc.cjs");

test("shell IPC handlers reject unauthorized senders and delegate authorized calls", () => {
  const handlers = new Map();
  let loginEnabled = false;
  const calls = [];

  registerShellIpcHandlers({
    ipcMain: {
      handle: (channel, handler) => handlers.set(channel, handler),
    },
    isAverQelSender: (event) => event.trusted === true,
    updaterController: {
      getState: () => ({ status: "idle" }),
      checkForUpdates: (opts) => {
        calls.push(["check", opts]);
        return { ok: true };
      },
      downloadUpdate: () => {
        calls.push(["download"]);
        return { ok: true };
      },
      installAndRestart: () => {
        calls.push(["install"]);
        return { ok: true };
      },
    },
    getLaunchAtLoginState: () => loginEnabled,
    setLaunchAtLoginState: (next) => {
      loginEnabled = next;
      return { enabled: next, supported: true };
    },
  });

  assert.deepEqual(
    handlers.get("desktop:updater-check")({ trusted: false }),
    { ok: false, error: "unauthorized_sender" },
  );
  assert.deepEqual(
    handlers.get("desktop:updater-get-state")({ trusted: true }),
    { status: "idle" },
  );
  assert.deepEqual(
    handlers.get("desktop:updater-check")({ trusted: true }),
    { ok: true },
  );
  assert.deepEqual(
    handlers.get("desktop:set-launch-at-login")({ trusted: true }, true),
    { enabled: true, supported: true },
  );
  assert.deepEqual(
    handlers.get("desktop:get-launch-at-login")({ trusted: true }),
    { enabled: true },
  );
  assert.deepEqual(calls, [["check", { manual: true }]]);
});
