function registerShellIpcHandlers({
  ipcMain,
  isAverQelSender,
  updaterController,
  getLaunchAtLoginState,
  setLaunchAtLoginState,
}) {
  const guard = (event, fn) => {
    if (!isAverQelSender(event)) {
      return { ok: false, error: "unauthorized_sender" };
    }
    return fn();
  };

  ipcMain.handle("desktop:updater-get-state", (event) =>
    guard(event, () => updaterController.getState()),
  );
  ipcMain.handle("desktop:updater-check", (event) =>
    guard(event, () => updaterController.checkForUpdates({ manual: true })),
  );
  ipcMain.handle("desktop:updater-download", (event) =>
    guard(event, () => updaterController.downloadUpdate()),
  );
  ipcMain.handle("desktop:updater-install", (event) =>
    guard(event, () => updaterController.installAndRestart()),
  );
  ipcMain.handle("desktop:get-launch-at-login", (event) =>
    guard(event, () => ({ enabled: Boolean(getLaunchAtLoginState()) })),
  );
  ipcMain.handle("desktop:set-launch-at-login", (event, enabled) =>
    guard(event, () => setLaunchAtLoginState(Boolean(enabled))),
  );
}

module.exports = { registerShellIpcHandlers };
