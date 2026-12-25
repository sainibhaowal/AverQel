const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const {
  DEFAULT_BRIDGE_CONFIG,
  isBridgeToolAllowed,
  resolveSharedPath,
} = require("../electron/bridge/policy.cjs");
const {
  listSharedDirectory,
  readSharedFile,
  writeSharedFile,
} = require("../electron/bridge/tools/filesystem.cjs");
const { readClipboard, writeClipboard } = require("../electron/bridge/tools/clipboard.cjs");
const { capturePrimaryScreen } = require("../electron/bridge/tools/screenshot.cjs");
const { launchAllowlistedApp } = require("../electron/bridge/tools/apps.cjs");

function makeTempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "averqel-bridge-test-"));
}

test("default bridge policy denies every capability", () => {
  for (const tool of [
    "fs.list",
    "fs.read",
    "fs.write",
    "clipboard.read",
    "clipboard.write",
    "screenshot.capture",
    "apps.launch",
  ]) {
    assert.equal(isBridgeToolAllowed(tool, DEFAULT_BRIDGE_CONFIG), false);
  }
});

test("filesystem tools confine reads, lists, and writes strictly inside shared roots", () => {
  const root = makeTempDir();
  const outside = makeTempDir();
  const secretPath = path.join(outside, "secret.txt");
  const safePath = path.join(root, "notes.txt");
  fs.writeFileSync(secretPath, "top-secret", "utf8");
  fs.writeFileSync(safePath, "hello bridge", "utf8");

  const config = {
    ...DEFAULT_BRIDGE_CONFIG,
    enabled: true,
    sharedFolders: [root],
    allowFileWrite: true,
  };

  try {
    assert.equal(resolveSharedPath(safePath, [root]), fs.realpathSync(safePath));
    assert.throws(() => resolveSharedPath(secretPath, [root]), /outside all approved/);
    assert.throws(() => resolveSharedPath(path.join(root, "..", path.basename(outside), "secret.txt"), [root]), /outside all approved/);

    const listed = listSharedDirectory({ path: root }, config);
    assert.equal(listed.entries.length, 1);
    assert.equal(listed.entries[0].name, "notes.txt");

    const read = readSharedFile({ path: safePath }, config);
    assert.equal(read.content, "hello bridge");

    const written = writeSharedFile({ path: path.join(root, "new.txt"), content: "created" }, config);
    assert.equal(written.written, true);
    assert.equal(fs.readFileSync(path.join(root, "new.txt"), "utf8"), "created");

    assert.throws(
      () => writeSharedFile({ path: path.join(root, "blocked.txt"), content: "no" }, { ...config, allowFileWrite: false }),
      /disabled/,
    );
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(outside, { recursive: true, force: true });
  }
});

test("filesystem policy blocks symlink escapes outside shared root", () => {
  const root = makeTempDir();
  const outside = makeTempDir();
  const secretPath = path.join(outside, "secret.txt");
  const symlinkPath = path.join(root, "escape.txt");
  fs.writeFileSync(secretPath, "do-not-read", "utf8");
  fs.symlinkSync(secretPath, symlinkPath);
  try {
    assert.throws(() => resolveSharedPath(symlinkPath, [root]), /outside all approved/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(outside, { recursive: true, force: true });
  }
});

test("clipboard, screenshot, and allowlisted app launcher enforce strict opt-in", async () => {
  let clip = "initial";
  const fakeClipboard = {
    readText: () => clip,
    writeText: (val) => {
      clip = val;
    },
  };
  assert.throws(() => readClipboard(fakeClipboard, DEFAULT_BRIDGE_CONFIG), /disabled/);
  const enabledCfg = {
    ...DEFAULT_BRIDGE_CONFIG,
    enabled: true,
    clipboardEnabled: true,
    screenshotEnabled: true,
    allowedApps: ["calculator"],
  };
  assert.equal(readClipboard(fakeClipboard, enabledCfg).text, "initial");
  writeClipboard(fakeClipboard, { text: "updated" }, enabledCfg);
  assert.equal(clip, "updated");

  const fakeCapturer = {
    getSources: async () => [
      { name: "Display 1", thumbnail: { toPNG: () => Buffer.from("png-bytes") } },
    ],
  };
  await assert.rejects(() => capturePrimaryScreen(fakeCapturer, DEFAULT_BRIDGE_CONFIG), /disabled/);
  const shot = await capturePrimaryScreen(fakeCapturer, enabledCfg);
  assert.equal(shot.mimeType, "image/png");
  assert.equal(shot.dataBase64, Buffer.from("png-bytes").toString("base64"));

  const spawned = [];
  assert.throws(() => launchAllowlistedApp({ app: "rm" }, enabledCfg, () => {}), /not in your/);
  const res = launchAllowlistedApp({ app: "calculator" }, enabledCfg, (cmd, args, opts) => {
    spawned.push({ cmd, args, opts });
    return { unref: () => undefined };
  });
  assert.deepEqual(res, { launched: true, app: "calculator" });
  assert.equal(spawned[0].opts.shell, false);
  assert.deepEqual(spawned[0].args, []);
});
