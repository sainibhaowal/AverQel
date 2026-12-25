const assert = require("node:assert/strict");
const test = require("node:test");

const { registerBridgeIpcHandlers } = require("../electron/bridge/bridge-ipc.cjs");
const { buildBridgeWebSocketUrl } = require("../electron/bridge/bridge-client.cjs");

test("bridge IPC rejects unauthorized senders and updates config safely", () => {
  const handlers = new Map();
  let config = { enabled: false, sharedFolders: [] };
  let disconnected = 0;

  registerBridgeIpcHandlers({
    ipcMain: { handle: (channel, fn) => handlers.set(channel, fn) },
    isAverQelSender: (event) => event.trusted === true,
    getConfig: () => config,
    saveConfig: (next) => {
      config = next;
    },
    bridgeClient: {
      getStatus: () => ({ status: "disconnected" }),
      connect: () => ({ ok: true }),
      disconnect: () => {
        disconnected += 1;
      },
    },
    pickSharedFolder: async () => "/home/user/Docs",
  });

  assert.deepEqual(handlers.get("bridge:get-status")({ trusted: false }), {
    ok: false,
    error: "unauthorized_sender",
  });

  const updated = handlers.get("bridge:update-config")({ trusted: true }, { enabled: false });
  assert.equal(updated.ok, true);
  assert.equal(disconnected, 1);
  assert.equal(
    buildBridgeWebSocketUrl("https://averqel.com"),
    "wss://averqel.com/api/v1/desktop-bridge/ws",
  );
  assert.equal(
    buildBridgeWebSocketUrl("http://127.0.0.1:8000"),
    "ws://127.0.0.1:8000/api/v1/desktop-bridge/ws",
  );
});
