const path = require("node:path");

function resolveTrayIcon(nativeImage, assetsDir, platform = process.platform) {
  const iconFile = platform === "win32" ? "icon.ico" : "icon.png";
  const image = nativeImage.createFromPath(path.join(assetsDir, iconFile));
  if (platform !== "win32" && typeof image?.resize === "function") {
    return image.resize({ width: 18, height: 18 });
  }
  return image;
}

function updateMenuLabel(updaterState) {
  const status = updaterState?.status ?? "idle";
  const version = updaterState?.version;
  if (status === "checking") return "Checking for Updates…";
  if (status === "available" && version) return `Download Update (v${version})…`;
  if (status === "downloading") {
    const pct = Number.isFinite(updaterState?.progress) ? updaterState.progress : 0;
    return `Downloading Update… ${pct}%`;
  }
  if (status === "downloaded" && version) return `Install v${version} & Restart`;
  return "Check for Updates…";
}

function createTrayController({
  Tray,
  Menu,
  nativeImage,
  assetsDir,
  platform = process.platform,
  onShowMain,
  onToggleQuickPopup,
  onCheckOrActOnUpdate,
  getLaunchAtLogin,
  onToggleLaunchAtLogin,
  onQuit,
}) {
  let tray = null;
  let currentUpdaterState = { status: "idle", version: null, progress: 0 };

  function buildTemplate() {
    const launchAtLogin = Boolean(getLaunchAtLogin?.());
    const updateLabel = updateMenuLabel(currentUpdaterState);
    const updateDisabled =
      currentUpdaterState?.status === "checking" ||
      currentUpdaterState?.status === "downloading";

    return [
      { label: "Open AverQel", click: () => onShowMain?.() },
      { label: "Quick Spotlight", click: () => onToggleQuickPopup?.() },
      { type: "separator" },
      {
        label: updateLabel,
        enabled: !updateDisabled,
        click: () => onCheckOrActOnUpdate?.(currentUpdaterState),
      },
      {
        label: "Launch at Login",
        type: "checkbox",
        checked: launchAtLogin,
        click: (menuItem) => {
          onToggleLaunchAtLogin?.(Boolean(menuItem?.checked));
          refreshMenu();
        },
      },
      { type: "separator" },
      { label: "Quit AverQel", click: () => onQuit?.() },
    ];
  }

  function refreshMenu() {
    if (!tray || tray.isDestroyed?.()) return;
    const menu = Menu.buildFromTemplate(buildTemplate());
    tray.setContextMenu(menu);
    const tooltip =
      currentUpdaterState?.status === "downloading"
        ? `AverQel — Downloading update (${currentUpdaterState.progress}%)`
        : currentUpdaterState?.status === "downloaded"
          ? `AverQel — Update v${currentUpdaterState.version ?? ""} ready`
          : "AverQel";
    tray.setToolTip(tooltip);
  }

  function init() {
    if (tray && !tray.isDestroyed?.()) return tray;
    const icon = resolveTrayIcon(nativeImage, assetsDir, platform);
    tray = new Tray(icon);
    tray.on("click", () => onShowMain?.());
    refreshMenu();
    return tray;
  }

  function setUpdaterState(nextState) {
    currentUpdaterState = nextState || currentUpdaterState;
    refreshMenu();
  }

  function destroy() {
    if (tray && !tray.isDestroyed?.()) {
      tray.destroy();
    }
    tray = null;
  }

  return {
    destroy,
    init,
    refreshMenu,
    setUpdaterState,
  };
}

module.exports = {
  createTrayController,
  resolveTrayIcon,
  updateMenuLabel,
};
