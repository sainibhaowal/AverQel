const {
  app,
  BrowserWindow,
  Menu,
  Tray,
  clipboard,
  desktopCapturer,
  dialog,
  globalShortcut,
  ipcMain,
  nativeImage,
  safeStorage,
  shell,
} = require("electron");
const path = require("node:path");
const { registerAppLifecycle } = require("./app-lifecycle.cjs");
const { loginUrlForOrigin } = require("./initial-url.cjs");
const {
  createOAuthWindow,
  interceptOAuthStartNavigation,
  parseOAuthStartUrl,
} = require("./oauth-window.cjs");
const { CodexDesktopRuntime } = require("./codex-runtime.cjs");
const { registerCodexIpcHandlers } = require("./codex-ipc.cjs");
const { LocalRuntime } = require("./local-runtime.cjs");
const { registerLocalRuntimeIpcHandlers } = require("./local-runtime-ipc.cjs");
const {
  openSafeExternal,
  registerWindowAndWorkspaceIpcHandlers,
} = require("./quick-spotlight.cjs");
const { createAutoUpdaterController } = require("./shell/auto-updater.cjs");
const { getLaunchAtLogin, setLaunchAtLogin } = require("./shell/launch-at-login.cjs");
const { registerShellIpcHandlers } = require("./shell/shell-ipc.cjs");
const { createTrayController } = require("./shell/tray.cjs");
const { readDesktopSettings, writeDesktopSettings } = require("./shell/settings-store.cjs");
const { createBridgeClient } = require("./bridge/bridge-client.cjs");
const { registerBridgeIpcHandlers } = require("./bridge/bridge-ipc.cjs");
const { DEFAULT_BRIDGE_CONFIG, normalizeBridgeConfig } = require("./bridge/policy.cjs");

let mainWindow;
let quickPopupWindow;
let oauthWindow;
let codexRuntime;
let localRuntime;
let trayController;
let updaterController;
let bridgeClient;

const trustedHosts = new Set([
  "averqel.com",
  "localhost",
  "127.0.0.1",
  "accounts.google.com",
  "github.com",
]);

function isTrustedUrl(rawUrl) {
  try {
    const url = new URL(rawUrl);
    return (url.protocol === "https:" || url.protocol === "http:") && trustedHosts.has(url.hostname);
  } catch {
    return rawUrl.startsWith("file:");
  }
}

function appStartUrl() {
  if (!app.isPackaged) {
    return process.env.ELECTRON_START_URL || "http://127.0.0.1:1030";
  }
  return process.env.ELECTRON_PRODUCTION_URL || "https://averqel.com";
}

function isAverQelRenderer(rawUrl) {
  try {
    return new URL(rawUrl).origin === new URL(appStartUrl()).origin;
  } catch {
    return false;
  }
}

function isAverQelSender(event) {
  return event.sender === mainWindow?.webContents
    && isAverQelRenderer(event.senderFrame?.url ?? "");
}

function isAverQelWindowSender(event) {
  const sender = event.sender;
  const isKnownWindow =
    (mainWindow && !mainWindow.isDestroyed() && sender === mainWindow.webContents) ||
    (quickPopupWindow && !quickPopupWindow.isDestroyed() && sender === quickPopupWindow.webContents);
  return Boolean(isKnownWindow) && isAverQelRenderer(event.senderFrame?.url ?? "");
}

function allowedOAuthStartOrigins() {
  return [appStartUrl(), process.env.NEXT_PUBLIC_API_URL].filter(Boolean);
}

function openOAuthWindow(startUrl, provider) {
  if (oauthWindow && !oauthWindow.isDestroyed()) {
    oauthWindow.focus();
    return true;
  }

  oauthWindow = createOAuthWindow({
    BrowserWindow,
    parentWindow: mainWindow,
    startUrl,
    allowedOrigins: allowedOAuthStartOrigins(),
    callbackOrigin: appStartUrl(),
    onComplete: (callbackUrl) => {
      oauthWindow = null;
      if (!mainWindow || mainWindow.isDestroyed()) return;
      void mainWindow.loadURL(callbackUrl).catch(() => undefined);
    },
    onCancel: (cancelledProvider) => {
      oauthWindow = null;
      if (!mainWindow || mainWindow.isDestroyed()) return;
      const loginUrl = new URL("/auth/login", appStartUrl());
      loginUrl.searchParams.set("oauth", "error");
      loginUrl.searchParams.set("provider", cancelledProvider || provider);
      loginUrl.searchParams.set("reason", "cancelled");
      void mainWindow.loadURL(loginUrl.toString()).catch(() => undefined);
    },
  });

  return Boolean(oauthWindow);
}

function handleOAuthStartNavigation(event, rawUrl) {
  return interceptOAuthStartNavigation(
    event,
    rawUrl,
    allowedOAuthStartOrigins(),
    (startUrl, provider) => {
      if (openOAuthWindow(startUrl, provider)) return;
      const loginUrl = new URL("/auth/login", appStartUrl());
      loginUrl.searchParams.set("oauth", "error");
      loginUrl.searchParams.set("provider", provider);
      loginUrl.searchParams.set("reason", "provider");
      void mainWindow?.loadURL(loginUrl.toString()).catch(() => undefined);
    },
  );
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    frame: false,
    title: "AverQel",
    icon: path.join(__dirname, "../assets/icon.png"),
    backgroundColor: "#070b0d",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    const oauthStart = parseOAuthStartUrl(url, allowedOAuthStartOrigins());
    if (oauthStart) {
      void openOAuthWindow(oauthStart.url.toString(), oauthStart.provider);
      return { action: "deny" };
    }
    if (!isTrustedUrl(url)) {
      openSafeExternal(shell, url);
    }
    return { action: "deny" };
  });

  // Keep the native Electron title branded even if Next.js metadata from a
  // previously cached development render tries to replace it.
  mainWindow.webContents.on("page-title-updated", (event) => {
    event.preventDefault();
    mainWindow?.setTitle("AverQel");
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (handleOAuthStartNavigation(event, url)) return;
    if (!isTrustedUrl(url)) {
      event.preventDefault();
      openSafeExternal(shell, url);
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  void mainWindow.loadURL(loginUrlForOrigin(appStartUrl()));
}

function showWindow() {
  if (!mainWindow) {
    if (!app.isReady()) return;
    createWindow();
    return;
  }
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function toggleQuickPopup() {
  if (quickPopupWindow && !quickPopupWindow.isDestroyed()) {
    if (quickPopupWindow.isVisible()) {
      quickPopupWindow.hide();
    } else {
      quickPopupWindow.show();
      quickPopupWindow.focus();
    }
    return true;
  }

  const popupOrigin = new URL("/dashboard/quick-ask?popup=1", appStartUrl()).toString();
  quickPopupWindow = new BrowserWindow({
    width: 640,
    height: 360,
    frame: false,
    alwaysOnTop: true,
    resizable: false,
    skipTaskbar: true,
    backgroundColor: "#0b0f14",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  quickPopupWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (!isTrustedUrl(url)) {
      openSafeExternal(shell, url);
    }
    return { action: "deny" };
  });
  quickPopupWindow.webContents.on("will-navigate", (event, url) => {
    if (handleOAuthStartNavigation(event, url)) return;
    if (!isTrustedUrl(url)) {
      event.preventDefault();
      openSafeExternal(shell, url);
    }
  });
  quickPopupWindow.on("blur", () => {
    if (quickPopupWindow && !quickPopupWindow.isDestroyed()) {
      quickPopupWindow.hide();
    }
  });
  quickPopupWindow.on("closed", () => {
    quickPopupWindow = null;
  });
  void quickPopupWindow.loadURL(popupOrigin).catch(() => undefined);
  return true;
}

const hasSingleInstanceLock = registerAppLifecycle({ app, showWindow });

registerWindowAndWorkspaceIpcHandlers({
  ipcMain,
  getMainWindow: () => mainWindow,
  getQuickPopupWindow: () => quickPopupWindow,
  isAverQelSender,
  isAverQelWindowSender,
  toggleQuickPopup,
  showMainWindow: showWindow,
  getAppOrigin: appStartUrl,
  shell,
});
registerCodexIpcHandlers({
  ipcMain,
  getRuntime: () => codexRuntime,
  isAverQelSender,
});
registerLocalRuntimeIpcHandlers({
  ipcMain,
  getRuntime: () => localRuntime,
  isAverQelSender,
});

updaterController = createAutoUpdaterController({
  app,
  dialog,
  getMainWindow: () => mainWindow,
  onStateChange: (nextState) => {
    trayController?.setUpdaterState(nextState);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("desktop:updater-state", nextState);
    }
  },
});

registerShellIpcHandlers({
  ipcMain,
  isAverQelSender,
  updaterController,
  getLaunchAtLoginState: () => getLaunchAtLogin({ app }),
  setLaunchAtLoginState: (enabled) => {
    const result = setLaunchAtLogin({ app, enabled });
    trayController?.refreshMenu();
    return result;
  },
});

const getBridgeConfig = () =>
  normalizeBridgeConfig(readDesktopSettings(app).bridge || DEFAULT_BRIDGE_CONFIG);
const saveBridgeConfig = (nextConfig) =>
  writeDesktopSettings(app, { bridge: normalizeBridgeConfig(nextConfig) });

bridgeClient = createBridgeClient({
  getConfig: getBridgeConfig,
  clipboard,
  desktopCapturer,
  onStatusChange: (status) => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("bridge:status-changed", status);
    }
  },
});

registerBridgeIpcHandlers({
  ipcMain,
  isAverQelSender,
  getConfig: getBridgeConfig,
  saveConfig: saveBridgeConfig,
  bridgeClient,
  pickSharedFolder: async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      properties: ["openDirectory"],
      title: "Select folder to share with AverQel Desktop Bridge",
    });
    return result.canceled ? null : result.filePaths?.[0] || null;
  },
});

app.whenReady().then(() => {
  if (!hasSingleInstanceLock) return;
  // AverQel uses its own in-app controls; do not show Electron's default menu.
  Menu.setApplicationMenu(null);
  codexRuntime = new CodexDesktopRuntime({
    app,
    safeStorage,
    shell,
    emit: (streamId, frame) => {
      if (!mainWindow?.isDestroyed()) {
        mainWindow.webContents.send("codex:stream-event", { streamId, ...frame });
      }
    },
  });
  localRuntime = new LocalRuntime({
    emit: (streamId, frame) => {
      if (!mainWindow?.isDestroyed()) {
        mainWindow.webContents.send("local-runtime:stream-event", { streamId, ...frame });
      }
    },
  });
  createWindow();
  try {
    trayController = createTrayController({
      Tray,
      Menu,
      nativeImage,
      assetsDir: path.join(__dirname, "../assets"),
      onShowMain: showWindow,
      onToggleQuickPopup: toggleQuickPopup,
      onCheckOrActOnUpdate: (state) => {
        if (state?.status === "available") {
          void updaterController.promptDownload(state.version || "new");
        } else if (state?.status === "downloaded") {
          void updaterController.promptInstallAndRestart(state.version || "new");
        } else {
          void updaterController.checkForUpdates({ manual: true });
        }
      },
      getLaunchAtLogin: () => getLaunchAtLogin({ app }),
      onToggleLaunchAtLogin: (enabled) => {
        setLaunchAtLogin({ app, enabled });
      },
      onQuit: () => app.quit(),
    });
    trayController.init();
    trayController.setUpdaterState(updaterController.getState());
  } catch {
    // Tray may be unavailable in minimal headless desktop sessions.
  }
  updaterController.startAutomaticChecks();
  try {
    globalShortcut.register("CommandOrControl+Shift+Space", () => {
      toggleQuickPopup();
    });
  } catch {
    // Some Linux/Wayland compositors restrict global shortcuts; never block startup.
  }
  app.on("activate", showWindow);
});

app.on("will-quit", () => {
  try {
    globalShortcut.unregisterAll();
  } catch {
    // Ignore cleanup errors
  }
});

app.on("before-quit", () => {
  bridgeClient?.disconnect();
  trayController?.destroy();
  codexRuntime?.cancelAllStreams?.();
  localRuntime?.cancelAllStreams?.();
});
