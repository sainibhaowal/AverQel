# Per pull request changelog entries

When an eligible product PR is merged into `main`, the **Prepare PR Changelog
Entry** workflow generates `PR-<number>.md` from its title and description,
then opens a separate entry PR. It never writes directly to protected `main`
or to the product PR's branch. After the required CI checks pass, the workflow
merges the entry PR automatically. The entry PR does not block the product PR.

For PRs merged before this automation was enabled, or when an entry workflow
needs a retry, run **Prepare PR Changelog Entry** manually with the merged PR
number. The workflow is idempotent, opens or updates the entry PR, waits for
required CI, and merges it automatically when checks pass. The semantic-release
preparation reports missing PR numbers; dispatch the entry workflow for those
merged product PRs and retry version preparation after their CI finishes.

Pull requests labeled `skip-changelog` or `dependencies`, pull requests created
by `github-actions[bot]`, and automation PRs from `changelog-entry/` or
`semantic-release/` branches are excluded. Branch checks keep GitHub App-authored
automation PRs out of the product changelog and prevent recursive entries. The
generated entry contains a machine-readable metadata comment tying its number,
URL, source digest, and merge commit SHA to the product PR. The release
aggregator validates those values against GitHub's merged PR record and confirms
that the PR's merge commit is in the selected tag's commit range.

Each entry and versioned changelog uses the exact merged PR title as its linked
heading. The category is selected from the Conventional Commit type and labels:

| PR title type or label                                                       | Versioned changelog section  |
| ---------------------------------------------------------------------------- | ---------------------------- |
| `feat`, `feature`, `enhancement`, `new-feature`                      | Features and major changes   |
| `fix`, `fixes`, `bug`, `bugfix`, `bug-fix`, `hotfix`, `revert` | Bug fixes                    |
| `security`, `compat`, `compatibility`                                  | Security and reliability     |
| `perf`, `performance`                                                    | Performance                  |
| `docs`, `doc`, `documentation`                                         | Documentation and operations |
| `refactor`, `improve`, `improvement`                                   | Improvements                 |
| Other types, including `chore`, `test`, `build`, and `ci`            | Maintenance                  |

The generated PR description can provide `Summary`, `Highlights`, `Changes`,
`Bug fixes`, `Security and compatibility`, and `Upgrade notes` sections. A
“no highlight” placeholder is filtered out, so it will not appear as a release
highlight. Every eligible PR is still included even when its type falls into
the Maintenance section.

When you dispatch **Release - Manual source release** from protected `main`, it
calculates the next version from Conventional Commit history and opens a
versioned changelog review PR. After a human merges that PR, the same workflow
definition automatically waits for CI and publishes the source release.
That version file contains each eligible PR's linked title in its category,
plus the reviewed summary, highlights, details, and upgrade notes when present.
The workflow updates `CHANGELOGS/CHANGELOG.md` in the same PR. After review and
merge, the source GitHub Release uses that exact versioned Markdown file as its
release notes; publication does not create a separate, differently generated
notes body.
If entries are still pending, preparation stops with the missing PR numbers;
dispatch their entry workflows and rerun preparation after auto-merges finish.
After that PR merges, the workflow verifies CI, creates the calculated tag, and
publishes the source GitHub Release. No one manually dispatches a second mode
or pushes a tag.

Desktop packaging is a separate manual workflow that adds installers and
checksums to the published source release. VPS deployment is a third, separate
manual workflow that selects a published tag.
