# Desktop Shell Services (`electron/shell`)

Modular Electron shell services for **in-app auto-updates**, **system tray**, and
**launch-at-login** — kept small, testable, and independent from renderer code.

## Layout

| File | Responsibility |
| --- | --- |
| `settings-store.cjs` | Atomic JSON persistence in `app.getPath("userData")/desktop-settings.json`. |
| `launch-at-login.cjs` | OS login-item toggle (`app.setLoginItemSettings` on Windows/macOS, XDG `.desktop` autostart on Linux). |
| `auto-updater.cjs` | Lazy-loaded `electron-updater` lifecycle: check → prompt to download → in-app download with progress → explicit permission to install → restart. |
| `tray.cjs` | System tray icon, tooltip, and dynamic menu (Open, Quick Spotlight, Check/Download/Install Update, Launch at Login, Quit). |
| `shell-ipc.cjs` | Sender-guarded IPC handlers exposed on `window.electron.updater` and `window.electron.desktop`. |

## Update security note

- `autoDownload` and `autoInstallOnAppQuit` are both `false`. AverQel never downloads or installs an update without user action.
- `quitAndInstall(false, true)` runs non-silently so the operating system displays its native PIN, password, or administrator permission prompt (UAC / macOS auth / polkit). AverQel never collects OS credentials itself.

## IPC channels

- `desktop:updater-get-state`
- `desktop:updater-check`
- `desktop:updater-download`
- `desktop:updater-install`
- `desktop:updater-state` (main → renderer event)
- `desktop:get-launch-at-login`
- `desktop:set-launch-at-login`

## Tests

Run `pnpm --dir applications/desktop test` to execute the Node unit tests in `applications/desktop/tests/shell-*.test.cjs`.
