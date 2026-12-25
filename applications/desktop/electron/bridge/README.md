# Local Desktop Bridge (`electron/bridge`)

Security-first, outbound-only WebSocket bridge connecting the user's AverQel
desktop app to their authenticated AverQel backend without opening any inbound
network ports.

## Layout

| File | Responsibility |
| --- | --- |
| `policy.cjs` | Default-deny capability policy, `realpath` containment, symlink-escape blocking. |
| `tools/filesystem.cjs` | `fs.list`, `fs.read`, `fs.write` strictly confined to approved shared folders (512 KiB limit). |
| `tools/clipboard.cjs` | `clipboard.read`, `clipboard.write` gated by `clipboardEnabled` (64 KiB limit). |
| `tools/screenshot.cjs` | `screenshot.capture` via Electron `desktopCapturer`, gated by `screenshotEnabled`. |
| `tools/apps.cjs` | `apps.launch` exact-match allowlist only (`shell: false`, no arbitrary arguments). |
| `bridge-client.cjs` | Outbound WebSocket client with tool dispatcher and reconnect backoff. |
| `bridge-ipc.cjs` | Sender-guarded IPC handlers exposed on `window.electron.bridge`. |

## Security defaults

Every capability starts **OFF** (`enabled: false`, `sharedFolders: []`,
`allowFileWrite: false`, `clipboardEnabled: false`, `screenshotEnabled: false`,
`allowedApps: []`). Users must explicitly opt in to each capability.
