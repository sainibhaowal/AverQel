from __future__ import annotations

from pathlib import Path

_BUILTIN_EMBEDDING_MODELS: dict[str, tuple[str, int]] = {
    "ibm-granite/granite-embedding-97m-multilingual-r2": (
        "embeddings/granite-embedding-97m-multilingual-r2",
        384,
    ),
    "Qwen/Qwen3-Embedding-0.6B": ("embeddings/Qwen3-Embedding-0.6B", 384),
}

_BUILTIN_RERANKER_MODELS: dict[str, str] = {
    "Qwen/Qwen3-Reranker-0.6B": "rerankers/Qwen3-Reranker-0.6B",
}


def get_builtin_embedding_dimension(model_name: str) -> int | None:
    item = _BUILTIN_EMBEDDING_MODELS.get(model_name)
    if item is None:
        return None
    _, dimension = item
    return dimension


def get_builtin_embedding_path(models_root: str, model_name: str) -> Path | None:
    item = _BUILTIN_EMBEDDING_MODELS.get(model_name)
    if item is None:
        return None
    relative_path, _ = item
    return Path(models_root, relative_path)


def get_builtin_reranker_path(models_root: str, model_name: str) -> Path | None:
    relative_path = _BUILTIN_RERANKER_MODELS.get(model_name)
    if relative_path is None:
        return None
    return Path(models_root, relative_path)
