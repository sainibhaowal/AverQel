const assert = require("node:assert/strict");
const test = require("node:test");

const { createTrayController, updateMenuLabel } = require("../electron/shell/tray.cjs");

test("updateMenuLabel reflects every updater phase cleanly", () => {
  assert.equal(updateMenuLabel({ status: "idle" }), "Check for Updates…");
  assert.equal(updateMenuLabel({ status: "checking" }), "Checking for Updates…");
  assert.equal(
    updateMenuLabel({ status: "available", version: "2.0.0" }),
    "Download Update (v2.0.0)…",
  );
  assert.equal(
    updateMenuLabel({ status: "downloading", progress: 67 }),
    "Downloading Update… 67%",
  );
  assert.equal(
    updateMenuLabel({ status: "downloaded", version: "2.0.0" }),
    "Install v2.0.0 & Restart",
  );
});

test("tray controller builds dynamic menu, handles click, and cleans up on destroy", () => {
  let latestTemplate = [];
  let tooltip = "";
  let destroyed = false;
  let shown = 0;
  let clickHandler = null;
  let launchAtLogin = false;

  class FakeTray {
    on(event, handler) {
      if (event === "click") clickHandler = handler;
    }
    setContextMenu(menu) {
      latestTemplate = menu;
    }
    setToolTip(next) {
      tooltip = next;
    }
    isDestroyed() {
      return destroyed;
    }
    destroy() {
      destroyed = true;
    }
  }

  const controller = createTrayController({
    Tray: FakeTray,
    Menu: { buildFromTemplate: (tpl) => tpl },
    nativeImage: {
      createFromPath: () => ({ resize: () => "resized-icon" }),
    },
    assetsDir: "/assets",
    platform: "linux",
    onShowMain: () => {
      shown += 1;
    },
    onToggleQuickPopup: () => undefined,
    onCheckOrActOnUpdate: () => undefined,
    getLaunchAtLogin: () => launchAtLogin,
    onToggleLaunchAtLogin: (next) => {
      launchAtLogin = next;
    },
    onQuit: () => undefined,
  });

  controller.init();
  assert.equal(tooltip, "AverQel");
  clickHandler();
  assert.equal(shown, 1);

  controller.setUpdaterState({ status: "downloading", progress: 55, version: "2.0.0" });
  assert.equal(tooltip, "AverQel — Downloading update (55%)");
  const updateItem = latestTemplate.find((item) => item.label?.includes("55%"));
  assert.equal(updateItem.enabled, false);

  const loginItem = latestTemplate.find((item) => item.label === "Launch at Login");
  loginItem.click({ checked: true });
  assert.equal(launchAtLogin, true);

  controller.destroy();
  assert.equal(destroyed, true);
});
