#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'HELP'
Usage: GITHUB_REPOSITORY=OWNER/REPO .github/configure-main-protection.sh [--apply --replace-existing]

Without options, print the proposed protection policy without contacting GitHub.
--apply --replace-existing submits the complete policy to GitHub and can replace
existing branch-protection settings. Review those settings and any rulesets first.
Set GH_TOKEN or GITHUB_TOKEN to a token with repository administration write access.
HELP
}

mode=dry-run
if [[ $# -eq 1 && "$1" == --help ]]; then usage; exit 0; fi
if [[ $# -eq 2 && "$1" == --apply && "$2" == --replace-existing ]]; then
  mode=apply
elif [[ $# -ne 0 ]]; then
  usage >&2
  exit 2
fi

repository=${GITHUB_REPOSITORY:-}
if [[ ! "$repository" =~ ^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]]; then
  echo 'Set GITHUB_REPOSITORY to an explicit OWNER/REPO.' >&2
  exit 2
fi

policy=$(cat <<'JSON'
{
  "required_status_checks": {"strict": true, "checks": [{"context": "CI Passed", "app_id": 15368}]},
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": false,
    "required_approving_review_count": 1,
    "require_last_push_approval": true
  },
  "required_conversation_resolution": true,
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "block_creations": false
}
JSON
)

if [[ "$mode" == dry-run ]]; then
  printf 'Proposed protection for %s:main (no changes made):\n%s\n' "$repository" "$policy"
  exit 0
fi

token=${GH_TOKEN:-${GITHUB_TOKEN:-}}
if [[ -z "$token" ]]; then
  echo 'Set GH_TOKEN or GITHUB_TOKEN with repository administration write access.' >&2
  exit 1
fi

# Reject characters that could escape curl's quoted config value.
if [[ "$token" == *$'\r'* || "$token" == *$'\n'* || "$token" == *'"'* || "$token" == *'\'* ]]; then
  echo 'Token contains invalid characters.' >&2
  exit 1
fi

# The endpoint replaces the full branch-protection policy. The explicit option
# above prevents treating this operation as a harmless incremental update.
printf 'header = "Authorization: Bearer %s"\n' "$token" |
  curl -q --config - --fail-with-body --silent --show-error \
  --request PUT \
  --url "https://api.github.com/repos/${repository}/branches/main/protection" \
  --header 'Accept: application/vnd.github+json' \
  --header 'X-GitHub-Api-Version: 2022-11-28' \
  --header 'Content-Type: application/json' \
  --data "$policy" >/dev/null
printf 'Protection updated for %s:main. Verify the resulting settings and rulesets on GitHub.\n' "$repository"
