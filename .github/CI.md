# Pull request CI

`.github/workflows/ci.yml` runs for every pull request, merge queue entry, push
to `main`, and manual dispatch. The `CI Passed` job fails unless every listed
job succeeds, including when a job is skipped or cancelled. Configure branch
protection or a ruleset to require the `CI Passed` status check; committing this
workflow alone does not configure repository settings. The existing
`configure-main-protection.sh` is an optional administrative setup script.

The gates lint workflows and validate Compose configuration; check backend
formatting, types and security; run the backend suite in disposable isolated
services; lint, test, build and audit the frontend; run isolated Chromium
browser tests; and run desktop source tests. Browser failure diagnostics are
retained for seven days. The browser suite uses mocked local services and the
backend suite cannot reach external providers. Desktop tests do not build or
sign installers. Package builds, platform execution, signing, release and
production deployment require separate validation and are not proven by this
CI workflow.

The workflow requests read-only repository contents permission and does not
reference repository-configured secrets. Checkout uses the automatically issued
`GITHUB_TOKEN`. Review effective permissions and fork-approval settings in
GitHub; this file does not configure them.
Dependency audit services and package registries must be available; failures
are blocking. Before relying on the gate, run it on GitHub for the proposed
commit and inspect failures and skips. The isolated backend runner requires
Docker and must not be replaced with a connection to a development service.

## Configure the required check

After CI has run on the intended repository, an administrator can preview the
branch policy without a token or network request:

```bash
GITHUB_REPOSITORY=OWNER/REPO .github/configure-main-protection.sh
```

Review the current branch protection and rulesets before applying it. The
script's `--apply --replace-existing` options submit a complete replacement
policy and may remove existing restrictions. It requires a repository
administration write token in `GH_TOKEN` or `GITHUB_TOKEN`. Verify the applied
settings and `CI Passed` check on GitHub afterward; rulesets are managed
separately. See [release security](RELEASE_SECURITY.md#branch-protection).
