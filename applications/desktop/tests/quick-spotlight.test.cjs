const assert = require("node:assert/strict");
const test = require("node:test");

const {
  isQuickSpotlightUrl,
  openSafeExternal,
  registerWindowAndWorkspaceIpcHandlers,
  resolveMainNavigationUrl,
} = require("../electron/quick-spotlight.cjs");

function createFakeIpc() {
  const handlers = new Map();
  return {
    handlers,
    handle(channel, listener) {
      handlers.set(channel, listener);
    },
  };
}

test("detects only the Quick Spotlight popup URL on the trusted app origin", () => {
  assert.equal(
    isQuickSpotlightUrl("https://averqel.com/dashboard/quick-ask?popup=1", "https://averqel.com"),
    true,
  );
  assert.equal(
    isQuickSpotlightUrl("https://averqel.com/dashboard/quick-ask", "https://averqel.com"),
    false,
  );
  assert.equal(
    isQuickSpotlightUrl("https://evil.example/dashboard/quick-ask?popup=1", "https://averqel.com"),
    false,
  );
});

test("resolves only safe relative paths against the app origin for main-window navigation", () => {
  assert.equal(
    resolveMainNavigationUrl("/dashboard/deepspace?prompt=hello", "https://averqel.com"),
    "https://averqel.com/dashboard/deepspace?prompt=hello",
  );
  assert.equal(resolveMainNavigationUrl("https://evil.example/phish", "https://averqel.com"), null);
  assert.equal(resolveMainNavigationUrl("//evil.example/phish", "https://averqel.com"), null);
  assert.equal(resolveMainNavigationUrl("/\\evil.example", "https://averqel.com"), null);
  assert.equal(resolveMainNavigationUrl("javascript:alert(1)", "https://averqel.com"), null);
  assert.equal(resolveMainNavigationUrl("", "https://averqel.com"), null);
});

test("rejects unauthorized senders on window, workspace, and external-link IPC routes", () => {
  const ipcMain = createFakeIpc();
  registerWindowAndWorkspaceIpcHandlers({
    ipcMain,
    getMainWindow: () => null,
    getQuickPopupWindow: () => null,
    isAverQelSender: () => false,
    isAverQelWindowSender: () => false,
    toggleQuickPopup: () => true,
    showMainWindow: () => undefined,
    getAppOrigin: () => "https://averqel.com",
    shell: { openExternal: () => undefined },
  });

  const event = { sender: {}, senderFrame: { url: "https://evil.example" } };
  for (const channel of [
    "window:minimize",
    "window:close",
    "window:toggle-maximize",
    "window:is-maximized",
    "workspace:toggle-quick-popup",
    "workspace:open-in-main",
    "open-external",
  ]) {
    assert.throws(() => ipcMain.handlers.get(channel)(event, "/dashboard/aevora"), /Unauthorized/);
  }
});

test("quick spotlight can navigate main window while window controls stay main-only", () => {
  const ipcMain = createFakeIpc();
  const mainWebContents = { id: "main" };
  const popupWebContents = { id: "popup" };
  const calls = [];
  const mainWindow = {
    isDestroyed: () => false,
    isMaximized: () => false,
    minimize: () => calls.push("minimize"),
    close: () => calls.push("close"),
    maximize: () => calls.push("maximize"),
    unmaximize: () => calls.push("unmaximize"),
    loadURL: async (url) => calls.push(`load:${url}`),
  };
  const popupWindow = {
    isDestroyed: () => false,
    isVisible: () => true,
    hide: () => calls.push("hide-popup"),
  };

  registerWindowAndWorkspaceIpcHandlers({
    ipcMain,
    getMainWindow: () => mainWindow,
    getQuickPopupWindow: () => popupWindow,
    isAverQelSender: (event) => event.sender === mainWebContents,
    isAverQelWindowSender: (event) =>
      event.sender === mainWebContents || event.sender === popupWebContents,
    toggleQuickPopup: () => {
      calls.push("toggle-popup");
      return true;
    },
    showMainWindow: () => calls.push("show-main"),
    getAppOrigin: () => "https://averqel.com",
    shell: { openExternal: (url) => calls.push(`external:${url}`) },
  });

  const popupEvent = { sender: popupWebContents };
  assert.throws(() => ipcMain.handlers.get("window:close")(popupEvent), /Unauthorized/);

  assert.equal(
    ipcMain.handlers.get("workspace:open-in-main")(popupEvent, "https://evil.example"),
    false,
  );
  assert.deepEqual(calls, []);

  assert.equal(
    ipcMain.handlers.get("workspace:open-in-main")(
      popupEvent,
      "/dashboard/query?q=test",
    ),
    true,
  );
  assert.deepEqual(calls, [
    "hide-popup",
    "show-main",
    "load:https://averqel.com/dashboard/query?q=test",
  ]);
});

test("openSafeExternal allows only http and https URLs", () => {
  const opened = [];
  const shell = { openExternal: (url) => opened.push(url) };

  assert.equal(openSafeExternal(shell, "https://example.com/docs"), true);
  assert.equal(openSafeExternal(shell, "http://example.com/page"), true);
  assert.equal(openSafeExternal(shell, "file:///etc/passwd"), false);
  assert.equal(openSafeExternal(shell, "javascript:alert(1)"), false);
  assert.equal(openSafeExternal(shell, "mailto:test@example.com"), false);
  assert.equal(openSafeExternal(shell, "customscheme://launch"), false);
  assert.equal(openSafeExternal(shell, "not a url"), false);
  assert.equal(openSafeExternal(shell, null), false);

  assert.deepEqual(opened, ["https://example.com/docs", "http://example.com/page"]);
});
