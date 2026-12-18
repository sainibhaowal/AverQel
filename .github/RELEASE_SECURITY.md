# Release and deployment security

This document describes security boundaries and required review; it does not
publish releases or enable GitHub protections. Report vulnerabilities privately
through the process in [SECURITY.md](../SECURITY.md).

## Current automation

The checked-in workflows include pull request CI, automatic Release Please
processing on pushes to `main`, a separate desktop-artifact workflow, and a
manually dispatched VPS deployment workflow. Release Please opens or updates a
reviewed release PR after releasable changes reach `main`. That PR receives a
release-metadata check rather than the full code CI suite. Merging the reviewed
release PR triggers Release Please again to create the version tag and GitHub
source release. CI also runs on every push to `main`, so the latest `main` and
tagged release commits carry a `CI Passed` result; the desktop-artifact and VPS
deployment workflows refuse to act without it.

Release Please uses the `RELEASE_PLEASE_TOKEN` repository secret. Scope it to
repository contents, pull requests, and issues. The token triggers the
lightweight metadata check on its release PR. Configure branch protection
independently to require `CI Passed` and human approval; the workflow file does
not create or verify those GitHub repository rules.
The desktop package configuration and local build commands do not establish
that installers have been built, signed, notarized, or published. Inspect the
exact committed workflow and run results before making claims about any
release. The generated release notes configuration in `release.yml` only
categorizes notes when GitHub is asked to generate them; it does not create
releases or validate their contents.

The manual VPS workflow is a separate operation. Review its source commit,
permissions, image verification and deployment steps at the exact commit being
deployed.
A green pull request CI check alone does not establish production health or
verify a desktop package.

## Before publishing artifacts or deploying

- Review the protected source commit, required checks, changes, dependencies,
  provenance, and target environment. Ensure the relevant workflow and its
  credentials are configured and independently reviewed.
- Use least-privilege, scoped, rotated credentials and protected environments;
  never expose secrets in logs, pull requests, or artifacts. Treat forked PR
  code and external inputs as untrusted.
- Verify the artifact's platform and architecture, contents, checksums and
  provenance against the intended source. Test installation and upgrade on
  representative target systems. Publish signing and notarization status
  accurately; checksums alone do not authenticate an artifact.
- Prepare deployment verification and rollback procedures, including database
  migration compatibility and recovery. Do not deploy or publish as a side
  effect of a pull request CI run.

## Branch protection

`configure-main-protection.sh` prints its proposed policy by default. Before an
administrator runs it with `--apply --replace-existing`, review the current
branch protection and rulesets: the API request replaces the branch-protection
policy, including restrictions. The script requires the GitHub Actions
`CI Passed` check, one approval, last-push approval, resolved conversations,
linear history, and administrator enforcement. Availability and organization
policies depend on GitHub plan and settings. Verify the applied policy and
rulesets on GitHub; the script does not configure rulesets or prevent every
possible administrative bypass. Ensure the check has run on the intended
repository before requiring it, and verify branch protection after changes.
