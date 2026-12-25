# `frontend/providers/`

Application-wide React context providers imported via `@/providers/...`.

| Path | Purpose |
| --- | --- |
| `AuthContext.tsx` | Authenticated user session, login/logout, and role state |
| `ThemeContext.tsx` | Light/dark theme state and persistence |
| `VoiceAssistantContext.tsx` | Global voice assistant session and audio state provider |
| `voice/types.ts` | Shared Aevora voice metrics, tool, diagnostic, transcript, and context types |
| `voice/helpers.ts` | Pure identity constants, disconnect/mic error formatters, URL/input sanitizers, and transcript normalizers |

Moved here from `app/context/` so `app/` stays focused on Next.js routes and layouts.

Back to [`frontend/README.md`](../README.md).
