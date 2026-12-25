# `frontend/lib/`

Shared API clients, streaming helpers, encryption utilities, exports, and platform helpers imported via `@/lib/...`.

## Structure

| Folder / Files | Purpose |
| --- | --- |
| `api/` | Domain API clients (`automations-api.ts`, `browser-api.ts`, `documents.ts`, `mcp-api.ts`, `providers-api.ts`, `workspace-api.ts`) |
| `api.ts` | Core authenticated fetch client and shared HTTP helpers |
| `crypto/` | Encryption and support E2EE helpers (`crypto.ts`, `supportEncryption.ts`, `supportEncryptionSession.ts`) |
| `export/` | Client-side export helpers (`client-export.ts`, `exportUtils.ts`, `table-export.ts`) |
| `streaming/` | SSE transport helper (`sseTransport.ts`) |
| `utils/` | Specialized utility helpers (`colorUtils.ts`) |
| Top-level helpers | `auth-session-device.ts`, `brand.ts`, `clientOwnedStorage.ts`, `collection-push.ts`, `deepspace-document-notes.ts`, `localDb.ts`, `mcp-context.ts`, `operational-summary.ts`, `profile-avatars.ts`, `realtime.ts`, `release.ts`, `roles.ts`, `utils.ts`, `wake-word.ts` |

Back to [`frontend/README.md`](../README.md).
