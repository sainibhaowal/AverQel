async function capturePrimaryScreen(desktopCapturer, config) {
  if (!config.screenshotEnabled) {
    throw new Error("Screenshot capture is disabled in Desktop Bridge settings.");
  }
  const sources = await desktopCapturer.getSources({
    types: ["screen"],
    thumbnailSize: { width: 1280, height: 720 },
  });
  const primary = sources?.[0];
  if (!primary || !primary.thumbnail) {
    throw new Error("No screen source is available for capture.");
  }
  const pngBuffer = primary.thumbnail.toPNG();
  return {
    mimeType: "image/png",
    dataBase64: pngBuffer.toString("base64"),
    sizeBytes: pngBuffer.length,
    name: primary.name || "Primary Display",
  };
}

module.exports = { capturePrimaryScreen };
