#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
REPEAT=0
OUTPUT_DIR=""

usage() {
  cat <<'EOF'
Run Aevora's deterministic, database-free regression suite and retain reports.

Usage: backend/scripts/test-aevora-quality.sh [--repeat COUNT] [--output-dir PATH]

  --repeat COUNT       Repeat interruption/turn-commit regressions COUNT times
  --output-dir PATH    Store pytest logs and JUnit XML at PATH
  -h, --help           Show this help

The suite uses mocked providers and must not be used to claim live microphone
or real-provider validation. Database-backed tests are intentionally excluded.
EOF
}

while (($#)); do
  case "$1" in
    --repeat)
      (($# >= 2)) || { echo "--repeat needs a count" >&2; exit 2; }
      [[ "$2" =~ ^[0-9]+$ ]] || { echo "--repeat must be a non-negative integer" >&2; exit 2; }
      REPEAT="$2"
      shift 2
      ;;
    --output-dir)
      (($# >= 2)) || { echo "--output-dir needs a path" >&2; exit 2; }
      OUTPUT_DIR="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$OUTPUT_DIR" ]]; then
  OUTPUT_DIR="$BACKEND_DIR/.cache/aevora-quality/$(date -u +%Y%m%dT%H%M%SZ)-$$"
fi
mkdir -p -- "$OUTPUT_DIR"

run_pytest() {
  local report_name="$1"
  shift
  local log_file="$OUTPUT_DIR/${report_name}.log"
  local junit_file="$OUTPUT_DIR/${report_name}.xml"
  echo "Running Aevora tests; log: $log_file; JUnit: $junit_file"
  (
    cd -- "$BACKEND_DIR"
    PYTHONDONTWRITEBYTECODE=1 pytest \
      -m unit_no_db \
      --dist=loadgroup \
      --junitxml="$junit_file" \
      --log-file="$log_file" \
      --log-file-level=DEBUG \
      "$@"
  )
}

AEVORA_TESTS=(
  tests/unit/test_aevora_pipeline_simulation.py
  tests/unit/test_aevora_tool_batches.py
  tests/unit/test_aevora_sessions.py
  tests/unit/test_aevora_workspace_widget_save.py
  tests/unit/test_voice_providers_catalog.py
)

run_pytest core "${AEVORA_TESTS[@]}"

for ((iteration = 1; iteration <= REPEAT; iteration++)); do
  run_pytest "race-${iteration}-streaming-interruption" \
    tests/unit/test_aevora_pipeline_simulation.py::test_aevora_pipeline_streaming_local_stt_initializes_recognizer_and_barges_in
  run_pytest "race-${iteration}-silence-turn-commit" \
    tests/unit/test_aevora_pipeline_simulation.py::test_streaming_stt_commits_turn_even_under_continuous_silence_frames
done

echo "Aevora offline regression suite passed. Reports retained in: $OUTPUT_DIR"
