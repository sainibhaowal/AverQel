const { normalizeBridgeConfig } = require("./policy.cjs");

function registerBridgeIpcHandlers({
  ipcMain,
  isAverQelSender,
  getConfig,
  saveConfig,
  bridgeClient,
  pickSharedFolder,
}) {
  const guard = (event, fn) => {
    if (!isAverQelSender(event)) {
      return { ok: false, error: "unauthorized_sender" };
    }
    return fn();
  };

  ipcMain.handle("bridge:get-status", (event) =>
    guard(event, () => ({
      config: normalizeBridgeConfig(getConfig()),
      connection: bridgeClient.getStatus(),
    })),
  );

  ipcMain.handle("bridge:update-config", (event, patch) =>
    guard(event, () => {
      const next = normalizeBridgeConfig({ ...getConfig(), ...(patch || {}) });
      saveConfig(next);
      if (!next.enabled) bridgeClient.disconnect();
      return {
        ok: true,
        config: next,
        connection: bridgeClient.getStatus(),
      };
    }),
  );

  ipcMain.handle("bridge:add-shared-folder", (event) =>
    guard(event, async () => {
      const selected = await pickSharedFolder?.();
      if (!selected) return { ok: false, cancelled: true };
      const current = normalizeBridgeConfig(getConfig());
      const next = normalizeBridgeConfig({
        ...current,
        sharedFolders: [...current.sharedFolders, selected],
      });
      saveConfig(next);
      return { ok: true, config: next };
    }),
  );

  ipcMain.handle("bridge:connect", (event, payload) =>
    guard(event, () => bridgeClient.connect(payload || {})),
  );

  ipcMain.handle("bridge:disconnect", (event) =>
    guard(event, () => {
      bridgeClient.disconnect();
      return { ok: true, connection: bridgeClient.getStatus() };
    }),
  );
}

module.exports = { registerBridgeIpcHandlers };
