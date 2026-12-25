# 19. Mobile App (Native Android Kotlin/Gradle + React Native)

## Purpose

The AverQel mobile workspace client under `applications/mobile/` provides native
Android (and shared React Native / iOS) access to the AverQel `/api/v1` API
using Expo Router, TypeScript, and `expo-secure-store`. A standalone native
Kotlin/Gradle Android project lives at `applications/mobile/android/`
(`com.averqel.mobile`) so APKs compile directly in Android Studio or GitHub
Actions with no third-party preview app required.

## Screens & Features

| Route | Purpose |
| --- | --- |
| `app/login.tsx` | Email/password sign-in with configurable server URL (supports self-hosted origins). |
| `app/(tabs)/index.tsx` | Home dashboard with Daily Briefing summary and live Quiet Hours status pill. |
| `app/(tabs)/chat.tsx` | DeepSpace conversations list and quick conversation creation. |
| `app/(tabs)/todos.tsx` | Persistent Workspace Todos (list, add, toggle complete). |
| `app/(tabs)/skills.tsx` | Agent Skills (`SKILL.md`) browser and enable/disable switch. |
| `app/(tabs)/settings.tsx` | Account details, Quiet Hours toggle, server URL display, and Sign out. |

## Security Notes

- Access tokens and server URLs are stored exclusively via `expo-secure-store` (never plain AsyncStorage).
- API URL normalization accepts only `https://` and `http://` origins.

## Development & Build Commands

```bash
pnpm --dir applications/mobile install
pnpm --dir applications/mobile typecheck
pnpm --dir applications/mobile test

# Regenerate the native Kotlin/Gradle Android project
pnpm --dir applications/mobile prebuild:android

# Build standalone Android APKs (requires JDK 17 + Android SDK locally)
pnpm --dir applications/mobile build:android:debug
pnpm --dir applications/mobile build:android:release
```

## CI APK Builds

Use the manual GitHub Actions workflow `.github/workflows/build-android.yml` to
compile `debug` or `release` APKs without installing JDK 17 or the Android SDK
locally.

## Related Documentation

- [`applications/mobile/README.md`](../../../applications/mobile/README.md)
- [`backend/docs/architecture/platform-capabilities-master-guide.md`](../architecture/platform-capabilities-master-guide.md)
- Tests: `applications/mobile/tests/mobile-config-and-urls.test.mjs`
