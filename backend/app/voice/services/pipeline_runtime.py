"""Native LiveKit-Agents-inspired voice pipeline runtime for Aevora.

Provides:
- ``SentenceStreamChunker``: incremental sentence splitter (protects decimals,
  abbreviations, ellipses, and strips ``<think>...</think>`` reasoning blocks)
  so TTS synthesis starts on the first sentence while the LLM keeps streaming.
- ``AdaptiveEndpointing``: EMA-based dynamic end-of-turn delay tuning.
- ``NeuralVadSession``: Silero VAD via ``sherpa_onnx.VoiceActivityDetector`` with
  automatic RMS fallback when the VAD ONNX file is unavailable.
"""

from __future__ import annotations

import logging
import re
from array import array
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_MIN_SENTENCE_LEN = 20


def split_sentences(text: str, min_sentence_len: int = _MIN_SENTENCE_LEN) -> list[str]:
    """Split completed sentences while protecting decimals, acronyms, and abbreviations."""
    alphabets = r"([A-Za-z])"
    prefixes = r"(Mr|St|Mrs|Ms|Dr)[.]"
    suffixes = r"(Inc|Ltd|Jr|Sr|Co)"
    starters = (
        r"(Mr|Mrs|Ms|Dr|Prof|Capt|Cpt|Lt|He\s|She\s|It\s|They\s|Their\s|"
        r"Our\s|We\s|But\s|However\s|That\s|This\s|Wherever)"
    )
    acronyms = r"([A-Z][.][A-Z][.](?:[A-Z][.])?)"
    websites = r"[.](com|net|org|io|gov|edu|me)"
    digits = r"[0-9]"
    multiple_dots = r"\.{2,}"

    work = text.replace("\n", " ")
    work = re.sub(prefixes, r"\1<prd>", work)
    work = re.sub(websites, r"<prd>\1", work)
    work = re.sub(rf"(?<={digits})\.(?={digits})", "<prd>", work)
    work = re.sub(multiple_dots, lambda m: "<prd>" * len(m.group(0)), work)
    if "Ph.D" in work:
        work = work.replace("Ph.D.", "Ph<prd>D<prd>")
    work = re.sub(rf"\s{alphabets}[.] ", r" \1<prd> ", work)
    work = re.sub(f"{acronyms} {starters}", r"\1<stop> \2", work)
    work = re.sub(
        rf"{alphabets}[.]{alphabets}[.]{alphabets}[.]", r"\1<prd>\2<prd>\3<prd>", work
    )
    work = re.sub(rf"{alphabets}[.]{alphabets}[.]", r"\1<prd>\2<prd>", work)
    work = re.sub(rf" {suffixes}[.] {starters}", r" \1<stop> \2", work)
    work = re.sub(rf" {suffixes}[.]", r" \1<prd>", work)
    work = re.sub(rf" {alphabets}[.]", r" \1<prd>", work)

    work = re.sub(
        r"(?<![.!?。！？؟۔।॥])([.!?。！？؟۔।॥]+)([\"”])",
        r"\1\2<stop>",
        work,
    )
    work = re.sub(
        r"(?<![.!?。！？؟۔।॥])([.!?。！？؟۔।॥]+)(?![\"”.!?。！？؟۔।॥])",
        r"\1<stop>",
        work,
    )
    work = work.replace("<prd>", ".")

    parts = work.split("<stop>")
    merged: list[str] = []
    buff = ""
    for raw in parts:
        chunk = raw.strip()
        if not chunk:
            continue
        buff = f"{buff} {chunk}".strip() if buff else chunk
        if len(buff) >= min_sentence_len:
            merged.append(buff)
            buff = ""
    if buff:
        merged.append(buff)
    return merged


class SentenceStreamChunker:
    """Incremental LLM delta -> speakable sentence stream (filters ``<think>`` blocks)."""

    def __init__(self, min_sentence_len: int = _MIN_SENTENCE_LEN) -> None:
        self._min_sentence_len = min_sentence_len
        self._raw_buffer = ""
        self._in_think = False
        self._speak_buffer = ""

    def push(self, delta: str) -> list[str]:
        """Feed an LLM text delta and return any newly completed sentences."""
        _, sentences = self.push_with_visible(delta)
        return sentences

    def push_with_visible(self, delta: str) -> tuple[str, list[str]]:
        """Feed an LLM delta and return (raw_visible_markdown, completed_tts_sentences)."""
        if not delta:
            return "", []
        self._raw_buffer += delta
        visible = self._drain_visible()
        if not visible:
            return "", []
        self._speak_buffer += visible
        return visible, self._pop_completed_sentences()

    def flush(self) -> str | None:
        """Flush any remaining partial sentence at the end of the LLM stream."""
        rem = self._raw_buffer
        self._raw_buffer = ""
        if not self._in_think and rem:
            if "<think>" in rem:
                rem = rem.split("<think>", 1)[0]
            self._speak_buffer += rem
        leftover = self._speak_buffer.strip()
        self._speak_buffer = ""
        return leftover or None

    def _drain_visible(self) -> str:
        out: list[str] = []
        while self._raw_buffer:
            if self._in_think:
                end_idx = self._raw_buffer.find("</think>")
                if end_idx < 0:
                    # Retain tail in case '</think>' straddles chunk boundary.
                    self._raw_buffer = self._raw_buffer[-8:]
                    break
                self._raw_buffer = self._raw_buffer[end_idx + len("</think>") :]
                self._in_think = False
            else:
                start_idx = self._raw_buffer.find("<think>")
                if start_idx < 0:
                    # Retain partial '<think' prefix if present at the very end.
                    partial = self._raw_buffer.rfind("<")
                    if partial >= 0 and "<think>".startswith(
                        self._raw_buffer[partial:]
                    ):
                        out.append(self._raw_buffer[:partial])
                        self._raw_buffer = self._raw_buffer[partial:]
                    else:
                        out.append(self._raw_buffer)
                        self._raw_buffer = ""
                    break
                out.append(self._raw_buffer[:start_idx])
                self._raw_buffer = self._raw_buffer[start_idx + len("<think>") :]
                self._in_think = True
        return "".join(out)

    def _pop_completed_sentences(self) -> list[str]:
        # Only split once we see a boundary punctuation followed by whitespace/newline.
        sentences = split_sentences(
            self._speak_buffer, min_sentence_len=self._min_sentence_len
        )
        if len(sentences) <= 1:
            return []
        ready = sentences[:-1]
        self._speak_buffer = sentences[-1]
        return ready


PIPELINE_NARRATION_INSTRUCTION = (
    "\n\nDYNAMIC VOICE NARRATION & MULTI-STEP TIMELINE (Pipeline Mode):\n"
    "ALWAYS wrap your spoken words in <speak>...</speak> tags at the very start of your reply "
    "(never write labels like 'Quick spoken take:' outside <speak>). Put each Markdown table row on its own line.\n"
    "Adapt your depth and steps dynamically to the user's request:\n"
    "- Simple/brief queries (greetings, quick lookups): reply directly in 1-2 concise spoken sentences.\n"
    "- Deep, multi-part, research, or workspace tasks: work in a dynamic multi-step interleaved flow:\n"
    "  1. Before running tools when research will take a moment, you may emit a brief "
    "<speak>...</speak> cue (e.g. 'Give me a moment to gather the details.') alongside your tool call.\n"
    "  2. Whenever presenting rich findings, tables, lists, code, or reports, output "
    "<speak>...</speak> with a natural 2-4 sentence spoken narration summarizing the key takeaways "
    "(no Markdown, no URLs, no reading tables verbatim; mention details are on screen), followed by "
    "the complete, richly formatted Markdown for the screen.\n"
    "  3. If the answer benefits from follow-up verification, deeper current research, saving a large "
    "guide to the user's workspace (aevora_save_file), or pulling helpful books/links (web_search), "
    "proactively run those next steps, narrate briefly with <speak>...</speak>, and append the "
    "structured Markdown results."
)


class DualOutputStreamChunker:
    """Split LLM stream into <speak>...</speak> narration (for TTS + grayed UI) and raw Markdown."""

    def __init__(self, min_sentence_len: int = _MIN_SENTENCE_LEN) -> None:
        self._min_sentence_len = min_sentence_len
        self._raw_buffer = ""
        self._in_think = False
        self._tag_buffer = ""
        self._in_speak = False
        self.saw_speak_tag = False
        self._speak_sentence_buf = ""
        self._fallback_display_buf = ""

    def push(self, delta: str) -> tuple[str, str, list[str]]:
        """Feed LLM delta -> (narration_delta, display_markdown_delta, tts_sentences)."""
        if not delta:
            return "", "", []
        self._raw_buffer += delta
        visible = self._drain_visible_no_think()
        if not visible:
            return "", "", []
        return self._route_speak_and_display(visible)

    def flush(self) -> tuple[str, str, list[str]]:
        """Flush remaining buffered narration, display text, and TTS sentences."""
        rem_no_think = ""
        if not self._in_think and self._raw_buffer:
            rem_no_think = self._raw_buffer.split("<think>", 1)[0]
        self._raw_buffer = ""
        narration_delta, display_delta, tts_sentences = (
            self._route_speak_and_display(rem_no_think)
            if rem_no_think
            else ("", "", [])
        )
        if self._tag_buffer:
            if self._in_speak:
                narration_delta += self._tag_buffer
                self._speak_sentence_buf += self._tag_buffer
            else:
                display_delta += self._tag_buffer
                self._fallback_display_buf += self._tag_buffer
            self._tag_buffer = ""

        if self.saw_speak_tag:
            leftover = self._speak_sentence_buf.strip()
            self._speak_sentence_buf = ""
            if leftover:
                tts_sentences.append(leftover)
            return narration_delta, display_delta, tts_sentences

        # Fallback when the model did not emit <speak>...</speak>
        fallback_text = self._fallback_display_buf.strip()
        self._fallback_display_buf = ""
        if not fallback_text:
            return narration_delta, display_delta, []
        cleaned_prose = clean_text_for_tts(fallback_text)
        if not cleaned_prose:
            return narration_delta, display_delta, []
        prose_sentences = split_sentences(
            cleaned_prose, min_sentence_len=self._min_sentence_len
        )
        has_rich_structure = any(
            marker in fallback_text
            for marker in ("\n|", "```", "\n# ", "\n## ", "\n> [!")
        )
        if has_rich_structure or len(prose_sentences) > 3:
            summary_parts = prose_sentences[:2]
            summary = " ".join(summary_parts).strip()
            if summary and not summary.endswith((".", "!", "?")):
                summary += "."
            if has_rich_structure:
                summary = f"{summary} I've put the full details on your screen.".strip()
            return narration_delta, display_delta, [summary]
        return narration_delta, display_delta, prose_sentences

    def reset_round(self) -> None:
        """Reset per-round state between multi-step LLM/tool rounds."""
        self._raw_buffer = ""
        self._in_think = False
        self._tag_buffer = ""
        self._in_speak = False
        self.saw_speak_tag = False
        self._speak_sentence_buf = ""
        self._fallback_display_buf = ""

    def _drain_visible_no_think(self) -> str:
        out: list[str] = []
        while self._raw_buffer:
            if self._in_think:
                end_idx = self._raw_buffer.find("</think>")
                if end_idx < 0:
                    self._raw_buffer = self._raw_buffer[-8:]
                    break
                self._raw_buffer = self._raw_buffer[end_idx + len("</think>") :]
                self._in_think = False
            else:
                start_idx = self._raw_buffer.find("<think>")
                if start_idx < 0:
                    partial = self._raw_buffer.rfind("<")
                    if partial >= 0 and "<think>".startswith(
                        self._raw_buffer[partial:]
                    ):
                        out.append(self._raw_buffer[:partial])
                        self._raw_buffer = self._raw_buffer[partial:]
                    else:
                        out.append(self._raw_buffer)
                        self._raw_buffer = ""
                    break
                out.append(self._raw_buffer[:start_idx])
                self._raw_buffer = self._raw_buffer[start_idx + len("<think>") :]
                self._in_think = True
        return "".join(out)

    def _route_speak_and_display(self, text: str) -> tuple[str, str, list[str]]:
        self._tag_buffer += text
        narration_parts: list[str] = []
        display_parts: list[str] = []
        tts_sentences: list[str] = []

        while self._tag_buffer:
            if self._in_speak:
                end_idx = self._tag_buffer.find("</speak>")
                if end_idx < 0:
                    partial = self._tag_buffer.rfind("<")
                    if partial >= 0 and "</speak>".startswith(
                        self._tag_buffer[partial:]
                    ):
                        chunk = self._tag_buffer[:partial]
                        self._tag_buffer = self._tag_buffer[partial:]
                    else:
                        chunk = self._tag_buffer
                        self._tag_buffer = ""
                    if chunk:
                        narration_parts.append(chunk)
                        self._speak_sentence_buf += chunk
                        tts_sentences.extend(self._pop_speak_sentences())
                    break
                chunk = self._tag_buffer[:end_idx]
                if chunk:
                    narration_parts.append(chunk)
                    self._speak_sentence_buf += chunk
                    tts_sentences.extend(self._pop_speak_sentences())
                self._tag_buffer = self._tag_buffer[end_idx + len("</speak>") :].lstrip(
                    "\r\n"
                )
                self._in_speak = False
            else:
                start_idx = self._tag_buffer.find("<speak>")
                if start_idx < 0:
                    partial = self._tag_buffer.rfind("<")
                    if partial >= 0 and "<speak>".startswith(
                        self._tag_buffer[partial:]
                    ):
                        chunk = self._tag_buffer[:partial]
                        self._tag_buffer = self._tag_buffer[partial:]
                    else:
                        chunk = self._tag_buffer
                        self._tag_buffer = ""
                    if chunk:
                        display_parts.append(chunk)
                        if not self.saw_speak_tag:
                            self._fallback_display_buf += chunk
                    break
                before = self._tag_buffer[:start_idx]
                if before:
                    display_parts.append(before)
                    if not self.saw_speak_tag:
                        self._fallback_display_buf += before
                self._tag_buffer = self._tag_buffer[start_idx + len("<speak>") :]
                self._in_speak = True
                self.saw_speak_tag = True

        return "".join(narration_parts), "".join(display_parts), tts_sentences

    def _pop_speak_sentences(self) -> list[str]:
        sentences = split_sentences(
            self._speak_sentence_buf, min_sentence_len=self._min_sentence_len
        )
        if len(sentences) <= 1:
            return []
        ready = sentences[:-1]
        self._speak_sentence_buf = sentences[-1]
        return ready


class AdaptiveEndpointing:
    """EMA-based dynamic end-of-turn silence delay (adapted from LiveKit DynamicEndpointing)."""

    def __init__(
        self, min_delay: float = 0.40, max_delay: float = 1.15, alpha: float = 0.85
    ) -> None:
        self._min_delay = min_delay
        self._max_delay = max_delay
        self._alpha = alpha
        self._ema_delay = min_delay
        self._last_ended_at: float | None = None

    def on_speech_start(self, now: float) -> None:
        if self._last_ended_at is not None:
            pause = max(0.0, now - self._last_ended_at)
            if 0.05 <= pause <= self._max_delay:
                self._ema_delay = (
                    self._alpha * self._ema_delay + (1.0 - self._alpha) * pause
                )
        self._last_ended_at = None

    def on_speech_end(self, now: float) -> None:
        self._last_ended_at = now

    def current_delay(self, partial_text: str = "") -> float:
        base = max(self._min_delay, min(self._max_delay, self._ema_delay))
        stripped = partial_text.strip()
        if stripped and stripped[-1] in ".?!":
            return max(0.32, base * 0.8)
        lowered = stripped.lower()
        if any(
            lowered.endswith(w) for w in (" and", " or", " but", " so", " und", " oder")
        ):
            return min(self._max_delay, base + 0.35)
        return base


def _pcm16_rms(pcm_bytes: bytes) -> float:
    if len(pcm_bytes) < 2:
        return 0.0
    samples = array("h")
    samples.frombytes(pcm_bytes[: len(pcm_bytes) - (len(pcm_bytes) % 2)])
    if not samples:
        return 0.0
    total = sum(s * s for s in samples)
    return float((total / len(samples)) ** 0.5)


def _pcm16_to_float32_list(pcm_bytes: bytes) -> list[float]:
    if len(pcm_bytes) < 2:
        return []
    samples = array("h")
    samples.frombytes(pcm_bytes[: len(pcm_bytes) - (len(pcm_bytes) % 2)])
    return [s / 32768.0 for s in samples]


def _float32_to_pcm16_bytes(samples: Any) -> bytes:
    arr = array(
        "h", (max(-32768, min(32767, int(float(s) * 32767.0))) for s in samples)
    )
    return arr.tobytes()


def resolve_silero_vad_path(models_root: str | Path | None = None) -> Path | None:
    root = Path(models_root or get_settings().local_models_root)
    for candidate in (
        root / "vad" / "silero_vad.int8.onnx",
        root / "vad" / "silero_vad.onnx",
    ):
        if candidate.is_file():
            return candidate
    return None


_INCOMPLETE_TRAILING_WORDS = frozenset(
    {
        "and",
        "or",
        "but",
        "so",
        "because",
        "if",
        "whether",
        "when",
        "where",
        "while",
        "although",
        "though",
        "until",
        "since",
        "unless",
        "that",
        "which",
        "who",
        "whom",
        "whose",
        "to",
        "for",
        "of",
        "in",
        "on",
        "at",
        "by",
        "from",
        "into",
        "about",
        "with",
        "without",
        "the",
        "a",
        "an",
        "my",
        "your",
        "our",
        "their",
        "is",
        "are",
        "was",
        "were",
        "will",
        "would",
        "can",
        "could",
        "should",
        "have",
        "has",
        "had",
        "im",
        "i'm",
        "let's",
        "und",
        "oder",
        "aber",
        "weil",
        "dass",
        "wenn",
        "mit",
        "zu",
        "für",
        "der",
        "die",
        "das",
    }
)
_COMPLETE_SHORT_REPLIES = frozenset(
    {
        "yes",
        "no",
        "yeah",
        "yep",
        "nope",
        "ok",
        "okay",
        "sure",
        "thanks",
        "stop",
        "hello",
        "hi",
    }
)


@dataclass(slots=True)
class SmartTurnDecision:
    """End-of-turn prediction combining linguistic completeness and acoustic tail decay."""

    probability: float
    is_complete: bool
    wait_seconds: float
    reason: str


def _score_acoustic_tail(pcm_tail: bytes) -> tuple[float, str]:
    """Return (delta, reason) from trailing PCM16 energy decay (falling energy = likely done)."""
    if len(pcm_tail) < 3_840:  # < 120ms at 16kHz mono PCM16
        return 0.0, ""
    tail_bytes = pcm_tail[-3_840:]
    prev_bytes = (
        pcm_tail[-11_520:-3_840] if len(pcm_tail) >= 11_520 else pcm_tail[:-3_840]
    )
    if len(prev_bytes) < 1_920:
        return 0.0, ""
    tail_rms = _pcm16_rms(tail_bytes)
    prev_rms = max(1.0, _pcm16_rms(prev_bytes))
    ratio = tail_rms / prev_rms
    if ratio < 0.55:
        return 0.14, "falling_energy"
    if ratio > 0.90 and tail_rms >= 280.0:
        return -0.16, "sustained_energy"
    return 0.0, ""


def predict_end_of_turn(
    partial_text: str,
    *,
    pcm_tail: bytes = b"",
    pause_ms: int = 650,
) -> SmartTurnDecision:
    """Predict whether the user has finished their turn and compute adaptive wait time."""
    scale = max(0.35, min(2.8, pause_ms / 650.0))
    stripped = partial_text.strip()
    if not stripped:
        return SmartTurnDecision(
            probability=0.50,
            is_complete=False,
            wait_seconds=round(0.45 * scale, 3),
            reason="empty",
        )

    score = 0.50
    reason = "neutral_clause"
    if stripped.endswith(("...", "…", ",", ";", ":", "-", "—")):
        score -= 0.35
        reason = "continuation_punct"
    elif stripped[-1] in ".?!。？！":
        score += 0.40
        reason = "terminal_punct"
    else:
        tokens = re.findall(r"[A-Za-zÀ-ÿ0-9']+", stripped.lower())
        last_word = tokens[-1] if tokens else ""
        if last_word in _INCOMPLETE_TRAILING_WORDS:
            score -= 0.32
            reason = f"trailing_{last_word}"
        elif len(tokens) == 1 and last_word in _COMPLETE_SHORT_REPLIES:
            score += 0.34
            reason = "short_reply"
        elif len(tokens) >= 5:
            score += 0.14
            reason = "multi_word_clause"

    acoustic_delta, acoustic_reason = _score_acoustic_tail(pcm_tail)
    score = max(0.05, min(0.98, score + acoustic_delta))
    if acoustic_reason:
        reason = f"{reason}+{acoustic_reason}"

    if score >= 0.78:
        wait_s = round(0.20 * scale, 3)
        is_complete = True
    elif score >= 0.42:
        wait_s = round(0.45 * scale, 3)
        is_complete = False
    else:
        wait_s = round(0.95 * scale, 3)
        is_complete = False

    return SmartTurnDecision(
        probability=round(score, 2),
        is_complete=is_complete,
        wait_seconds=wait_s,
        reason=reason,
    )


def turn_grace_delay(partial_text: str, *, pause_ms: int = 650) -> float:
    """Return how long (seconds) to wait for continuation after an utterance boundary."""
    return predict_end_of_turn(partial_text, pause_ms=pause_ms).wait_seconds


_BARGE_IN_PROFILES: dict[str, tuple[float, int, float]] = {
    "high": (650.0, 2, 0.55),
    "balanced": (850.0, 2, 0.60),
    "low": (1100.0, 3, 0.70),
}
_BARGE_IN_MIN_RMS_FLOOR = 400.0


class PcmNoiseSuppressor:
    """Lightweight server-side high-pass (85 Hz) + adaptive noise-floor suppressor for 16 kHz PCM16."""

    def __init__(
        self, *, hp_alpha: float = 0.967, initial_floor_rms: float = 95.0
    ) -> None:
        self._hp_alpha = hp_alpha
        self._prev_x = 0.0
        self._prev_y = 0.0
        self._noise_floor_rms = initial_floor_rms

    def process(self, pcm_bytes: bytes) -> bytes:
        if len(pcm_bytes) < 2:
            return pcm_bytes
        usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
        samples = array("h")
        samples.frombytes(pcm_bytes[:usable])
        if not samples:
            return pcm_bytes

        # 1. 1st-order DC/hum high-pass filter (~85 Hz @ 16 kHz)
        alpha = self._hp_alpha
        prev_x = self._prev_x
        prev_y = self._prev_y
        filtered: list[float] = []
        sq_sum = 0.0
        for s in samples:
            x = float(s)
            y = alpha * (prev_y + x - prev_x)
            prev_x = x
            prev_y = y
            filtered.append(y)
            sq_sum += y * y
        self._prev_x = prev_x
        self._prev_y = prev_y

        rms = (sq_sum / len(filtered)) ** 0.5
        # Track stationary background floor slowly when energy is low
        if rms < self._noise_floor_rms * 1.8:
            self._noise_floor_rms = 0.92 * self._noise_floor_rms + 0.08 * rms
            self._noise_floor_rms = max(40.0, min(350.0, self._noise_floor_rms))

        # 2. Smooth soft-gate attenuation for sub-floor stationary noise
        gate_thresh = self._noise_floor_rms * 1.35
        gain = (
            1.0
            if rms >= gate_thresh
            else max(0.25, (rms / max(1.0, gate_thresh)) ** 1.5)
        )
        out = array(
            "h",
            (max(-32768, min(32767, int(v * gain))) for v in filtered),
        )
        return out.tobytes()


class TurnCompletionClassifier:
    """Acoustic + semantic turn-completion classifier (inspired by Pipecat Smart-Turn)."""

    _HESITATION_WORDS = frozenset(
        {"um", "uh", "uhh", "umm", "hmm", "er", "ah", "like", "wait"}
    )

    @classmethod
    def score_completeness(cls, partial_text: str) -> float:
        """Return 0.0..1.0 estimate that the user finished their thought."""
        stripped = (partial_text or "").strip()
        if not stripped:
            return 0.55
        if stripped[-1] in ".?!":
            return 0.95
        if stripped.count('"') % 2 == 1 or stripped.count("(") > stripped.count(")"):
            return 0.15
        words = stripped.lower().rstrip(",;:").split()
        if not words:
            return 0.55
        last_word = words[-1]
        if (
            last_word in cls._HESITATION_WORDS
            or last_word in _INCOMPLETE_TRAILING_WORDS
        ):
            return 0.15
        if len(words) <= 2:
            return 0.45
        return 0.72

    @classmethod
    def recommended_delay(
        cls, endpointing: AdaptiveEndpointing, partial_text: str = ""
    ) -> float:
        base = endpointing.current_delay(partial_text)
        score = cls.score_completeness(partial_text)
        if score <= 0.25:
            return min(endpointing._max_delay + 0.35, max(base, 1.15))
        if score >= 0.9:
            return max(0.28, base * 0.85)
        return base


class NeuralVadSession:
    """Silero VAD via ``sherpa_onnx.VoiceActivityDetector`` with adaptive RMS fallback."""

    def __init__(
        self,
        models_root: str | Path | None = None,
        *,
        silence_ms: int = 650,
        barge_in_sensitivity: str = "balanced",
    ) -> None:
        self._vad: Any | None = None
        self._window_size = 512
        self._float_buf: list[float] = []
        min_silence_s = max(0.25, min(1.8, silence_ms / 1000.0))
        self._endpointing = AdaptiveEndpointing(
            min_delay=max(0.25, round(min_silence_s * 0.7, 3)),
            max_delay=max(1.1, round(min_silence_s + 0.5, 3)),
        )
        rms_thresh, min_frames, silero_thresh = _BARGE_IN_PROFILES.get(
            (barge_in_sensitivity or "balanced").strip().lower(),
            _BARGE_IN_PROFILES["balanced"],
        )
        self._barge_in_rms = rms_thresh
        self._barge_in_min_frames = min_frames
        self._barge_in_streak = 0
        self._barge_in_preroll: deque[bytes] = deque(maxlen=4)
        self._barge_float_buf: list[float] = []
        self._barge_detection_active = False

        # Fallback RMS state
        self._rms_active = False
        self._rms_buf = bytearray()
        self._rms_preroll: deque[bytes] = deque(maxlen=4)
        self._rms_last_speech = 0.0
        self._noise_suppressor = PcmNoiseSuppressor()

        vad_path = resolve_silero_vad_path(models_root)
        if vad_path is not None:
            try:
                import sherpa_onnx

                cfg = sherpa_onnx.VadModelConfig(
                    silero_vad=sherpa_onnx.SileroVadModelConfig(
                        model=str(vad_path),
                        threshold=silero_thresh,
                        min_silence_duration=min_silence_s,
                        min_speech_duration=0.18,
                        window_size=512,
                        max_speech_duration=20.0,
                    ),
                    sample_rate=16000,
                    num_threads=1,
                    provider="cpu",
                    debug=False,
                )
                self._vad = sherpa_onnx.VoiceActivityDetector(
                    cfg, buffer_size_in_seconds=30
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Silero VAD init failed, using RMS fallback: %s", exc)
                self._vad = None

    @property
    def using_silero(self) -> bool:
        return self._vad is not None

    def accept_pcm16(self, pcm_bytes: bytes, *, now: float) -> list[bytes]:
        """Feed 16 kHz mono PCM16 bytes and return completed speech segments."""
        cleaned_pcm = self._noise_suppressor.process(pcm_bytes)
        if self._vad is not None:
            self._float_buf.extend(_pcm16_to_float32_list(cleaned_pcm))
            while len(self._float_buf) >= self._window_size:
                chunk = self._float_buf[: self._window_size]
                del self._float_buf[: self._window_size]
                self._vad.accept_waveform(chunk)

            segments: list[bytes] = []
            while not self._vad.empty():
                seg = self._vad.front
                samples = getattr(seg, "samples", None) or []
                pcm = _float32_to_pcm16_bytes(samples)
                self._vad.pop()
                if len(pcm) >= 6_400:
                    segments.append(pcm)
            return segments

        # RMS fallback
        rms = _pcm16_rms(cleaned_pcm)
        if rms >= 160.0:
            if not self._rms_active:
                self._endpointing.on_speech_start(now)
                for pre in self._rms_preroll:
                    self._rms_buf.extend(pre)
                self._rms_preroll.clear()
            self._rms_active = True
            self._rms_last_speech = now
        elif not self._rms_active:
            self._rms_preroll.append(cleaned_pcm)
        else:
            self._endpointing.on_speech_end(now)

        if self._rms_active:
            self._rms_buf.extend(cleaned_pcm)
            if len(self._rms_buf) >= 384_000:
                out = bytes(self._rms_buf)
                self._rms_buf.clear()
                self._rms_active = False
                return [out]
        return []

    def flush_if_silent(self, *, now: float, partial_text: str = "") -> bytes | None:
        if self._vad is not None:
            return None
        delay = TurnCompletionClassifier.recommended_delay(
            self._endpointing, partial_text
        )
        if (
            self._rms_active
            and self._rms_buf
            and (now - self._rms_last_speech) >= delay
        ):
            out = bytes(self._rms_buf)
            self._rms_buf.clear()
            self._rms_active = False
            if len(out) >= 6_400:
                return out
        return None

    def is_speech_detected(self, pcm_bytes: bytes) -> bool:
        """Feed the current playback-time audio to VAD and confirm sustained barge-in speech."""
        self._barge_detection_active = True
        self._barge_in_preroll.append(bytes(pcm_bytes))
        rms = _pcm16_rms(pcm_bytes)
        rms_hit = rms >= self._barge_in_rms
        neural_hit = False
        if self._vad is not None:
            self._barge_float_buf.extend(_pcm16_to_float32_list(pcm_bytes))
            while len(self._barge_float_buf) >= self._window_size:
                chunk = self._barge_float_buf[: self._window_size]
                del self._barge_float_buf[: self._window_size]
                self._vad.accept_waveform(chunk)
            neural_hit = (
                bool(self._vad.is_speech_detected()) and rms >= _BARGE_IN_MIN_RMS_FLOOR
            )
            while not self._vad.empty():
                self._vad.pop()

        raw_hit = neural_hit or rms_hit
        if raw_hit:
            self._barge_in_streak += 1
            return self._barge_in_streak >= self._barge_in_min_frames
        self._barge_in_streak = 0
        return False

    @property
    def barge_detection_active(self) -> bool:
        return self._barge_detection_active

    def take_barge_in_audio(self) -> bytes:
        """Return recent frames including speech onset, then reset playback VAD state."""
        audio = b"".join(self._barge_in_preroll)
        self.reset_barge_in_detection()
        return audio

    def reset_barge_in_detection(self) -> None:
        """Clear VAD state accumulated while normal endpointing was paused."""
        if not self._barge_detection_active:
            return
        if self._vad is not None:
            self._vad.reset()
        self._float_buf.clear()
        self._barge_float_buf.clear()
        self._barge_in_preroll.clear()
        self._barge_in_streak = 0
        self._barge_detection_active = False


def normalize_transcript_key(text: str) -> str:
    """Normalize whitespace & punctuation for preemptive transcript matching."""
    return re.sub(r"[^\w\s]", "", text.lower()).strip()


_KNOWN_STT_HALLUCINATIONS = frozenset(
    {
        "thank you for watching",
        "thanks for watching",
        "thank you for listening",
        "thanks for listening",
        "please subscribe",
        "subtitles by",
        "amaraorg",
        "you",
    }
)


_STT_SOUND_TAG_RE = re.compile(
    r"(?:\[[^\]]{1,32}\]|\([^)]{1,32}\)|\*[A-Za-z\s]{1,24}\*)"
)


def sanitize_stt_transcript(text: str) -> str:
    """Reject punctuation-only, sound-tag, or known pure-hallucination STT outputs."""
    cleaned = _STT_SOUND_TAG_RE.sub(" ", text or "")
    cleaned = re.sub(r"^[\s\-–—•·.,!?]+", "", cleaned).strip()
    if not cleaned:
        return ""
    if not any(ch.isalnum() for ch in cleaned):
        return ""
    norm = normalize_transcript_key(cleaned)
    if not norm or norm in _KNOWN_STT_HALLUCINATIONS:
        return ""
    return cleaned


def is_whisper_silence_hallucination(payload: dict[str, Any]) -> bool:
    """Return True when Whisper verbose_json metadata indicates silence/noise hallucination."""
    segments = payload.get("segments")
    if not isinstance(segments, list) or not segments:
        return False
    non_empty = [
        seg
        for seg in segments
        if isinstance(seg, dict) and str(seg.get("text") or "").strip()
    ]
    if not non_empty:
        return True
    for seg in non_empty:
        no_speech = seg.get("no_speech_prob")
        avg_logprob = seg.get("avg_logprob")
        compression = seg.get("compression_ratio")
        high_no_speech = isinstance(no_speech, int | float) and float(no_speech) >= 0.60
        very_low_conf = (
            isinstance(avg_logprob, int | float) and float(avg_logprob) <= -1.0
        )
        repetitive = isinstance(compression, int | float) and float(compression) >= 2.4
        if not (high_no_speech or very_low_conf or repetitive):
            return False
    return True


_WAKE_WORD_PHRASES: tuple[str, ...] = (
    "hey aevora",
    "hi aevora",
    "hello aevora",
    "ok aevora",
    "okay aevora",
    "yo aevora",
    "aevora",
    "hey avora",
    "hi avora",
    "ok avora",
    "okay avora",
    "avora",
    "hey evora",
    "hi evora",
    "evora",
    "hey ayvora",
    "ayvora",
    "hey aivora",
    "aivora",
    "ai vora",
    "a vora",
    "hey avera",
    "avera",
    "hey evera",
    "evera",
)


def matches_aevora_wake_word(
    transcript: str, custom_names: list[str] | None = None
) -> tuple[bool, str]:
    """Return (matched, trailing_command) when transcript addresses Aevora."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (transcript or "").lower())
    normalized = re.sub(r"\s+", " ", cleaned).strip()
    if not normalized:
        return False, ""
    phrases = list(_WAKE_WORD_PHRASES)
    for raw_name in custom_names or []:
        name = re.sub(
            r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", raw_name.lower())
        ).strip()
        if len(name) >= 2:
            phrases.extend(
                [f"hey {name}", f"hi {name}", f"ok {name}", f"okay {name}", name]
            )
    phrases = sorted(set(phrases), key=len, reverse=True)
    for phrase in phrases:
        if normalized == phrase:
            return True, ""
        if normalized.startswith(f"{phrase} "):
            return True, normalized[len(phrase) :].strip()
        marker = f" {phrase} "
        idx = normalized.find(marker)
        if idx >= 0:
            return True, normalized[idx + len(marker) :].strip()
    return False, ""


def is_self_echo_transcript(
    user_text: str,
    last_assistant_text: str,
    *,
    elapsed_s: float,
    window_s: float = 4.0,
) -> bool:
    """Return True when a recent transcript matches Aevora's own just-spoken TTS output."""
    if elapsed_s > window_s:
        return False
    norm_user = normalize_transcript_key(user_text)
    norm_assistant = normalize_transcript_key(last_assistant_text)
    if not norm_user or not norm_assistant:
        return False
    words = norm_user.split()
    if len(words) == 1:
        return norm_user == norm_assistant
    return norm_user in norm_assistant


def has_sufficient_speech_energy(pcm_bytes: bytes, *, min_rms: float = 160.0) -> bool:
    """Return True when PCM16 audio has enough energy to represent real speech."""
    return _pcm16_rms(pcm_bytes) >= min_rms


def clean_text_for_tts(text: str) -> str:
    """Strip Markdown/reasoning syntax so TTS engines speak natural prose."""
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"(?m)^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{0,}:?\s*$", " ", cleaned)
    cleaned = re.sub(r"(?:\|\s*:?-{3,}:?\s*)+\|?", " ", cleaned)
    cleaned = re.sub(r"\s*\|\s*", ", ", cleaned)
    cleaned = re.sub(r"(?m)^\s{0,3}(?:#{1,6}|>)\s*", "", cleaned)
    cleaned = re.sub(
        r"\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION|DETAILS|COLLAPSE)\]\s*", "", cleaned
    )
    cleaned = re.sub(r"(?m)^\s*(?:[-*+]|\d+\.)\s+", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*[-*_]{3,}\s*$", "", cleaned)
    cleaned = re.sub(r"(\*\*|__|~~)(.*?)\1", r"\2", cleaned)
    cleaned = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    result = re.sub(r"\s+", " ", cleaned).strip()
    if not any(ch.isalnum() for ch in result):
        return ""
    return result


def split_tts_chunks(text: str, *, max_chars: int = 180) -> list[str]:
    """Split text into <= max_chars chunks at clause/word boundaries for bounded TTS APIs."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]
    chunks: list[str] = []
    remaining = cleaned
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        split_at = -1
        for sep in (". ", "? ", "! ", "; ", ", ", " "):
            idx = window.rfind(sep)
            if idx >= max_chars // 3:
                split_at = idx + len(sep.rstrip())
                break
        if split_at <= 0:
            split_at = max_chars
        part = remaining[:split_at].strip()
        if part:
            chunks.append(part)
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def merge_tool_call_deltas(
    accumulated: dict[int, dict[str, str]],
    deltas: list[dict[str, Any]],
) -> None:
    """Accumulate streamed OpenAI-style tool_calls_delta chunks in-place."""
    for entry in deltas:
        idx = int(entry.get("index", 0) or 0)
        slot = accumulated.setdefault(idx, {"id": "", "name": "", "arguments": ""})
        if isinstance(entry.get("id"), str) and entry["id"]:
            slot["id"] = entry["id"]
        fn = entry.get("function")
        if isinstance(fn, dict):
            if isinstance(fn.get("name"), str) and fn["name"]:
                slot["name"] += fn["name"]
            if isinstance(fn.get("arguments"), str) and fn["arguments"]:
                slot["arguments"] += fn["arguments"]
        elif isinstance(entry.get("name"), str) and entry["name"]:
            slot["name"] += entry["name"]
            if isinstance(entry.get("arguments"), str) and entry["arguments"]:
                slot["arguments"] += entry["arguments"]
