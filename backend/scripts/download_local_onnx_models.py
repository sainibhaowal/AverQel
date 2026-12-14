#!/usr/bin/env python3
"""Download the pinned CPU ONNX model assets used by AverQel's local runtime."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "models"


def hf(repo: str, revision: str, source: str, target: str, sha256: str | None = None):
    return (
        f"https://huggingface.co/{repo}/resolve/{revision}/{source}?download=true",
        target,
        sha256,
    )


ASSETS = [
    # Granite FP32 is the CPU inference graph; retain the requested FP16 graph
    # alongside it for other compatible runtimes and for provenance.
    hf(
        "onnx-community/granite-embedding-97m-multilingual-r2-ONNX",
        "536a9f241cb3f02a9c5995a1e708c784bd274859",
        "onnx/model.onnx",
        "embeddings/granite-embedding-97m-multilingual-r2/model.onnx",
        "68e592b160673d30250824c1116bc6ab33f70efb22b97c9e1d7ce1e69c1c9d70",
    ),
    hf(
        "onnx-community/granite-embedding-97m-multilingual-r2-ONNX",
        "536a9f241cb3f02a9c5995a1e708c784bd274859",
        "onnx/model_fp16.onnx",
        "embeddings/granite-embedding-97m-multilingual-r2/model_fp16.onnx",
        "15a914a2ff40bd45bb3348f35e51359f83b00a3e39d4e20c4bdeabab567dd7dc",
    ),
    *[
        hf(
            "onnx-community/granite-embedding-97m-multilingual-r2-ONNX",
            "536a9f241cb3f02a9c5995a1e708c784bd274859",
            name,
            f"embeddings/granite-embedding-97m-multilingual-r2/{name}",
        )
        for name in (
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        )
    ],
    hf(
        "Qdrant/Qwen3-Embedding-0.6B-onnx",
        "af95f2c416ffe9379369ad64f9113e865db6112c",
        "onnx/model_quantized.onnx",
        "embeddings/Qwen3-Embedding-0.6B/model_quantized.onnx",
        "b39d0623bfc7d2dfc2dcc0d32152c5c5b8d61e9e74679e8222dcce5cf32486b9",
    ),
    *[
        hf(
            "Qdrant/Qwen3-Embedding-0.6B-onnx",
            "af95f2c416ffe9379369ad64f9113e865db6112c",
            name,
            f"embeddings/Qwen3-Embedding-0.6B/{name}",
        )
        for name in (
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        )
    ],
    hf(
        "onnx-community/Qwen3-Reranker-0.6B-ONNX",
        "9995c50e2310679108a55f5ccd16ba8be9f17c20",
        "onnx/model_q4.onnx",
        "rerankers/Qwen3-Reranker-0.6B/model_q4.onnx",
        "787193952a9aa58374381ec7647b160ac6c200a386dbfc3bc998a3c458081330",
    ),
    *[
        hf(
            "onnx-community/Qwen3-Reranker-0.6B-ONNX",
            "9995c50e2310679108a55f5ccd16ba8be9f17c20",
            name,
            f"rerankers/Qwen3-Reranker-0.6B/{name}",
        )
        for name in (
            "config.json",
            "generation_config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        )
    ],
    (
        "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/det/ch_PP-OCRv5_det_mobile.onnx",
        "ocr/rapidocr-ppocrv5/det/ch_PP-OCRv5_det_mobile.onnx",
        "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae",
    ),
    (
        "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/en_PP-OCRv5_rec_mobile.onnx",
        "ocr/rapidocr-ppocrv5/rec/en_PP-OCRv5_rec_mobile.onnx",
        "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8",
    ),
    (
        "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile.onnx",
        "ocr/rapidocr-ppocrv5/rec/latin_PP-OCRv5_rec_mobile.onnx",
        "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a",
    ),
]


def download(url: str, relative_path: str, expected_hash: str | None) -> None:
    destination = ROOT / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    current_dir = destination.parent
    while current_dir != ROOT:
        current_dir.chmod(0o755)
        current_dir = current_dir.parent
    if destination.exists():
        existing_digest = hashlib.sha256()
        with destination.open("rb") as existing:
            while chunk := existing.read(1024 * 1024):
                existing_digest.update(chunk)
        current_hash = existing_digest.hexdigest()
        if expected_hash is None or current_hash == expected_hash:
            destination.chmod(0o644)
            print(f"present {relative_path}", flush=True)
            return
        destination.unlink()

    digest = hashlib.sha256()
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".part", dir=destination.parent
    )
    try:
        with os.fdopen(fd, "wb") as output, urllib.request.urlopen(
            url, timeout=90
        ) as response:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
        actual_hash = digest.hexdigest()
        if expected_hash and actual_hash != expected_hash:
            raise RuntimeError(f"SHA256 mismatch for {relative_path}: {actual_hash}")
        os.replace(temporary_name, destination)
        destination.chmod(0o644)
        print(
            f"downloaded {relative_path} ({destination.stat().st_size} bytes)",
            flush=True,
        )
    except BaseException:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def main() -> int:
    try:
        for url, path, digest in ASSETS:
            download(url, path, digest)
    except Exception as exc:  # noqa: BLE001
        print(f"model download failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
