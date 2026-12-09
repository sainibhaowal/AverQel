# Release and deployment security

This document describes security boundaries and required review; it does not
publish releases or enable GitHub protections. Report vulnerabilities privately
through the process in [SECURITY.md](../SECURITY.md).

## Current automation

The checked-in workflows include pull request CI, a manually dispatched source
release workflow, and a manually dispatched VPS deployment workflow. The
source release workflow checks the exact `main` commit's `CI Passed` result,
collects merged PR titles and descriptions since the previous tag, and creates
the changelog, tag, and source release in one run. It does not create a second
release PR.
The desktop package configuration and local build commands do not establish
that installers have been built, signed, notarized, or published. Inspect the
exact committed workflow and run results before making claims about any
release. The generated release notes configuration in `release.yml` only
categorizes notes when GitHub is asked to generate them; it does not create
releases or validate their contents.

The manual VPS workflow is a separate operation. Review its inputs, permissions,
image verification and deployment steps at the exact commit being deployed.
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
