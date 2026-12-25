const INITIAL_STATE = Object.freeze({
  status: "idle", // idle | checking | available | not-available | downloading | downloaded | error | unavailable
  version: null,
  progress: 0,
  message: null,
});

function loadDefaultUpdater() {
  try {
    // Lazy load so dev/test environments without electron-updater still start cleanly.
    const mod = require("electron-updater");
    return mod?.autoUpdater ?? mod?.default?.autoUpdater ?? null;
  } catch {
    return null;
  }
}

function createAutoUpdaterController({
  app,
  dialog,
  getMainWindow,
  onStateChange = () => undefined,
  autoUpdater = undefined,
}) {
  let updater = autoUpdater === undefined ? loadDefaultUpdater() : autoUpdater;
  let state = {
    ...INITIAL_STATE,
    status: app.isPackaged && updater ? "idle" : "unavailable",
    message: !app.isPackaged
      ? "In-app updates are only active in packaged AverQel builds."
      : updater
        ? null
        : "Updater module is not available in this build.",
  };
  let manualCheckRequested = false;
  let listenersAttached = false;

  function setState(patch) {
    state = { ...state, ...patch };
    try {
      onStateChange(getState());
    } catch {
      // Listener errors must never disrupt the update lifecycle.
    }
    return getState();
  }

  function getState() {
    return { ...state };
  }

  function setTaskbarProgress(value) {
    const win = getMainWindow?.();
    if (win && !win.isDestroyed?.() && typeof win.setProgressBar === "function") {
      win.setProgressBar(value);
    }
  }

  async function promptDownload(version) {
    const win = getMainWindow?.();
    const options = {
      type: "info",
      buttons: ["Download Now", "Later"],
      defaultId: 0,
      cancelId: 1,
      title: "Update Available",
      message: `AverQel v${version} is available.`,
      detail:
        "Download the update inside AverQel now? Nothing is installed until you approve it.",
    };
    const result = win && !win.isDestroyed?.()
      ? await dialog.showMessageBox(win, options)
      : await dialog.showMessageBox(options);
    if (result?.response === 0) {
      await downloadUpdate();
    }
  }

  async function promptInstallAndRestart(version) {
    const win = getMainWindow?.();
    const options = {
      type: "info",
      buttons: ["Install & Restart", "Later"],
      defaultId: 0,
      cancelId: 1,
      title: "Update Ready to Install",
      message: `AverQel v${version} is downloaded and ready.`,
      detail:
        "Click Install & Restart to continue. Your operating system may ask for your PIN, password, or administrator permission to complete installation.",
    };
    const result = win && !win.isDestroyed?.()
      ? await dialog.showMessageBox(win, options)
      : await dialog.showMessageBox(options);
    if (result?.response === 0) {
      return installAndRestart();
    }
    return { ok: true, deferred: true };
  }

  function attachListeners() {
    if (!updater || listenersAttached) return;
    listenersAttached = true;
    updater.autoDownload = false;
    updater.autoInstallOnAppQuit = false;

    updater.on("checking-for-update", () => {
      setState({ status: "checking", message: "Checking for updates…", progress: 0 });
    });

    updater.on("update-available", (info) => {
      const version = info?.version ?? "new";
      setState({
        status: "available",
        version,
        progress: 0,
        message: `AverQel v${version} is available.`,
      });
      void promptDownload(version).catch(() => undefined);
    });

    updater.on("update-not-available", () => {
      const showDialog = manualCheckRequested;
      manualCheckRequested = false;
      setState({
        status: "not-available",
        version: null,
        progress: 0,
        message: "You are on the latest version.",
      });
      if (showDialog) {
        void dialog.showMessageBox({
          type: "info",
          title: "No Updates Available",
          message: "AverQel is up to date.",
          buttons: ["OK"],
        }).catch(() => undefined);
      }
    });

    updater.on("download-progress", (progressInfo) => {
      const percent = Math.max(0, Math.min(100, Math.round(Number(progressInfo?.percent ?? 0))));
      setTaskbarProgress(percent / 100);
      setState({
        status: "downloading",
        progress: percent,
        message: `Downloading update… ${percent}%`,
      });
    });

    updater.on("update-downloaded", (info) => {
      const version = info?.version ?? state.version ?? "new";
      setTaskbarProgress(-1);
      setState({
        status: "downloaded",
        version,
        progress: 100,
        message: `AverQel v${version} is ready to install.`,
      });
      void promptInstallAndRestart(version).catch(() => undefined);
    });

    updater.on("error", (err) => {
      manualCheckRequested = false;
      setTaskbarProgress(-1);
      setState({
        status: "error",
        progress: 0,
        message: err?.message ? String(err.message) : "Update check failed.",
      });
    });
  }

  async function checkForUpdates({ manual = false } = {}) {
    if (!app.isPackaged || !updater) {
      return { ok: false, state: getState() };
    }
    attachListeners();
    manualCheckRequested = Boolean(manual);
    try {
      await updater.checkForUpdates();
      return { ok: true, state: getState() };
    } catch (err) {
      manualCheckRequested = false;
      setState({
        status: "error",
        message: err?.message ? String(err.message) : "Could not check for updates.",
      });
      return { ok: false, state: getState() };
    }
  }

  async function downloadUpdate() {
    if (!app.isPackaged || !updater) {
      return { ok: false, state: getState() };
    }
    attachListeners();
    setState({
      status: "downloading",
      progress: 0,
      message: "Starting update download…",
    });
    try {
      await updater.downloadUpdate();
      return { ok: true, state: getState() };
    } catch (err) {
      setTaskbarProgress(-1);
      setState({
        status: "error",
        progress: 0,
        message: err?.message ? String(err.message) : "Update download failed.",
      });
      return { ok: false, state: getState() };
    }
  }

  function installAndRestart() {
    if (!app.isPackaged || !updater || state.status !== "downloaded") {
      return { ok: false, state: getState() };
    }
    // Non-silent so the OS installer can present native UAC / password / PIN prompts.
    updater.quitAndInstall(false, true);
    return { ok: true, state: getState() };
  }

  function startAutomaticChecks({ delayMs = 4000 } = {}) {
    if (!app.isPackaged || !updater) return null;
    attachListeners();
    const timer = setTimeout(() => {
      void checkForUpdates({ manual: false });
    }, delayMs);
    if (typeof timer.unref === "function") timer.unref();
    return timer;
  }

  return {
    checkForUpdates,
    downloadUpdate,
    getState,
    installAndRestart,
    promptDownload,
    promptInstallAndRestart,
    startAutomaticChecks,
  };
}

module.exports = {
  INITIAL_STATE,
  createAutoUpdaterController,
};
