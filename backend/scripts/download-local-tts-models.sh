#!/usr/bin/env bash
set -euo pipefail

MODELS_ROOT="${1:-$(cd "$(dirname "$0")/.." && pwd)/models}"
TTS_DIR="${MODELS_ROOT}/tts"
mkdir -p "${TTS_DIR}"

BASE_URL="https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models"

download_and_extract() {
  local archive="$1"
  local target_dir="$2"
  if [[ -d "${TTS_DIR}/${target_dir}" ]]; then
    echo "[ok] ${target_dir} already exists under ${TTS_DIR}"
    return 0
  fi
  echo "[downloading] ${archive} -> ${TTS_DIR}/${target_dir}"
  local tmp_file
  tmp_file="$(mktemp /tmp/tts-model-XXXXXX.tar.bz2)"
  curl -fL --retry 3 --progress-bar "${BASE_URL}/${archive}" -o "${tmp_file}"
  tar -xjf "${tmp_file}" -C "${TTS_DIR}"
  rm -f "${tmp_file}"
  echo "[done] ${target_dir}"
}

download_and_extract "kokoro-int8-en-v0_19.tar.bz2" "kokoro-int8-en-v0_19"
download_and_extract "vits-piper-en_US-lessac-medium.tar.bz2" "vits-piper-en_US-lessac-medium"
download_and_extract "sherpa-onnx-supertonic-tts-int8-2026-03-06.tar.bz2" "sherpa-onnx-supertonic-tts-int8-2026-03-06"

if [[ ! -f "${TTS_DIR}/kokoro-int8-en-v0_19/lexicon.txt" ]]; then
  echo "[downloading] lexicon-en-us.txt -> Kokoro & Piper"
  curl -fL --retry 3 "${BASE_URL}/lexicon-en-us.txt" -o "${TTS_DIR}/kokoro-int8-en-v0_19/lexicon.txt"
  cp "${TTS_DIR}/kokoro-int8-en-v0_19/lexicon.txt" "${TTS_DIR}/vits-piper-en_US-lessac-medium/lexicon.txt"
fi

VAD_DIR="${MODELS_ROOT}/vad"
mkdir -p "${VAD_DIR}"
if [[ ! -f "${VAD_DIR}/silero_vad.int8.onnx" ]]; then
  echo "[downloading] silero_vad.int8.onnx -> ${VAD_DIR}"
  curl -fL --retry 3 "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.int8.onnx" -o "${VAD_DIR}/silero_vad.int8.onnx"
fi

ls -la "${TTS_DIR}" "${VAD_DIR}"
