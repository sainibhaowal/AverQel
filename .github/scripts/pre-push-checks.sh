#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(git rev-parse --show-toplevel)"
[[ "$#" -eq 2 ]] || { echo "pre-push hook requires remote name and URL" >&2; exit 2; }

run_actionlint() {
  local checkout="$1"
  if command -v actionlint >/dev/null 2>&1; then
    (cd "$checkout" && actionlint -color)
  else
    docker run --rm --volume "$checkout:/repo:ro" --workdir /repo rhysd/actionlint:1.7.12 -color
  fi
}

validate_commit() (
  set -Eeuo pipefail
  local commit="$1" temp_root checkout precommit_status=0 actionlint_status=0
  temp_root="$(mktemp -d "${TMPDIR:-/tmp}/averqel-pre-push.XXXXXX")"
  checkout="$temp_root/checkout"
  cleanup() { git -C "$repo_root" worktree remove --force "$checkout" >/dev/null 2>&1 || true; rm -rf -- "$temp_root"; }
  trap cleanup EXIT
  git -C "$repo_root" worktree add --quiet --detach "$checkout" "$commit"
  for dependency_dir in backend/.venv frontend/node_modules; do
    source_dir="$repo_root/$dependency_dir"; target_dir="$checkout/$dependency_dir"
    if [[ -d "$source_dir" && ! -e "$target_dir" && ! -L "$target_dir" ]]; then
      mkdir -p "$(dirname "$target_dir")"; ln -s "$source_dir" "$target_dir"
    fi
  done
  (cd "$checkout" && pre-commit run --all-files) || precommit_status=$?
  run_actionlint "$checkout" || actionlint_status=$?
  (( precommit_status == 0 && actionlint_status == 0 )) || exit 1
)

commits=()
while IFS=' ' read -r local_ref local_sha remote_ref remote_sha extra; do
  [[ -n "${local_ref:-}" ]] || continue
  [[ -z "${extra:-}" && -n "${local_sha:-}" && -n "${remote_ref:-}" && -n "${remote_sha:-}" ]] || exit 2
  [[ "$local_sha" =~ ^0+$ ]] && continue
  git -C "$repo_root" cat-file -e "${local_sha}^{commit}" || exit 1
  [[ " ${commits[*]} " == *" $local_sha "* ]] || commits+=("$local_sha")
done
(( ${#commits[@]} > 0 )) || exit 0
command -v pre-commit >/dev/null 2>&1 || { echo "pre-commit is required" >&2; exit 1; }
command -v actionlint >/dev/null 2>&1 || command -v docker >/dev/null 2>&1 || { echo "Actionlint or Docker is required" >&2; exit 1; }
for commit in "${commits[@]}"; do validate_commit "$commit"; done
