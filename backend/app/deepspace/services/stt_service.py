"""Offline real-time streaming Speech-to-Text service backed by sherpa-onnx."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

STT_SAMPLE_RATE = 16_000
MAX_PCM_CHUNK_BYTES = 65_536
BUILTIN_LOCAL_STT_PROVIDER_ID = "builtin-local-stt"


class SttUnavailableError(RuntimeError):
    """Raised when the offline sherpa-onnx runtime or model files are unavailable."""


@dataclass(frozen=True)
class LocalSttModelSpec:
    """Resolved local ONNX STT model descriptor."""

    model_id: str
    display_name: str
    model_dir: Path
    engine: str = "streaming_zipformer"  # "streaming_zipformer" | "nemo_transducer"


@dataclass(frozen=True)
class TransducerModelFiles:
    """Resolved ONNX transducer model paths for sherpa-onnx."""

    model_dir: Path
    encoder: Path
    decoder: Path
    joiner: Path
    tokens: Path


def _pick_onnx_file(model_dir: Path, prefix: str) -> Path | None:
    int8_matches = sorted(model_dir.glob(f"{prefix}*.int8.onnx"))
    if int8_matches:
        return int8_matches[0]
    matches = sorted(model_dir.glob(f"{prefix}*.onnx"))
    return matches[0] if matches else None


def resolve_stt_model_files(
    models_root: str | Path | None = None,
    model_id: str | None = None,
) -> TransducerModelFiles:
    """Locate the selected streaming Zipformer model or the default installed model."""
    root = Path(models_root or get_settings().local_models_root)
    stt_root = root / "stt"
    if not stt_root.is_dir():
        raise SttUnavailableError(f"STT models directory does not exist: {stt_root}")

    eligible = [
        spec
        for spec in list_local_stt_models(models_root)
        if spec.engine == "streaming_zipformer"
    ]
    if not eligible:
        raise SttUnavailableError(
            f"No streaming Zipformer ONNX model found under {stt_root}."
        )

    target = (model_id or "").strip().lower()
    if target:
        selected = next(
            (spec for spec in eligible if spec.model_id.lower() == target), None
        )
        if selected is None:
            search_term = (
                "zipformer"
                if target in {"zipformer", "sherpa-zipformer-en"}
                else target
            )
            partial = [
                spec for spec in eligible if search_term in spec.model_id.lower()
            ]
            if len(partial) == 1:
                selected = partial[0]
        if selected is None:
            available = (
                ", ".join(spec.model_id for spec in eligible) or "none installed"
            )
            raise SttUnavailableError(
                f"Selected streaming STT model '{model_id}' is not installed or is ambiguous. "
                f"Available models: {available}."
            )
    else:
        selected = eligible[0]

    candidates = [selected.model_dir]
    for candidate in candidates:
        tokens = candidate / "tokens.txt"
        if not tokens.is_file():
            continue
        encoder = _pick_onnx_file(candidate, "encoder")
        decoder = _pick_onnx_file(candidate, "decoder")
        joiner = _pick_onnx_file(candidate, "joiner")
        if encoder and decoder and joiner:
            return TransducerModelFiles(
                model_dir=candidate,
                encoder=encoder,
                decoder=decoder,
                joiner=joiner,
                tokens=tokens,
            )

    raise SttUnavailableError(
        f"No streaming Zipformer ONNX model (encoder/decoder/joiner/tokens.txt) found under {stt_root}"
    )


def list_local_stt_models(
    models_root: str | Path | None = None,
) -> list[LocalSttModelSpec]:
    """Discover installed streaming ONNX STT models under `<local_models_root>/stt`."""
    root = Path(models_root or get_settings().local_models_root)
    stt_root = root / "stt"
    if not stt_root.is_dir():
        return []

    specs: list[LocalSttModelSpec] = []
    candidates = [stt_root] + sorted(p for p in stt_root.iterdir() if p.is_dir())
    for candidate in candidates:
        tokens = candidate / "tokens.txt"
        if not tokens.is_file():
            continue
        encoder = _pick_onnx_file(candidate, "encoder")
        decoder = _pick_onnx_file(candidate, "decoder")
        joiner = _pick_onnx_file(candidate, "joiner")
        if encoder and decoder and joiner:
            lowered = candidate.name.lower()
            is_nemo = "nemo" in lowered or "fast-conformer" in lowered
            label = (
                "FastConformer EN·DE·ES·FR (CPU · Multilingual)"
                if is_nemo
                else (
                    "Streaming Zipformer EN (CPU · Word-by-Word)"
                    if "zipformer" in lowered
                    else candidate.name
                )
            )
            specs.append(
                LocalSttModelSpec(
                    model_id=candidate.name,
                    display_name=label,
                    model_dir=candidate,
                    engine="nemo_transducer" if is_nemo else "streaming_zipformer",
                )
            )
    return specs


_OFFLINE_STT_LOCK = threading.Lock()
_OFFLINE_STT_CACHE: dict[Path, Any] = {}


def get_offline_nemo_recognizer(
    model_id: str | None = None,
    models_root: str | Path | None = None,
) -> Any:
    """Return a cached thread-safe OfflineRecognizer for multilingual NeMo FastConformer."""
    specs = [
        s for s in list_local_stt_models(models_root) if s.engine == "nemo_transducer"
    ]
    if not specs:
        raise SttUnavailableError(
            "No multilingual NeMo FastConformer STT model installed."
        )

    target = (model_id or "").strip().lower()
    chosen = next(
        (
            s
            for s in specs
            if s.model_id.lower() == target or (target and target in s.model_id.lower())
        ),
        specs[0],
    )
    with _OFFLINE_STT_LOCK:
        cached = _OFFLINE_STT_CACHE.get(chosen.model_dir)
        if cached is not None:
            return cached
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise SttUnavailableError("sherpa-onnx is not installed.") from exc

        encoder = _pick_onnx_file(chosen.model_dir, "encoder")
        decoder = _pick_onnx_file(chosen.model_dir, "decoder")
        joiner = _pick_onnx_file(chosen.model_dir, "joiner")
        tokens = chosen.model_dir / "tokens.txt"
        if not (encoder and decoder and joiner and tokens.is_file()):
            raise SttUnavailableError(f"Missing NeMo STT files in {chosen.model_dir}")

        import os

        recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(encoder),
            decoder=str(decoder),
            joiner=str(joiner),
            tokens=str(tokens),
            model_type="nemo_transducer",
            num_threads=min(4, max(2, os.cpu_count() or 2)),
            provider="cpu",
        )
        _OFFLINE_STT_CACHE[chosen.model_dir] = recognizer
        logger.info(
            "Loaded multilingual NeMo FastConformer STT from %s", chosen.model_dir
        )
        return recognizer


def transcribe_local_offline_stt(
    *,
    audio_pcm: bytes,
    model_id: str | None = None,
    models_root: str | Path | None = None,
) -> str:
    """Transcribe 16kHz mono PCM16 audio using local multilingual NeMo FastConformer."""
    samples = pcm16_bytes_to_float32(audio_pcm)
    if len(samples) == 0:
        return ""
    recognizer = get_offline_nemo_recognizer(model_id=model_id, models_root=models_root)
    stream = recognizer.create_stream()
    stream.accept_waveform(STT_SAMPLE_RATE, samples)
    recognizer.decode_stream(stream)
    return str(getattr(stream.result, "text", "") or "").strip()


_RECOGNIZER_LOCK = threading.Lock()
_RECOGNIZER_INSTANCE: Any | None = None
_RECOGNIZER_MODEL_DIR: Path | None = None


def get_online_recognizer(
    models_root: str | Path | None = None,
    *,
    model_id: str | None = None,
) -> Any:
    """Return a cached recognizer for the selected installed streaming model."""
    global _RECOGNIZER_INSTANCE, _RECOGNIZER_MODEL_DIR

    files = resolve_stt_model_files(models_root, model_id=model_id)
    with _RECOGNIZER_LOCK:
        if (
            _RECOGNIZER_INSTANCE is not None
            and _RECOGNIZER_MODEL_DIR == files.model_dir
        ):
            return _RECOGNIZER_INSTANCE

        try:
            import sherpa_onnx
        except ImportError as exc:
            raise SttUnavailableError(
                "sherpa-onnx is not installed in the backend environment."
            ) from exc

        recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(files.tokens),
            encoder=str(files.encoder),
            decoder=str(files.decoder),
            joiner=str(files.joiner),
            num_threads=4,
            sample_rate=STT_SAMPLE_RATE,
            feature_dim=80,
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=1.4,
            rule2_min_trailing_silence=0.65,
            rule3_min_utterance_length=25.0,
            decoding_method="modified_beam_search",
            max_active_paths=8,
            provider="cpu",
        )
        _RECOGNIZER_INSTANCE = recognizer
        _RECOGNIZER_MODEL_DIR = files.model_dir
        logger.info("Loaded sherpa-onnx streaming STT model from %s", files.model_dir)
        return recognizer


def reset_recognizer_cache() -> None:
    """Clear cached recognizer (used in tests)."""
    global _RECOGNIZER_INSTANCE, _RECOGNIZER_MODEL_DIR
    with _RECOGNIZER_LOCK:
        _RECOGNIZER_INSTANCE = None
        _RECOGNIZER_MODEL_DIR = None


def pcm16_bytes_to_float32(pcm_bytes: bytes) -> list[float] | Any:
    """Convert signed 16-bit little-endian mono PCM bytes into normalized [-1.0, 1.0] float32 samples."""
    if not pcm_bytes:
        return []
    usable_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable_len <= 0:
        return []
    try:
        import numpy as np

        return (
            np.frombuffer(pcm_bytes[:usable_len], dtype="<i2").astype(np.float32)
            / 32768.0
        )
    except ImportError:
        import array

        arr = array.array("h")
        arr.frombytes(pcm_bytes[:usable_len])
        return [sample / 32768.0 for sample in arr]


class StreamingSttSession:
    """Per-WebSocket streaming recognition session."""

    def __init__(self, recognizer: Any | None = None) -> None:
        self._recognizer = (
            recognizer if recognizer is not None else get_online_recognizer()
        )
        self._stream = self._recognizer.create_stream()
        self._last_text = ""

    def feed_pcm16(self, pcm_bytes: bytes) -> list[tuple[str, str]]:
        """Consume a 16 kHz mono PCM16 chunk and return [('interim'|'final', text), ...]."""
        samples = pcm16_bytes_to_float32(pcm_bytes)
        if len(samples) == 0:
            return []

        self._stream.accept_waveform(STT_SAMPLE_RATE, samples)
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)

        events: list[tuple[str, str]] = []
        text = str(self._recognizer.get_result(self._stream) or "").strip()
        if self._recognizer.is_endpoint(self._stream):
            if text:
                events.append(("final", text))
            self._recognizer.reset(self._stream)
            self._last_text = ""
        elif text and text != self._last_text:
            self._last_text = text
            events.append(("interim", text))
        return events

    def flush(self) -> list[tuple[str, str]]:
        """Flush trailing buffered audio on stop/disconnect."""
        self._stream.input_finished()
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)
        text = str(self._recognizer.get_result(self._stream) or "").strip()
        self._recognizer.reset(self._stream)
        self._last_text = ""
        return [("final", text)] if text else []
