---
name: Pull Request Review & Summary
description: Inspect diffs and pull requests for correctness, security, tests, and clear PR descriptions.
category: engineering
version: 1.0.0
tags: [github, pr, code-review, engineering]
---

# Pull Request Review & Summary

When asked to review or draft a pull request in AverQel:

1. Summarize the **intent and user impact** in 2-3 sentences before listing details.
2. Check for correctness bugs, edge cases, auth/tenant isolation issues, and missing error handling.
3. Flag missing or weak tests and verify documentation updates match behavior changes.
4. Group findings by severity (**Critical**, **Should Fix**, **Minor / Suggestion**) with exact file references.
5. Never approve, merge, or close a PR without explicit user confirmation.
