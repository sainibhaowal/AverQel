from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from app.inference.runtime import LocalInferenceRuntime


class _Tokenizer:
    def encode_batch(self, prompts, *, add_special_tokens):  # type: ignore[no-untyped-def]
        return [
            SimpleNamespace(ids=[1, 2], attention_mask=[1, 1], type_ids=[0, 0])
            for _ in prompts
        ]

    def encode(self, text, *, add_special_tokens):  # type: ignore[no-untyped-def]
        return SimpleNamespace(ids=[4 if text == "yes" else 5])


class _Session:
    def get_inputs(self):  # type: ignore[no-untyped-def]
        return [
            SimpleNamespace(name="input_ids"),
            SimpleNamespace(name="attention_mask"),
            SimpleNamespace(name="position_ids"),
            SimpleNamespace(name="past_key_values.0.key"),
            SimpleNamespace(name="past_key_values.0.value"),
        ]

    def get_outputs(self):  # type: ignore[no-untyped-def]
        return [SimpleNamespace(name="logits")]

    def run(self, _outputs, feed):  # type: ignore[no-untyped-def]
        assert feed["past_key_values.0.key"].shape == (2, 8, 0, 128)
        assert feed["past_key_values.0.value"].shape == (2, 8, 0, 128)
        logits = np.zeros((2, 1, 6), dtype=np.float32)
        logits[0, 0, 4] = 8.0
        logits[1, 0, 5] = 8.0
        return [logits]


def test_qwen_reranker_supplies_empty_kv_cache_and_scores_yes_no() -> None:
    runtime = LocalInferenceRuntime(SimpleNamespace())
    runtime._reranker_models["Qwen/Qwen3-Reranker-0.6B"] = (_Session(), _Tokenizer())

    results = runtime.rerank(
        model_name="Qwen/Qwen3-Reranker-0.6B",
        query="Which passage answers the question?",
        documents=["Relevant passage", "Unrelated passage"],
    )

    assert results[0][0] == 0
    assert results[0][1] > results[1][1]


def test_local_runtime_can_bound_onnx_intra_op_threads(tmp_path, monkeypatch) -> None:
    model_path = tmp_path / "model.onnx"
    tokenizer_path = tmp_path / "tokenizer.json"
    model_path.write_bytes(b"model")
    tokenizer_path.write_text("{}", encoding="utf-8")
    created_options = []

    class Options:
        execution_mode = None
        graph_optimization_level = None
        intra_op_num_threads = 0

        def __init__(self) -> None:
            created_options.append(self)

    class Tokenizer:
        @classmethod
        def from_file(cls, _path):
            return cls()

        def enable_truncation(self, *, max_length):
            assert max_length == 8192

        def get_vocab(self, *, with_added_tokens):
            assert with_added_tokens is True
            return {}

        def enable_padding(self, *, pad_id, pad_token, direction):
            assert (pad_id, pad_token, direction) == (0, "[PAD]", "right")

    class FakeSession:
        def get_providers(self):
            return ["CPUExecutionProvider"]

    fake_onnxruntime = SimpleNamespace(
        SessionOptions=Options,
        ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL="sequential"),
        GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL="all"),
        InferenceSession=lambda *_args, **_kwargs: FakeSession(),
    )
    monkeypatch.setattr(
        LocalInferenceRuntime,
        "_runtime_modules",
        staticmethod(lambda: (fake_onnxruntime, SimpleNamespace(Tokenizer=Tokenizer))),
    )

    runtime = LocalInferenceRuntime(SimpleNamespace(), intra_op_num_threads=2)
    runtime._load_model(tmp_path, "model.onnx")

    assert created_options[0].intra_op_num_threads == 2
