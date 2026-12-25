#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: $0 <full-git-sha>" >&2
  exit 2
fi

sha="$1"
if ! git cat-file -e "${sha}^{commit}" 2>/dev/null; then
  echo "Commit $sha is not available in this repository" >&2
  exit 2
fi

canonical_tag_pattern='v[0-9]+\.[0-9]+\.[0-9]+'
release_version="$(git tag --points-at "$sha" | grep -Ex "$canonical_tag_pattern" | sort -V | tail -n 1 || true)"
if [[ -n "$release_version" ]]; then
  printf '%s\n' "$release_version"
  exit 0
fi

# Keep image tags unique for untagged main commits while using the latest
# published stable version in this commit's history as the human-readable base.
base_version="$(git tag --merged "$sha" | grep -Ex "$canonical_tag_pattern" | sort -V | tail -n 1 || true)"
base_version="${base_version:-v0.0.0}"
printf '%s-main.%s\n' "$base_version" "${sha:0:12}"
