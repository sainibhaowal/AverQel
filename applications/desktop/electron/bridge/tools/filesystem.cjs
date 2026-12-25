const fs = require("node:fs");
const path = require("node:path");
const { resolveSharedPath } = require("../policy.cjs");

const MAX_READ_BYTES = 512 * 1024; // 512 KiB
const MAX_WRITE_BYTES = 512 * 1024;
const MAX_DIR_ENTRIES = 200;

function listSharedDirectory(args, config, fsImpl = fs) {
  const target = resolveSharedPath(args?.path, config.sharedFolders, fsImpl);
  const stat = fsImpl.statSync(target);
  if (!stat.isDirectory()) {
    throw new Error("Target path is not a directory.");
  }
  const dirents = fsImpl.readdirSync(target, { withFileTypes: true }).slice(0, MAX_DIR_ENTRIES);
  return {
    path: target,
    entries: dirents.map((entry) => ({
      name: entry.name,
      kind: entry.isDirectory() ? "directory" : entry.isFile() ? "file" : "other",
      path: path.join(target, entry.name),
    })),
  };
}

function readSharedFile(args, config, fsImpl = fs) {
  const target = resolveSharedPath(args?.path, config.sharedFolders, fsImpl);
  const stat = fsImpl.statSync(target);
  if (!stat.isFile()) {
    throw new Error("Target path is not a file.");
  }
  if (stat.size > MAX_READ_BYTES) {
    throw new Error(`File exceeds the ${MAX_READ_BYTES / 1024} KiB bridge read limit.`);
  }
  const content = fsImpl.readFileSync(target, "utf8");
  return { path: target, sizeBytes: stat.size, content };
}

function writeSharedFile(args, config, fsImpl = fs) {
  if (!config.allowFileWrite) {
    throw new Error("File writes are disabled in Desktop Bridge settings.");
  }
  const content = typeof args?.content === "string" ? args.content : null;
  if (content === null) {
    throw new Error("File content must be text.");
  }
  const bytes = Buffer.byteLength(content, "utf8");
  if (bytes > MAX_WRITE_BYTES) {
    throw new Error(`File content exceeds the ${MAX_WRITE_BYTES / 1024} KiB bridge write limit.`);
  }
  const target = resolveSharedPath(args?.path, config.sharedFolders, fsImpl);
  fsImpl.mkdirSync(path.dirname(target), { recursive: true });
  fsImpl.writeFileSync(target, content, "utf8");
  return { path: target, sizeBytes: bytes, written: true };
}

module.exports = {
  MAX_DIR_ENTRIES,
  MAX_READ_BYTES,
  MAX_WRITE_BYTES,
  listSharedDirectory,
  readSharedFile,
  writeSharedFile,
};
