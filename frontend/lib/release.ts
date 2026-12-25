// Published releases use vX.Y.Z. Untagged main builds use an immutable
// prerelease identifier such as v1.8.0-main.abc123, or v0.0.0-main.abc123
// before the first reachable stable release tag.
const SEMVER_TAG = /^v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const MAIN_BUILD_VERSION = /^(v\d+\.\d+\.\d+)-main\.[0-9a-f]{12}$/;

// Keep these references explicit. Next.js inlines NEXT_PUBLIC_* values into
// browser bundles, but cannot inline a value accessed through process.env[name].
const configuredVersion = process.env.NEXT_PUBLIC_APP_VERSION?.trim() || "";

/** The release tag embedded into this web or desktop build. */
export const APP_VERSION = SEMVER_TAG.test(configuredVersion) ? configuredVersion : "development";

/** A compact user-facing label; deployment metadata keeps the full build ID. */
export function appVersionLabel(version: string): string {
  const mainBuild = MAIN_BUILD_VERSION.exec(version);
  return mainBuild ? `${mainBuild[1]} main` : version;
}

export const APP_VERSION_LABEL = appVersionLabel(APP_VERSION);

/** Stable GitHub Release asset base used by the landing page download links. */
export const DESKTOP_DOWNLOAD_BASE_URL =
  process.env.NEXT_PUBLIC_DESKTOP_DOWNLOAD_BASE_URL?.trim() ||
  "https://github.com/sainibhaowal/AverQel/releases/latest/download";

export const DESKTOP_LINUX_DOWNLOAD_URL = `${DESKTOP_DOWNLOAD_BASE_URL.replace(/\/$/, "")}/AverQel-linux-amd64.deb`;

export const DESKTOP_WINDOWS_DOWNLOAD_URL = `${DESKTOP_DOWNLOAD_BASE_URL.replace(/\/$/, "")}/AverQel-windows-x64.exe`;

/** Release index for builds without a stable direct-file URL (ARM64, AppImage,
 * rpm, and the unsigned macOS DMGs published with each release). */
export const DESKTOP_RELEASES_URL = "https://github.com/sainibhaowal/AverQel/releases/latest";
