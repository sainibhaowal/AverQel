const { launchAllowlistedApp } = require("./tools/apps.cjs");
const { readClipboard, writeClipboard } = require("./tools/clipboard.cjs");
const { listSharedDirectory, readSharedFile, writeSharedFile } = require("./tools/filesystem.cjs");
const { capturePrimaryScreen } = require("./tools/screenshot.cjs");
const { isBridgeToolAllowed, normalizeBridgeConfig } = require("./policy.cjs");

async function dispatchBridgeTool({
  toolName,
  args,
  config,
  clipboard,
  desktopCapturer,
}) {
  const cfg = normalizeBridgeConfig(config);
  if (!isBridgeToolAllowed(toolName, cfg)) {
    throw new Error(`Desktop Bridge tool '${toolName}' is disabled or not permitted.`);
  }
  switch (toolName) {
    case "fs.list":
      return listSharedDirectory(args, cfg);
    case "fs.read":
      return readSharedFile(args, cfg);
    case "fs.write":
      return writeSharedFile(args, cfg);
    case "clipboard.read":
      return readClipboard(clipboard, cfg);
    case "clipboard.write":
      return writeClipboard(clipboard, args, cfg);
    case "screenshot.capture":
      return await capturePrimaryScreen(desktopCapturer, cfg);
    case "apps.launch":
      return launchAllowlistedApp(args, cfg);
    default:
      throw new Error(`Unsupported Desktop Bridge tool '${toolName}'.`);
  }
}

function buildBridgeWebSocketUrl(serverUrl) {
  const parsed = new URL(serverUrl);
  if (parsed.protocol === "https:") parsed.protocol = "wss:";
  else if (parsed.protocol === "http:") parsed.protocol = "ws:";
  else if (parsed.protocol !== "wss:" && parsed.protocol !== "ws:") {
    throw new Error("Bridge server URL must use http(s) or ws(s).");
  }
  parsed.pathname = "/api/v1/desktop-bridge/ws";
  parsed.search = "";
  return parsed.toString();
}

function createBridgeClient({
  getConfig,
  clipboard,
  desktopCapturer,
  onStatusChange = () => undefined,
  WebSocketImpl = globalThis.WebSocket,
}) {
  let socket = null;
  let reconnectTimer = null;
  let activeToken = null;
  let status = "disconnected";
  let lastError = null;
  let manualDisconnect = false;

  function setStatus(next, error = null) {
    status = next;
    lastError = error;
    try {
      onStatusChange(getStatus());
    } catch {
      // Status listener errors must never break the bridge client.
    }
  }

  function getStatus() {
    const cfg = normalizeBridgeConfig(getConfig());
    return {
      status,
      lastError,
      enabled: cfg.enabled,
      sharedFoldersCount: cfg.sharedFolders.length,
      allowFileWrite: cfg.allowFileWrite,
      clipboardEnabled: cfg.clipboardEnabled,
      screenshotEnabled: cfg.screenshotEnabled,
      allowedAppsCount: cfg.allowedApps.length,
    };
  }

  function clearReconnect() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  }

  function disconnect() {
    manualDisconnect = true;
    activeToken = null;
    clearReconnect();
    if (socket) {
      try {
        socket.close();
      } catch {
        // Ignore close errors.
      }
      socket = null;
    }
    setStatus("disconnected", null);
  }

  function connect({ token, serverUrl } = {}) {
    const cfg = normalizeBridgeConfig(getConfig());
    if (!cfg.enabled) {
      setStatus("disconnected", "Desktop Bridge is disabled.");
      return { ok: false, error: "Desktop Bridge is disabled." };
    }
    const targetBase = (serverUrl || cfg.serverUrl || "").trim();
    if (!targetBase) {
      return { ok: false, error: "Bridge server URL is required." };
    }
    if (!token || typeof token !== "string") {
      return { ok: false, error: "Authentication token is required." };
    }
    if (typeof WebSocketImpl !== "function") {
      setStatus("error", "WebSocket runtime is unavailable.");
      return { ok: false, error: "WebSocket runtime is unavailable." };
    }

    manualDisconnect = false;
    activeToken = token;
    clearReconnect();
    if (socket) {
      try {
        socket.close();
      } catch {
        // Ignore close errors.
      }
    }

    let wsUrl;
    try {
      wsUrl = buildBridgeWebSocketUrl(targetBase);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Invalid bridge URL.";
      setStatus("error", message);
      return { ok: false, error: message };
    }

    setStatus("connecting", null);
    const ws = new WebSocketImpl(wsUrl);
    socket = ws;

    ws.addEventListener("open", () => {
      const currentCfg = normalizeBridgeConfig(getConfig());
      ws.send(
        JSON.stringify({
          type: "bridge.hello",
          token: activeToken,
          capabilities: {
            fs_read: currentCfg.sharedFolders.length > 0,
            fs_write: currentCfg.sharedFolders.length > 0 && currentCfg.allowFileWrite,
            clipboard: currentCfg.clipboardEnabled,
            screenshot: currentCfg.screenshotEnabled,
            apps: currentCfg.allowedApps.length > 0,
          },
        }),
      );
      setStatus("connected", null);
    });

    ws.addEventListener("message", async (event) => {
      let msg;
      try {
        msg = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (msg?.type !== "bridge.invoke" || !msg?.request_id || !msg?.tool) return;
      try {
        const result = await dispatchBridgeTool({
          toolName: msg.tool,
          args: msg.args || {},
          config: getConfig(),
          clipboard,
          desktopCapturer,
        });
        ws.send(
          JSON.stringify({
            type: "bridge.result",
            request_id: msg.request_id,
            ok: true,
            result,
          }),
        );
      } catch (err) {
        ws.send(
          JSON.stringify({
            type: "bridge.result",
            request_id: msg.request_id,
            ok: false,
            error: err instanceof Error ? err.message : "Tool execution failed.",
          }),
        );
      }
    });

    ws.addEventListener("close", () => {
      socket = null;
      if (manualDisconnect) {
        setStatus("disconnected", null);
        return;
      }
      setStatus("disconnected", "Connection closed.");
      if (activeToken && normalizeBridgeConfig(getConfig()).enabled) {
        reconnectTimer = setTimeout(() => {
          void connect({ token: activeToken, serverUrl: targetBase });
        }, 5000);
        if (typeof reconnectTimer.unref === "function") reconnectTimer.unref();
      }
    });

    ws.addEventListener("error", () => {
      setStatus("error", "WebSocket connection error.");
    });

    return { ok: true, wsUrl };
  }

  return {
    connect,
    disconnect,
    getStatus,
    invokeLocal: (toolName, args) =>
      dispatchBridgeTool({
        toolName,
        args,
        config: getConfig(),
        clipboard,
        desktopCapturer,
      }),
  };
}

module.exports = {
  buildBridgeWebSocketUrl,
  createBridgeClient,
  dispatchBridgeTool,
};
