---
name: desktop-release
description: Build, inspect, or troubleshoot AverQel desktop releases containing the shared Electron shell and AverQel frontend. Use for .deb, .exe, release workflow, or release-manifest tasks.
---

# Desktop release workflow

1. Read `AGENT_ENGINEERING_STANDARD.md`, use `production-change` and
   `quality-gates`, and read `applications/desktop/README.md`,
   `.github/workflows/release-please.yml`,
   `.github/workflows/release-artifacts.yml`, and the release-related sections
   of `README.md`. Inspect the current worktree and preserve unrelated changes.
2. **Release Please** is manual-only. Run it from protected `main` after
   `CI Passed` succeeds to open or update a reviewed release PR that bumps
   `VERSION/VERSION.txt`, `.release-please-manifest.json`,
   `VERSION/CHANGELOG.md`, and the per-version `VERSION/vX.Y.Z.md` notes file
   from Conventional Commit subjects. After merging that PR and waiting for CI
   on the new `main` commit to pass, run Release Please manually again to create
   the immutable `vX.Y.Z` tag and source GitHub Release. Neither merge starts it
   automatically. Desktop publication is a separate manual workflow that builds
   from the published tag and uploads packages to that existing release. Do not
   add separately maintained applications to the AverQel package without an
   explicit product decision.
3. For a local Linux package, use the documented local build sequence:

   ```bash
   BUILD_TARGET=desktop pnpm --dir frontend build
   pnpm --dir applications/desktop build:linux
   ```

   The Linux build emits an AverQel `.deb` package.
4. Release Please maintains the single release PR; there are no per-PR
   changelog entry PRs. The release PR receives only the release-metadata
   check. After merging it, wait for the full CI suite on the new `main` commit
   to pass and run Release Please manually again to publish the tag and source
   release. Neither merge starts Release Please automatically. Never hand-edit
   `VERSION/VERSION.txt`, `.release-please-manifest.json`, or
   `VERSION/CHANGELOG.md` on a normal change, and never push release tags
   manually. `VERSION/vX.Y.Z.md` files are generated release notes; do not
   hand-edit them either.
5. Manually run **Release - Desktop artifacts** from protected `main` with the
   published tag. It builds Linux AppImage, `.deb`, and `.rpm` packages for
   x64 and ARM64, Windows `.exe` installers for x64 and ARM64, and macOS `.dmg`
   images for x64, ARM64, and universal — eleven assets in total. It requires
   the tag to be the current `main` HEAD with a successful `CI Passed` check,
   then uploads packages, checksums, and a manifest to the existing release
   without changing the release notes or tag. The macOS DMGs are unsigned and
   unnotarized; `MACOS-DISTRIBUTION.md` on the release explains Gatekeeper
   behavior. VPS deployment is a separate manual workflow and must not be
   triggered as part of a desktop release.
6. Before desktop publication, verify the selected tag and commit, reviewed
   changelog, generated package names, checksums, and release manifest. Trigger
   a release, publish, or deployment only when the user explicitly requests
   that action.
7. If release or workflow source changes, update the relevant operator docs,
   validate every workflow with the pinned Actionlint image or a local
   Actionlint binary, run applicable tests and quality gates, and inspect the
   diff. CI runs this workflow lint for every pull request. Before any
   requested push, complete the isolated pre-push checklist in `quality-gates`.

Never infer that a package is complete from a successful frontend build alone.
Report the exact platform builds and artifact checks that were actually run.
