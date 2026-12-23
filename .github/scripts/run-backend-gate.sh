#!/usr/bin/env bash
set -euo pipefail

gate="${1:?gate name is required}"
case "$gate" in
  ruff) ruff check . ;;
  black) black --check . ;;
  mypy) mypy . ;;
  bandit) bandit -r app -q --severity-level medium ;;
  pip-audit) pip-audit -s osv --disable-pip --no-deps --ignore-vuln GHSA-rr9w-vmjp-9cg9 -r requirements.txt && pip-audit -s osv --disable-pip --no-deps --ignore-vuln GHSA-rr9w-vmjp-9cg9 -r requirements-dev.txt ;;
  safety) safety check --full-report -r requirements.txt -r requirements-dev.txt ;;
  pytest) pytest -q -m unit_no_db --dist=loadgroup ;;
  *) echo "Unknown backend gate: $gate" >&2; exit 2 ;;
esac
