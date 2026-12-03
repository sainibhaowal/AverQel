"""Offline CPU Text-to-Speech service backed by sherpa-onnx ONNX models."""

from __future__ import annotations

import io
import logging
import os
import struct
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BUILTIN_LOCAL_TTS_PROVIDER_ID = "builtin-local-tts"

KOKORO_VOICES: tuple[dict[str, str], ...] = (
    {"id": "1", "label": "Bella (Kokoro · Warm Female)"},
    {"id": "3", "label": "Sarah (Kokoro · Clear Female)"},
    {"id": "4", "label": "Sky (Kokoro · Bright Female)"},
    {"id": "2", "label": "Nicole (Kokoro · Soft Female)"},
    {"id": "0", "label": "Alloy / AF (Kokoro · Neutral Female)"},
    {"id": "5", "label": "Adam (Kokoro · Warm Male)"},
    {"id": "6", "label": "Michael (Kokoro · Conversational Male)"},
    {"id": "7", "label": "Emma (Kokoro · British Female)"},
    {"id": "8", "label": "Isabella (Kokoro · British Soft Female)"},
    {"id": "9", "label": "George (Kokoro · British Male)"},
    {"id": "10", "label": "Lewis (Kokoro · British Deep Male)"},
)

_KOKORO_NAME_TO_SID: dict[str, int] = {
    "af": 0,
    "af_bella": 1,
    "bella": 1,
    "af_nicole": 2,
    "nicole": 2,
    "af_sarah": 3,
    "sarah": 3,
    "af_sky": 4,
    "sky": 4,
    "am_adam": 5,
    "adam": 5,
    "am_michael": 6,
    "michael": 6,
    "bf_emma": 7,
    "emma": 7,
    "bf_isabella": 8,
    "isabella": 8,
    "bm_george": 9,
    "george": 9,
    "bm_lewis": 10,
    "lewis": 10,
}

PIPER_VOICES: tuple[dict[str, str], ...] = (
    {"id": "0", "label": "Lessac (Piper · Ultra-Low Latency US)"},
)

SUPERTONIC_VOICES: tuple[dict[str, str], ...] = (
    {"id": "0", "label": "Supertonic Default (Flow-Matching CPU)"},
    {"id": "1", "label": "Supertonic Voice 2"},
    {"id": "2", "label": "Supertonic Voice 3"},
    {"id": "3", "label": "Supertonic Voice 4"},
)


class TtsUnavailableError(RuntimeError):
    """Raised when local CPU TTS runtime or model files are unavailable."""


@dataclass(frozen=True)
class LocalTtsModelSpec:
    """Resolved local ONNX TTS model descriptor."""

    model_id: str
    display_name: str
    engine: str  # "kokoro" | "piper" | "supertonic"
    model_dir: Path
    voices: tuple[dict[str, str], ...]


def _pick_file(model_dir: Path, patterns: tuple[str, ...]) -> Path | None:
    for pattern in patterns:
        matches = sorted(p for p in model_dir.glob(pattern) if p.is_file())
        if matches:
            return matches[0]
    return None


def _detect_local_tts_spec(candidate: Path) -> LocalTtsModelSpec | None:
    name = candidate.name
    lowered = name.lower()

    # 1. Supertonic flow-matching ONNX
    dur = _pick_file(candidate, ("duration_predictor*.onnx",))
    txt_enc = _pick_file(candidate, ("text_encoder*.onnx",))
    vec_est = _pick_file(candidate, ("vector_estimator*.onnx",))
    vocoder = _pick_file(candidate, ("vocoder*.onnx",))
    tts_json = candidate / "tts.json"
    unicode_idx = _pick_file(candidate, ("unicode_indexer.bin", "unicode_indexer.json"))
    voice_style = _pick_file(candidate, ("voice.bin", "*.bin", "voice_styles/*.json"))
    if (
        dur
        and txt_enc
        and vec_est
        and vocoder
        and tts_json.is_file()
        and unicode_idx
        and voice_style
    ):
        return LocalTtsModelSpec(
            model_id=name,
            display_name="Supertonic ONNX (CPU · Fast Flow-Matching)",
            engine="supertonic",
            model_dir=candidate,
            voices=SUPERTONIC_VOICES,
        )

    # 2. Kokoro-82M ONNX
    voices_bin = candidate / "voices.bin"
    tokens_txt = candidate / "tokens.txt"
    kokoro_model = _pick_file(candidate, ("model.int8.onnx", "model*.onnx"))
    if "kokoro" in lowered and kokoro_model and voices_bin.is_file() and tokens_txt.is_file():
        return LocalTtsModelSpec(
            model_id=name,
            display_name="Kokoro-82M ONNX (CPU · Most Natural)",
            engine="kokoro",
            model_dir=candidate,
            voices=KOKORO_VOICES,
        )

    # 3. Piper VITS ONNX
    vits_model = _pick_file(candidate, ("*.int8.onnx", "*.onnx"))
    if vits_model and tokens_txt.is_file() and ("piper" in lowered or "vits" in lowered):
        return LocalTtsModelSpec(
            model_id=name,
            display_name="Piper Lessac ONNX (CPU · Ultra-Low Latency)",
            engine="piper",
            model_dir=candidate,
            voices=PIPER_VOICES,
        )

    return None


def list_local_tts_models(models_root: str | Path | None = None) -> list[LocalTtsModelSpec]:
    """Discover all installed CPU ONNX TTS models under `<local_models_root>/tts`."""
    root = Path(models_root or get_settings().local_models_root)
    tts_root = root / "tts"
    if not tts_root.is_dir():
        return []

    specs: list[LocalTtsModelSpec] = []
    for candidate in sorted(p for p in tts_root.iterdir() if p.is_dir()):
        spec = _detect_local_tts_spec(candidate)
        if spec is not None:
            specs.append(spec)
    return specs


def resolve_local_tts_model(
    model_id: str | None = None,
    models_root: str | Path | None = None,
) -> LocalTtsModelSpec:
    """Resolve a specific installed local TTS model (or best available default)."""
    installed = list_local_tts_models(models_root)
    if not installed:
        root = Path(models_root or get_settings().local_models_root) / "tts"
        raise TtsUnavailableError(
            f"No local CPU TTS models found under {root}. "
            "Run backend/scripts/download-local-tts-models.sh to install Kokoro, Piper, and Supertonic."
        )

    target = (model_id or "").strip().lower()
    if target:
        for spec in installed:
            if (
                spec.model_id.lower() == target
                or spec.engine == target
                or target in spec.model_id.lower()
            ):
                return spec

    # Prefer Kokoro -> Piper -> Supertonic as default
    for preferred in ("kokoro", "piper", "supertonic"):
        for spec in installed:
            if spec.engine == preferred:
                return spec
    return installed[0]


_TTS_LOCK = threading.Lock()
_TTS_CACHE: dict[Path, Any] = {}


def _build_offline_tts(spec: LocalTtsModelSpec) -> Any:
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise TtsUnavailableError(
            "sherpa-onnx is not installed in the backend environment."
        ) from exc

    num_threads = min(4, max(2, os.cpu_count() or 2))
    data_dir = (
        str(spec.model_dir / "espeak-ng-data")
        if (spec.model_dir / "espeak-ng-data").is_dir()
        else ""
    )

    if spec.engine == "kokoro":
        model_file = _pick_file(spec.model_dir, ("model.int8.onnx", "model*.onnx"))
        if not model_file:
            raise TtsUnavailableError(f"Kokoro model ONNX missing in {spec.model_dir}")
        lexicon_file = spec.model_dir / "lexicon.txt"
        kokoro_cfg = sherpa_onnx.OfflineTtsKokoroModelConfig(
            model=str(model_file),
            voices=str(spec.model_dir / "voices.bin"),
            tokens=str(spec.model_dir / "tokens.txt"),
            lexicon=str(lexicon_file) if lexicon_file.is_file() else "",
            data_dir=data_dir,
        )
        model_cfg = sherpa_onnx.OfflineTtsModelConfig(
            kokoro=kokoro_cfg,
            num_threads=num_threads,
            debug=False,
            provider="cpu",
        )
    elif spec.engine == "piper":
        model_file = _pick_file(spec.model_dir, ("*.int8.onnx", "*.onnx"))
        if not model_file:
            raise TtsUnavailableError(f"Piper ONNX missing in {spec.model_dir}")
        lexicon_file = spec.model_dir / "lexicon.txt"
        vits_cfg = sherpa_onnx.OfflineTtsVitsModelConfig(
            model=str(model_file),
            lexicon=str(lexicon_file) if lexicon_file.is_file() else "",
            tokens=str(spec.model_dir / "tokens.txt"),
            data_dir=data_dir,
        )
        model_cfg = sherpa_onnx.OfflineTtsModelConfig(
            vits=vits_cfg,
            num_threads=num_threads,
            debug=False,
            provider="cpu",
        )
    elif spec.engine == "supertonic":
        dur = _pick_file(spec.model_dir, ("duration_predictor*.onnx",))
        txt_enc = _pick_file(spec.model_dir, ("text_encoder*.onnx",))
        vec_est = _pick_file(spec.model_dir, ("vector_estimator*.onnx",))
        vocoder = _pick_file(spec.model_dir, ("vocoder*.onnx",))
        unicode_idx = _pick_file(spec.model_dir, ("unicode_indexer.bin", "unicode_indexer.json"))
        voice_style = _pick_file(spec.model_dir, ("voice.bin", "*.bin", "voice_styles/*.json"))
        if not (dur and txt_enc and vec_est and vocoder and unicode_idx and voice_style):
            raise TtsUnavailableError(f"Supertonic ONNX files missing in {spec.model_dir}")
        super_cfg = sherpa_onnx.OfflineTtsSupertonicModelConfig(
            duration_predictor=str(dur),
            text_encoder=str(txt_enc),
            vector_estimator=str(vec_est),
            vocoder=str(vocoder),
            tts_json=str(spec.model_dir / "tts.json"),
            unicode_indexer=str(unicode_idx),
            voice_style=str(voice_style),
        )
        model_cfg = sherpa_onnx.OfflineTtsModelConfig(
            supertonic=super_cfg,
            num_threads=num_threads,
            debug=False,
            provider="cpu",
        )
    else:
        raise TtsUnavailableError(f"Unsupported local TTS engine: {spec.engine}")

    tts_cfg = sherpa_onnx.OfflineTtsConfig(model=model_cfg)
    if not tts_cfg.validate():
        raise TtsUnavailableError(f"Invalid sherpa-onnx TTS configuration for {spec.model_id}")
    return sherpa_onnx.OfflineTts(tts_cfg)


def get_local_tts_engine(
    model_id: str | None = None,
    models_root: str | Path | None = None,
) -> tuple[Any, LocalTtsModelSpec]:
    """Return a cached thread-safe OfflineTts instance and its resolved model spec."""
    spec = resolve_local_tts_model(model_id=model_id, models_root=models_root)
    with _TTS_LOCK:
        cached = _TTS_CACHE.get(spec.model_dir)
        if cached is not None:
            return cached, spec
        instance = _build_offline_tts(spec)
        _TTS_CACHE[spec.model_dir] = instance
        logger.info("Loaded local CPU TTS model '%s' (%s)", spec.model_id, spec.engine)
        return instance, spec


def _resolve_speaker_id(spec: LocalTtsModelSpec, voice_name: str | None) -> int:
    raw = str(voice_name or "").strip()
    if not raw:
        return 1 if spec.engine == "kokoro" else 0
    if raw.isdigit():
        return max(0, int(raw))
    if spec.engine == "kokoro":
        return _KOKORO_NAME_TO_SID.get(raw.lower(), 1)
    return 0


def _samples_to_pcm16(samples: Any) -> bytes:
    """Convert float32 [-1.0, 1.0] samples to signed 16-bit little-endian PCM bytes."""
    buf = bytearray()
    for sample in samples:
        clamped = max(-1.0, min(1.0, float(sample)))
        buf.extend(struct.pack("<h", int(clamped * 32767.0)))
    return bytes(buf)


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int) -> bytes:
    """Wrap raw mono PCM16 bytes in a RIFF/WAV container."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return out.getvalue()


def synthesize_local_tts(
    *,
    text: str,
    model_id: str | None = None,
    voice_name: str | None = None,
    speed: float = 1.0,
    models_root: str | Path | None = None,
) -> tuple[bytes, int]:
    """Synthesize text on CPU using the selected local ONNX TTS model -> (pcm16, sample_rate)."""
    cleaned = text.strip()
    if not cleaned:
        return b"", 24000

    tts, spec = get_local_tts_engine(model_id=model_id, models_root=models_root)
    sid = _resolve_speaker_id(spec, voice_name)
    audio = tts.generate(cleaned[:4000], sid=sid, speed=speed)
    samples = getattr(audio, "samples", None) or []
    sample_rate = int(getattr(audio, "sample_rate", 24000) or 24000)
    if len(samples) == 0:
        return b"", sample_rate
    return _samples_to_pcm16(samples), sample_rate


def stream_local_tts(
    *,
    text: str,
    on_chunk: Any,
    model_id: str | None = None,
    voice_name: str | None = None,
    speed: float = 1.0,
    models_root: str | Path | None = None,
) -> int:
    """Stream CPU ONNX TTS chunks via ``OfflineTts.generate(..., callback=...)``."""
    cleaned = text.strip()
    if not cleaned:
        return 24000

    tts, spec = get_local_tts_engine(model_id=model_id, models_root=models_root)
    sid = _resolve_speaker_id(spec, voice_name)
    emitted_chunks = 0
    sample_rate = 44100 if spec.engine == "supertonic" else 24000

    def _cb(samples: Any, _progress: float) -> int:
        nonlocal emitted_chunks
        if samples is not None and len(samples) > 0:
            emitted_chunks += 1
            on_chunk(_samples_to_pcm16(samples), sample_rate)
        return 1

    audio = tts.generate(cleaned[:4000], sid=sid, speed=speed, callback=_cb)
    sample_rate = int(getattr(audio, "sample_rate", sample_rate) or sample_rate)
    if emitted_chunks == 0:
        samples = getattr(audio, "samples", None) or []
        if len(samples) > 0:
            on_chunk(_samples_to_pcm16(samples), sample_rate)
    return sample_rate
