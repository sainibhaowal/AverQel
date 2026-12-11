---
name: desktop-release
description: Build, inspect, or troubleshoot AverQel desktop releases containing the shared Electron shell and AverQel frontend. Use for .deb, .exe, release workflow, or release-manifest tasks.
---

# Desktop release workflow

1. Read `AGENT_ENGINEERING_STANDARD.md`, use `production-change` and
   `quality-gates`, and read `applications/desktop/README.md`,
   `.github/workflows/release-semantic.yml`, and the release-related sections
   of `README.md`. Inspect the current worktree and preserve unrelated changes.
2. **Semantic Release Publish** calculates the next canonical `v1.x.x` from
   merged Conventional Commit subjects, opens a reviewed changelog PR, and
   creates the immutable tag and source GitHub Release after that PR merges.
   Desktop publication is a separate manual workflow that builds from the
   published tag and uploads packages to that existing release. Do not add
   separately maintained applications to the AverQel package without an
   explicit product decision.
3. For a local Linux package, use the documented local build sequence:

   ```bash
   BUILD_TARGET=desktop pnpm --dir frontend build
   pnpm --dir applications/desktop build:linux
   ```

   The Linux build emits an AverQel `.deb` package.
4. Eligible product PRs generate per-PR entry PRs under `CHANGELOGS/entries/`
   after the product PR merges. The workflow waits for required CI and
   automatically merges each entry PR when checks pass, without bypassing
   `main` protections. Run Semantic Release Publish after these entries have
   merged. Preparation aggregates them into a versioned changelog PR. If
   entries are missing, dispatch their entry workflows and rerun preparation
   after CI finishes. Merging the release PR creates the calculated tag and
   publishes the source release. Bot-authored and explicitly excluded product
   PRs do not get entries.
5. Manually run **Build Desktop from Published Release** from protected `main`
   with the published tag. It builds Linux AppImage, `.deb`, and `.rpm`
   packages for x64 and ARM64, plus Windows `.exe` installers for x64 and
   ARM64. It requires successful CI, the reviewed versioned changelog, and the
   tag to remain current, then uploads packages, checksums, and a manifest to
   the existing release without changing the release notes or tag.
   macOS is not in the release matrix. VPS deployment is a separate manual
   workflow and must not be triggered as part of a desktop release.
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
