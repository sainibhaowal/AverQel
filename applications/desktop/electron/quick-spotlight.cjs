function openSafeExternal(shell, rawUrl) {
  if (typeof rawUrl !== "string") return false;
  try {
    const url = new URL(rawUrl);
    if (url.protocol !== "https:" && url.protocol !== "http:") return false;
    void shell.openExternal(url.toString());
    return true;
  } catch {
    return false;
  }
}

function isQuickSpotlightUrl(rawUrl, appOrigin) {
  if (typeof rawUrl !== "string" || typeof appOrigin !== "string") return false;
  try {
    const url = new URL(rawUrl);
    const origin = new URL(appOrigin).origin;
    return (
      url.origin === origin &&
      url.pathname === "/dashboard/quick-ask" &&
      url.searchParams.get("popup") === "1"
    );
  } catch {
    return false;
  }
}

function resolveMainNavigationUrl(targetPath, appOrigin) {
  if (typeof targetPath !== "string" || targetPath.length === 0 || targetPath.length > 2048) {
    return null;
  }
  const trimmed = targetPath.trim();
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.includes("\\") ||
    /[\u0000-\u001f\u007f]/.test(trimmed)
  ) {
    return null;
  }
  try {
    const origin = new URL(appOrigin).origin;
    const resolved = new URL(trimmed, origin);
    if (resolved.origin !== origin) return null;
    return resolved.toString();
  } catch {
    return null;
  }
}

function registerWindowAndWorkspaceIpcHandlers({
  ipcMain,
  getMainWindow,
  getQuickPopupWindow,
  isAverQelSender,
  isAverQelWindowSender,
  toggleQuickPopup,
  showMainWindow,
  getAppOrigin,
  shell,
}) {
  const authorizeMain = (event, action) => {
    if (!isAverQelSender(event)) {
      throw new Error(`Unauthorized ${action} request.`);
    }
  };
  const authorizeWindow = (event, action) => {
    if (!isAverQelWindowSender(event)) {
      throw new Error(`Unauthorized ${action} request.`);
    }
  };

  ipcMain.handle("window:minimize", (event) => {
    authorizeMain(event, "window minimize");
    getMainWindow()?.minimize();
  });
  ipcMain.handle("window:close", (event) => {
    authorizeMain(event, "window close");
    getMainWindow()?.close();
  });
  ipcMain.handle("window:toggle-maximize", (event) => {
    authorizeMain(event, "window maximize");
    const mainWindow = getMainWindow();
    if (!mainWindow) return false;
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
    return mainWindow.isMaximized();
  });
  ipcMain.handle("window:is-maximized", (event) => {
    authorizeMain(event, "window state");
    return Boolean(getMainWindow()?.isMaximized());
  });
  ipcMain.handle("workspace:toggle-quick-popup", (event) => {
    authorizeWindow(event, "quick spotlight");
    return toggleQuickPopup();
  });
  ipcMain.handle("workspace:open-in-main", (event, targetPath) => {
    authorizeWindow(event, "main window navigation");
    const resolvedUrl = resolveMainNavigationUrl(targetPath, getAppOrigin());
    if (!resolvedUrl) return false;

    const quickPopupWindow = getQuickPopupWindow?.();
    if (quickPopupWindow && !quickPopupWindow.isDestroyed() && quickPopupWindow.isVisible()) {
      quickPopupWindow.hide();
    }

    showMainWindow();
    const mainWindow = getMainWindow();
    if (!mainWindow || mainWindow.isDestroyed()) return false;
    void mainWindow.loadURL(resolvedUrl).catch(() => undefined);
    return true;
  });
  ipcMain.handle("open-external", (event, rawUrl) => {
    authorizeWindow(event, "external link");
    return openSafeExternal(shell, rawUrl);
  });
}

module.exports = {
  isQuickSpotlightUrl,
  openSafeExternal,
  registerWindowAndWorkspaceIpcHandlers,
  resolveMainNavigationUrl,
};
