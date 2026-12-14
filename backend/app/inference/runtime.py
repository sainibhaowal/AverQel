from __future__ import annotations

import importlib
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

from app.core.config import Settings
from app.providers.services.builtin_local_models import (
    get_builtin_embedding_path,
    get_builtin_reranker_path,
)


class LocalInferenceRuntime:
    """CPU-only ONNX Runtime for AverQel's built-in embedding models."""

    _embedding_models: dict[str, tuple[Any, Any]] = {}
    _reranker_models: dict[str, tuple[Any, Any]] = {}
    _lock = Lock()

    def __init__(
        self, settings: Settings, *, intra_op_num_threads: int | None = None
    ) -> None:
        if intra_op_num_threads is not None and intra_op_num_threads < 1:
            raise ValueError("intra_op_num_threads must be positive when provided")
        self.settings = settings
        self.intra_op_num_threads = intra_op_num_threads

    @staticmethod
    def _runtime_modules() -> tuple[Any, Any]:
        return importlib.import_module("onnxruntime"), importlib.import_module(
            "tokenizers"
        )

    @staticmethod
    def _model_file(model_dir: Path, preferred: str) -> Path:
        direct = model_dir / preferred
        if direct.is_file():
            return direct
        nested = model_dir / "onnx" / preferred
        if nested.is_file():
            return nested
        raise RuntimeError(f"ONNX model file is missing: {preferred}")

    @staticmethod
    def _tokenizer_file(model_dir: Path) -> Path:
        for candidate in (
            model_dir / "tokenizer.json",
            model_dir / "onnx" / "tokenizer.json",
        ):
            if candidate.is_file():
                return candidate
        raise RuntimeError("Local model tokenizer.json is missing")

    def _load_model(
        self,
        model_dir: Path,
        preferred_model_file: str,
        *,
        padding_side: str = "right",
    ) -> tuple[Any, Any]:
        if not model_dir.is_dir():
            raise RuntimeError(f"Local model directory is missing: {model_dir.name}")
        ort, tokenizers = self._runtime_modules()
        options = ort.SessionOptions()
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if self.intra_op_num_threads is not None:
            options.intra_op_num_threads = self.intra_op_num_threads
        session = ort.InferenceSession(
            str(self._model_file(model_dir, preferred_model_file)),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        if session.get_providers() != ["CPUExecutionProvider"]:
            raise RuntimeError("Built-in inference must use CPUExecutionProvider only")
        tokenizer = tokenizers.Tokenizer.from_file(str(self._tokenizer_file(model_dir)))
        tokenizer.enable_truncation(max_length=8192)
        vocabulary = tokenizer.get_vocab(with_added_tokens=True)
        pad_token = next(
            (
                token
                for token in ("<|endoftext|>", "[PAD]", "<pad>")
                if token in vocabulary
            ),
            None,
        )
        tokenizer.enable_padding(
            pad_id=vocabulary[pad_token] if pad_token is not None else 0,
            pad_token=pad_token or "[PAD]",
            direction=padding_side,
        )
        return session, tokenizer

    def load_embedding_model(self, model_name: str) -> tuple[Any, Any]:
        existing = self._embedding_models.get(model_name)
        if existing is not None:
            return existing
        with self._lock:
            existing = self._embedding_models.get(model_name)
            if existing is not None:
                return existing
            model_dir = get_builtin_embedding_path(
                self.settings.local_models_root, model_name
            )
            if model_dir is None:
                raise RuntimeError(
                    f"Unsupported built-in embedding model: {model_name}"
                )
            model_file = (
                "model.onnx"
                if "granite" in model_name.lower()
                else "model_quantized.onnx"
            )
            loaded = self._load_model(model_dir, model_file)
            self._embedding_models[model_name] = loaded
            return loaded

    def load_reranker_model(self, model_name: str) -> tuple[Any, Any]:
        existing = self._reranker_models.get(model_name)
        if existing is not None:
            return existing
        with self._lock:
            existing = self._reranker_models.get(model_name)
            if existing is not None:
                return existing
            model_dir = get_builtin_reranker_path(
                self.settings.local_models_root, model_name
            )
            if model_dir is None:
                raise RuntimeError(f"Unsupported built-in reranker model: {model_name}")
            loaded = self._load_model(model_dir, "model_q4.onnx", padding_side="left")
            self._reranker_models[model_name] = loaded
            return loaded

    @staticmethod
    def _input_feed(session: Any, encodings: list[Any]) -> dict[str, np.ndarray]:
        values = {
            "input_ids": np.asarray(
                [encoding.ids for encoding in encodings], dtype=np.int64
            ),
            "attention_mask": np.asarray(
                [encoding.attention_mask for encoding in encodings], dtype=np.int64
            ),
            "token_type_ids": np.asarray(
                [encoding.type_ids for encoding in encodings], dtype=np.int64
            ),
        }
        attention = values["attention_mask"]
        values["position_ids"] = np.maximum(np.cumsum(attention, axis=1) - 1, 0)
        input_names = {item.name for item in session.get_inputs()}
        return {name: value for name, value in values.items() if name in input_names}

    def embed_many(
        self,
        *,
        model_name: str,
        texts: list[str],
        batch_size: int,
        normalize: bool,
        input_type: str = "passage",
    ) -> list[list[float]]:
        if not texts:
            return []
        session, tokenizer = self.load_embedding_model(model_name)
        vectors: list[list[float]] = []
        for offset in range(0, len(texts), max(int(batch_size), 1)):
            batch = texts[offset : offset + max(int(batch_size), 1)]
            if "qwen3-embedding" in model_name.lower() and input_type == "query":
                batch = [
                    "Instruct: Given a web search query, retrieve relevant passages that answer the query\n"
                    f"Query: {text}"
                    for text in batch
                ]
            encodings = tokenizer.encode_batch(batch, add_special_tokens=True)
            output = session.run(None, self._input_feed(session, encodings))[0]
            attention = np.asarray(
                [item.attention_mask for item in encodings], dtype=np.float32
            )
            if output.ndim != 3:
                raise RuntimeError(
                    "Embedding ONNX output must have batch, sequence, and hidden axes"
                )

            if "granite" in model_name.lower():
                pooled = output[:, 0, :]
            else:
                last_token_indices = np.maximum(
                    attention.sum(axis=1).astype(np.int64) - 1, 0
                )
                pooled = output[np.arange(output.shape[0]), last_token_indices, :]
                # Qwen3 uses Matryoshka embeddings; the service's established
                # pgvector contract is 384 dimensions. Truncate and renormalize.
                pooled = pooled[:, :384]

            if normalize:
                norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                pooled = pooled / np.maximum(norms, 1e-12)
            vectors.extend([[float(value) for value in row] for row in pooled])
        return vectors

    def rerank(
        self,
        *,
        model_name: str,
        query: str,
        documents: list[str],
    ) -> list[tuple[int, float]]:
        if not documents:
            return []
        session, tokenizer = self.load_reranker_model(model_name)
        system_prompt = (
            "Judge whether the Document meets the requirements based on the Query and the "
            'Instruct provided. Note that the answer can only be "yes" or "no".'
        )
        prefix = (
            "<|im_start|>system\n" + system_prompt + "<|im_end|>\n<|im_start|>user\n"
        )
        suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        instruction = (
            "Given a web search query, retrieve relevant passages that answer the query"
        )
        prompts = [
            f"{prefix}<Instruct>: {instruction}\n\n<Query>: {query}\n\n<Document>: {document}{suffix}"
            for document in documents
        ]
        encodings = tokenizer.encode_batch(prompts, add_special_tokens=False)
        input_feed = self._input_feed(session, encodings)
        # Qwen3-Reranker's exported causal-LM graph includes past-key-value
        # inputs. A fresh pairwise score starts with an empty KV cache.
        for item in session.get_inputs():
            if item.name.startswith("past_key_values."):
                input_feed[item.name] = np.zeros(
                    (len(encodings), 8, 0, 128),
                    dtype=np.float32,
                )
        outputs = session.run(None, input_feed)
        output_names = [item.name for item in session.get_outputs()]
        logits_index = output_names.index("logits") if "logits" in output_names else 0
        logits = np.asarray(outputs[logits_index])
        if logits.ndim == 3:
            logits = logits[:, -1, :]
        if logits.ndim != 2 or logits.shape[0] != len(documents):
            raise RuntimeError("Reranker ONNX output does not match the document count")
        yes_ids = tokenizer.encode("yes", add_special_tokens=False).ids
        no_ids = tokenizer.encode("no", add_special_tokens=False).ids
        if not yes_ids or not no_ids:
            raise RuntimeError("Reranker tokenizer is missing yes/no tokens")
        yes_no_logits = logits[:, [yes_ids[0], no_ids[0]]].astype(np.float64)
        yes_no_logits -= yes_no_logits.max(axis=1, keepdims=True)
        probabilities = np.exp(yes_no_logits)
        scores = probabilities[:, 0] / probabilities.sum(axis=1)
        scored = [(index, float(score)) for index, score in enumerate(scores)]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored

    def warmup(self) -> None:
        if self.settings.embedding_provider == "sentence-transformers":
            self.load_embedding_model(self.settings.embedding_model)
        if (
            self.settings.reranking_enabled
            and self.settings.reranking_provider == "sentence-transformers"
        ):
            self.load_reranker_model(self.settings.reranking_model)
