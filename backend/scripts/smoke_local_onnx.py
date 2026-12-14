"""Run local CPU smoke checks for built-in embedding, reranking, and OCR models."""

from __future__ import annotations

import json
import math
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from app.core.config import get_settings
from app.inference.runtime import LocalInferenceRuntime
from app.ingestion.services.ocr_service import OcrService


def main() -> None:
    backend_root = Path(__file__).resolve().parents[1]
    models_root = backend_root / "models"
    settings = get_settings()
    settings.local_models_root = str(models_root)
    settings.ocr_model_root = str(models_root / "ocr" / "rapidocr-ppocrv5")
    runtime = LocalInferenceRuntime(settings)

    embeddings = {}
    for model_name, text in (
        (
            "ibm-granite/granite-embedding-97m-multilingual-r2",
            "Represent this sentence for searching relevant passages: Die Kündigungsfrist beträgt dreißig Tage.",
        ),
        (
            "Qwen/Qwen3-Embedding-0.6B",
            "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: Welche Frist gilt?",
        ),
    ):
        vector = runtime.embed_many(
            model_name=model_name,
            texts=[text],
            batch_size=1,
            normalize=True,
        )[0]
        if len(vector) != 384 or not all(math.isfinite(value) for value in vector):
            raise RuntimeError(f"Embedding smoke check failed for {model_name}")
        embeddings[model_name] = {"dimensions": len(vector), "finite": True}

    reranking = runtime.rerank(
        model_name="Qwen/Qwen3-Reranker-0.6B",
        query="What is the cancellation period?",
        documents=[
            "The cancellation period is thirty days.",
            "The office is in Berlin.",
        ],
    )
    if not reranking or reranking[0][0] != 0:
        raise RuntimeError(
            "Reranker smoke check did not rank the relevant passage first"
        )

    image = Image.new("RGB", (900, 180), "white")
    ImageDraw.Draw(image).text((24, 55), "Referenznummer AB-2048", fill="black")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    ocr_settings = settings.model_copy()
    ocr_settings.ocr_enabled = True
    ocr_settings.ocr_languages = ["de"]
    ocr = OcrService(ocr_settings).extract_image_text(buffer.getvalue(), "smoke.png")
    if "AB-2048" not in ocr.text:
        raise RuntimeError(
            "OCR smoke check did not recognize the synthetic reference number"
        )

    print(
        json.dumps(
            {
                "providers": ["CPUExecutionProvider"],
                "embeddings": embeddings,
                "reranker": {
                    "top_document_index": reranking[0][0],
                    "scores": [score for _, score in reranking],
                },
                "ocr": {
                    "engine": ocr.engine,
                    "recognized": ocr.text,
                    "confidence": ocr.confidence,
                },
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
