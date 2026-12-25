const MAX_CLIPBOARD_BYTES = 64 * 1024; // 64 KiB

function readClipboard(clipboard, config) {
  if (!config.clipboardEnabled) {
    throw new Error("Clipboard access is disabled in Desktop Bridge settings.");
  }
  const text = String(clipboard.readText() || "");
  return {
    text: text.slice(0, MAX_CLIPBOARD_BYTES),
    truncated: Buffer.byteLength(text, "utf8") > MAX_CLIPBOARD_BYTES,
  };
}

function writeClipboard(clipboard, args, config) {
  if (!config.clipboardEnabled) {
    throw new Error("Clipboard access is disabled in Desktop Bridge settings.");
  }
  const text = typeof args?.text === "string" ? args.text : null;
  if (text === null) {
    throw new Error("Clipboard text must be a string.");
  }
  if (Buffer.byteLength(text, "utf8") > MAX_CLIPBOARD_BYTES) {
    throw new Error(`Clipboard text exceeds ${MAX_CLIPBOARD_BYTES / 1024} KiB.`);
  }
  clipboard.writeText(text);
  return { written: true, length: text.length };
}

module.exports = {
  MAX_CLIPBOARD_BYTES,
  readClipboard,
  writeClipboard,
};
