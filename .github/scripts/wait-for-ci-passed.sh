#!/usr/bin/env bash
set -Eeuo pipefail

sha="${1:?commit SHA is required}"
repository="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"
max_attempts="${CI_PASSED_MAX_ATTEMPTS:-120}"
poll_interval="${CI_PASSED_POLL_INTERVAL_SECONDS:-60}"

[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || {
  echo "::error::Expected a full commit SHA; received: $sha"
  exit 2
}
[[ "$max_attempts" =~ ^[1-9][0-9]*$ ]] || {
  echo "::error::CI_PASSED_MAX_ATTEMPTS must be a positive integer"
  exit 2
}
[[ "$poll_interval" =~ ^[0-9]+$ ]] || {
  echo "::error::CI_PASSED_POLL_INTERVAL_SECONDS must be a non-negative integer"
  exit 2
}

for ((attempt = 1; attempt <= max_attempts; attempt++)); do
  check_state="$(gh api "repos/${repository}/commits/${sha}/check-runs?per_page=100" \
    --jq '[.check_runs[] | select(.name == "CI Passed")] | sort_by(.started_at // "") | last // {} | [(.status // "missing"), (.conclusion // "")] | @tsv')"
  IFS=$'\t' read -r ci_status ci_conclusion <<<"$check_state"

  if [[ "$ci_status" == completed ]]; then
    [[ "$ci_conclusion" == success ]] || {
      echo "::error::CI Passed for $sha completed with result: ${ci_conclusion:-missing}"
      exit 1
    }
    echo "CI Passed succeeded for $sha."
    exit 0
  fi

  if ((attempt == max_attempts)); then
    echo "::error::Timed out waiting for CI Passed on $sha after ${max_attempts} checks (latest status: ${ci_status:-missing})."
    exit 1
  fi

  echo "Waiting for CI Passed on $sha (status: ${ci_status:-missing}; check ${attempt}/${max_attempts})."
  sleep "$poll_interval"
done
