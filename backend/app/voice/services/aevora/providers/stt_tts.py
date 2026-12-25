"""Pipeline STT transcription, TTS synthesis, and hosted streaming helpers for Aevora."""

from __future__ import annotations

import asyncio
import base64
import uuid
from typing import Any

import httpx

from app.deepspace.services.voice.stt_service import transcribe_local_offline_stt
from app.deepspace.services.voice.tts_service import synthesize_local_tts
from app.providers.services.adapters.voice_api_provider import (
    CARTESIA_API_VERSION,
    VOICE_PROVIDER_DEFAULT_URLS,
)
from app.voice.services.aevora.core.constants import (
    DEFAULT_CARTESIA_VOICE_ID,
    DEFAULT_DEEPGRAM_VOICE_MODEL,
    DEFAULT_ELEVENLABS_VOICE_ID,
    DEFAULT_GROQ_TTS_MODEL,
)
from app.voice.services.aevora.transport.audio_utils import (
    _parse_pcm_sample_rate,
    _pcm16_to_wav,
    _wav_bytes_to_pcm16,
)
from app.voice.services.pipeline_runtime import (
    is_whisper_silence_hallucination,
    sanitize_stt_transcript,
    split_tts_chunks,
)


async def _transcribe_pipeline_audio(
    *,
    provider_type: str,
    api_key: str | None,
    base_url: str,
    stt_model: str | None,
    audio_pcm: bytes,
) -> str:
    """Transcribe 16kHz PCM16 audio using the selected STT provider."""
    if provider_type == "local_stt":
        raw_text = await asyncio.to_thread(
            transcribe_local_offline_stt,
            audio_pcm=audio_pcm,
            model_id=stt_model,
        )
        return sanitize_stt_transcript(raw_text)
    wav_payload = _pcm16_to_wav(audio_pcm, sample_rate=16000)
    async with httpx.AsyncClient(timeout=30.0) as client:
        if provider_type == "cartesia":
            base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["cartesia"]).rstrip("/")
            resp = await client.post(
                f"{base}/stt",
                headers={
                    "Authorization": f"Bearer {api_key or ''}",
                    "Cartesia-Version": CARTESIA_API_VERSION,
                },
                files={"file": ("speech.wav", wav_payload, "audio/wav")},
                data={"model": stt_model or "ink-whisper"},
            )
            if int(getattr(resp, "status_code", 200) or 200) >= 400:
                raise RuntimeError(
                    f"Cartesia STT ({stt_model or 'ink-whisper'}) failed ({resp.status_code}): {resp.text[:200]}"
                )
            resp.raise_for_status()
            return sanitize_stt_transcript(str((resp.json() or {}).get("text") or ""))

        if provider_type == "deepgram":
            base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["deepgram"]).rstrip("/")
            listen_url = f"{base}/listen" if base.endswith("/v1") else f"{base}/v1/listen"
            resp = await client.post(
                listen_url,
                params={"model": stt_model or "nova-3", "smart_format": "true"},
                headers={
                    "Authorization": f"Token {api_key or ''}",
                    "Content-Type": "audio/wav",
                },
                content=wav_payload,
            )
            resp.raise_for_status()
            channels = ((resp.json() or {}).get("results") or {}).get("channels") or []
            alts = (channels[0] or {}).get("alternatives") or [] if channels else []
            return (
                sanitize_stt_transcript(str((alts[0] or {}).get("transcript") or ""))
                if alts
                else ""
            )

        if provider_type == "elevenlabs":
            base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["elevenlabs"]).rstrip("/")
            stt_url = (
                f"{base}/speech-to-text" if base.endswith("/v1") else f"{base}/v1/speech-to-text"
            )
            resp = await client.post(
                stt_url,
                headers={"xi-api-key": api_key or ""},
                files={"file": ("speech.wav", wav_payload, "audio/wav")},
                data={"model_id": stt_model or "scribe_v1"},
            )
            resp.raise_for_status()
            return sanitize_stt_transcript(str((resp.json() or {}).get("text") or ""))

        # OpenAI-compatible STT: groq, openai, openai_live, lmstudio, ollama
        default_base = (
            "https://api.groq.com/openai/v1"
            if provider_type == "groq"
            else "https://api.openai.com/v1"
        )
        base = (base_url or default_base).rstrip("/")
        if not base.endswith("/v1"):
            base = f"{base}/openai/v1" if provider_type == "groq" else f"{base}/v1"
        default_model = "whisper-large-v3-turbo" if provider_type == "groq" else "whisper-1"
        headers: dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        resp = await client.post(
            f"{base}/audio/transcriptions",
            headers=headers,
            files={"file": ("speech.wav", wav_payload, "audio/wav")},
            data={"model": stt_model or default_model, "response_format": "verbose_json"},
        )
        resp.raise_for_status()
        payload = resp.json() or {}
        if isinstance(payload, dict) and is_whisper_silence_hallucination(payload):
            return ""
        return sanitize_stt_transcript(
            str((payload if isinstance(payload, dict) else {}).get("text") or "")
        )


async def _synthesize_pipeline_audio(
    *,
    provider_type: str,
    api_key: str | None,
    base_url: str,
    tts_model: str | None,
    voice_name: str | None,
    metadata: dict[str, Any],
    text: str,
) -> tuple[bytes, int]:
    """Synthesize reply text into raw PCM16 audio + sample_rate."""
    if provider_type == "local_tts":
        return await asyncio.to_thread(
            synthesize_local_tts,
            text=text,
            model_id=tts_model,
            voice_name=voice_name,
        )
    async with httpx.AsyncClient(timeout=45.0) as client:
        if provider_type == "cartesia":
            base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["cartesia"]).rstrip("/")
            candidate_voice = str(voice_name or "").strip()
            try:
                if candidate_voice:
                    uuid.UUID(candidate_voice)
                else:
                    candidate_voice = ""
            except ValueError:
                candidate_voice = ""
            cartesia_voice_id = (
                candidate_voice
                or str(metadata.get("default_voice_id") or "").strip()
                or DEFAULT_CARTESIA_VOICE_ID
            )
            resp = await client.post(
                f"{base}/tts/bytes",
                headers={
                    "Authorization": f"Bearer {api_key or ''}",
                    "Cartesia-Version": CARTESIA_API_VERSION,
                    "Content-Type": "application/json",
                },
                json={
                    "model_id": tts_model or "sonic-3",
                    "transcript": text[:4000],
                    "voice": {"mode": "id", "id": cartesia_voice_id},
                    "output_format": {
                        "container": "wav",
                        "encoding": "pcm_s16le",
                        "sample_rate": 24000,
                    },
                },
            )
            if int(getattr(resp, "status_code", 200) or 200) >= 400:
                raise RuntimeError(
                    f"{provider_type} TTS ({tts_model or 'default'}) failed ({resp.status_code}): {resp.text[:200]}"
                )
            resp.raise_for_status()
            return _wav_bytes_to_pcm16(resp.content)

        if provider_type == "deepgram":
            base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["deepgram"]).rstrip("/")
            speak_url = f"{base}/speak" if base.endswith("/v1") else f"{base}/v1/speak"
            candidate = str(voice_name or "").strip()
            dg_model = (
                candidate
                if candidate.startswith("aura-")
                else (
                    tts_model
                    if tts_model and tts_model.startswith("aura-")
                    else DEFAULT_DEEPGRAM_VOICE_MODEL
                )
            )
            resp = await client.post(
                speak_url,
                params={
                    "model": dg_model,
                    "encoding": "linear16",
                    "sample_rate": "24000",
                    "container": "wav",
                },
                headers={
                    "Authorization": f"Token {api_key or ''}",
                    "Content-Type": "application/json",
                },
                json={"text": text[:4000]},
            )
            if int(getattr(resp, "status_code", 200) or 200) >= 400:
                raise RuntimeError(
                    f"{provider_type} TTS ({tts_model or 'default'}) failed ({resp.status_code}): {resp.text[:200]}"
                )
            resp.raise_for_status()
            return _wav_bytes_to_pcm16(resp.content)

        if provider_type == "elevenlabs":
            base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["elevenlabs"]).rstrip("/")
            raw_voice = str(voice_name or "").strip()
            if raw_voice in {
                "Aoede",
                "Kore",
                "Leda",
                "Zephyr",
                "Puck",
                "Charon",
                "Fenrir",
                "Orus",
                "alloy",
                "shimmer",
                "troy",
            }:
                raw_voice = ""
            voice_id = (
                raw_voice
                or str(metadata.get("default_voice_id") or "").strip()
                or DEFAULT_ELEVENLABS_VOICE_ID
            )
            tts_url = (
                f"{base}/text-to-speech/{voice_id}"
                if base.endswith("/v1")
                else f"{base}/v1/text-to-speech/{voice_id}"
            )
            resp = await client.post(
                tts_url,
                params={"output_format": "pcm_24000"},
                headers={"xi-api-key": api_key or "", "Content-Type": "application/json"},
                json={"text": text[:4000], "model_id": tts_model or "eleven_multilingual_v2"},
            )
            resp.raise_for_status()
            return resp.content, 24000

        if provider_type == "groq":
            base = (base_url or "https://api.groq.com/openai/v1").rstrip("/")
            speech_url = (
                f"{base}/audio/speech" if base.endswith("/v1") else f"{base}/openai/v1/audio/speech"
            )
            groq_voice = (voice_name or "troy").strip().lower()
            if groq_voice not in {"troy", "autumn", "diana", "hannah", "austin", "daniel"}:
                groq_voice = "troy"
            combined_pcm = bytearray()
            sample_rate = 24000
            for chunk_text in split_tts_chunks(text, max_chars=180):
                resp = await client.post(
                    speech_url,
                    headers={
                        "Authorization": f"Bearer {api_key or ''}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": tts_model or DEFAULT_GROQ_TTS_MODEL,
                        "voice": groq_voice,
                        "input": chunk_text,
                        "response_format": "wav",
                    },
                )
                if int(getattr(resp, "status_code", 200) or 200) >= 400:
                    raise RuntimeError(
                        f"{provider_type} TTS ({tts_model or 'default'}) failed ({resp.status_code}): {resp.text[:200]}"
                    )
                resp.raise_for_status()
                pcm_part, sample_rate = _wav_bytes_to_pcm16(resp.content)
                combined_pcm.extend(pcm_part)
            return bytes(combined_pcm), sample_rate

        # OpenAI / LM Studio / Ollama OpenAI-compatible PCM/WAV speech
        default_base = "https://api.openai.com/v1"
        base = (base_url or default_base).rstrip("/")
        speech_url = f"{base}/audio/speech" if base.endswith("/v1") else f"{base}/v1/audio/speech"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        resp = await client.post(
            speech_url,
            headers=headers,
            json={
                "model": tts_model or "gpt-4o-mini-tts",
                "voice": (voice_name or "shimmer").strip() or "shimmer",
                "input": text[:4000],
                "response_format": "wav",
            },
        )
        resp.raise_for_status()
        return _wav_bytes_to_pcm16(resp.content)


async def _stream_hosted_tts_audio(
    *,
    provider_type: str,
    api_key: str | None,
    base_url: str,
    tts_model: str | None,
    voice_name: str | None,
    metadata: dict[str, Any],
    text: str,
    on_pcm_chunk: Any,
) -> None:
    """Stream raw 24kHz PCM16 chunks continuously from hosted TTS endpoints."""
    if provider_type == "groq":
        for chunk_text in split_tts_chunks(text, max_chars=180):
            pcm_out, sr = await _synthesize_pipeline_audio(
                provider_type=provider_type,
                api_key=api_key,
                base_url=base_url,
                tts_model=tts_model,
                voice_name=voice_name,
                metadata=metadata,
                text=chunk_text,
            )
            if pcm_out:
                await on_pcm_chunk(pcm_out, sr)
        return

    req_kwargs: dict[str, Any]
    if provider_type == "gemini_live":
        base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["gemini_live"]).rstrip("/")
        model = tts_model or "gemini-2.5-flash-preview-tts"
        voice = (voice_name or "Aoede").strip() or "Aoede"
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                f"{base}/models/{model}:generateContent",
                params={"key": api_key or ""},
                json={
                    "contents": [{"parts": [{"text": text[:4000]}]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {
                            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}
                        },
                    },
                },
            )
            if int(getattr(resp, "status_code", 200) or 200) >= 400:
                raise RuntimeError(
                    f"Gemini TTS ({model}) failed ({resp.status_code}): {resp.text[:200]}"
                )
            resp.raise_for_status()
            data = resp.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        inline = next(
            (
                part.get("inlineData")
                for part in parts
                if isinstance(part, dict) and isinstance(part.get("inlineData"), dict)
            ),
            None,
        )
        if not inline or not inline.get("data"):
            raise RuntimeError("Gemini TTS returned no audio payload.")
        audio_bytes = base64.b64decode(inline["data"])
        mime_type = str(inline.get("mimeType") or "audio/L16;rate=24000")
        if "wav" in mime_type.lower():
            pcm_bytes, sample_rate = _wav_bytes_to_pcm16(audio_bytes)
        elif "pcm" in mime_type.lower() or "l16" in mime_type.lower():
            usable = len(audio_bytes) - (len(audio_bytes) % 2)
            pcm_bytes = audio_bytes[:usable]
            sample_rate = _parse_pcm_sample_rate(mime_type, 24000)
        else:
            raise RuntimeError(f"Gemini TTS returned unsupported audio format: {mime_type}")
        if pcm_bytes:
            await on_pcm_chunk(pcm_bytes, sample_rate)
        return
    if provider_type == "cartesia":
        base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["cartesia"]).rstrip("/")
        candidate_voice = str(voice_name or "").strip()
        try:
            if candidate_voice:
                uuid.UUID(candidate_voice)
            else:
                candidate_voice = ""
        except ValueError:
            candidate_voice = ""
        cartesia_voice_id = (
            candidate_voice
            or str(metadata.get("default_voice_id") or "").strip()
            or DEFAULT_CARTESIA_VOICE_ID
        )
        req_kwargs = {
            "url": f"{base}/tts/bytes",
            "headers": {
                "Authorization": f"Bearer {api_key or ''}",
                "Cartesia-Version": CARTESIA_API_VERSION,
                "Content-Type": "application/json",
            },
            "json": {
                "model_id": tts_model or "sonic-3",
                "transcript": text[:4000],
                "voice": {"mode": "id", "id": cartesia_voice_id},
                "output_format": {
                    "container": "raw",
                    "encoding": "pcm_s16le",
                    "sample_rate": 24000,
                },
            },
        }
    elif provider_type == "deepgram":
        base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["deepgram"]).rstrip("/")
        speak_url = f"{base}/speak" if base.endswith("/v1") else f"{base}/v1/speak"
        candidate = str(voice_name or "").strip()
        dg_model = (
            candidate
            if candidate.startswith("aura-")
            else (
                tts_model
                if tts_model and tts_model.startswith("aura-")
                else DEFAULT_DEEPGRAM_VOICE_MODEL
            )
        )
        req_kwargs = {
            "url": speak_url,
            "params": {
                "model": dg_model,
                "encoding": "linear16",
                "sample_rate": "24000",
                "container": "none",
            },
            "headers": {
                "Authorization": f"Token {api_key or ''}",
                "Content-Type": "application/json",
            },
            "json": {"text": text[:4000]},
        }
    elif provider_type == "elevenlabs":
        base = (base_url or VOICE_PROVIDER_DEFAULT_URLS["elevenlabs"]).rstrip("/")
        raw_voice = str(voice_name or "").strip()
        if raw_voice in {
            "Aoede",
            "Kore",
            "Leda",
            "Zephyr",
            "Puck",
            "Charon",
            "Fenrir",
            "Orus",
            "alloy",
            "shimmer",
            "troy",
        }:
            raw_voice = ""
        voice_id = (
            raw_voice
            or str(metadata.get("default_voice_id") or "").strip()
            or DEFAULT_ELEVENLABS_VOICE_ID
        )
        tts_url = (
            f"{base}/text-to-speech/{voice_id}/stream"
            if base.endswith("/v1")
            else f"{base}/v1/text-to-speech/{voice_id}/stream"
        )
        req_kwargs = {
            "url": tts_url,
            "params": {"output_format": "pcm_24000"},
            "headers": {"xi-api-key": api_key or "", "Content-Type": "application/json"},
            "json": {"text": text[:4000], "model_id": tts_model or "eleven_multilingual_v2"},
        }
    else:
        default_base = "https://api.openai.com/v1"
        base = (base_url or default_base).rstrip("/")
        speech_url = f"{base}/audio/speech" if base.endswith("/v1") else f"{base}/v1/audio/speech"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req_kwargs = {
            "url": speech_url,
            "headers": headers,
            "json": {
                "model": tts_model or "gpt-4o-mini-tts",
                "voice": (voice_name or "shimmer").strip() or "shimmer",
                "input": text[:4000],
                "response_format": "pcm",
            },
        }

    carry = bytearray()
    async with httpx.AsyncClient(timeout=45.0) as client:
        async with client.stream("POST", **req_kwargs) as resp:
            if int(getattr(resp, "status_code", 200) or 200) >= 400:
                err_body = (await resp.aread()).decode("utf-8", errors="ignore")
                raise RuntimeError(
                    f"{provider_type} TTS ({tts_model or 'default'}) failed ({resp.status_code}): {err_body[:200]}"
                )
            resp.raise_for_status()
            async for raw_chunk in resp.aiter_bytes(chunk_size=4096):
                if not raw_chunk:
                    continue
                carry.extend(raw_chunk)
                usable = len(carry) - (len(carry) % 2)
                if usable > 0:
                    await on_pcm_chunk(bytes(carry[:usable]), 24000)
                    del carry[:usable]


async def _groq_duplex_turn(
    *,
    api_key: str,
    base_url: str,
    chat_model: str,
    tts_model: str,
    voice_name: str,
    system_instruction: str,
    history: list[dict[str, str]],
    audio_pcm: bytes | None = None,
    text_input: str | None = None,
) -> tuple[str, str, bytes, int]:
    """Run one Groq duplex turn: optional Whisper STT -> Groq Chat -> Orpheus WAV TTS."""
    groq_base = (base_url or "https://api.groq.com/openai/v1").rstrip("/")
    if not groq_base.endswith("/v1"):
        groq_base = f"{groq_base}/openai/v1"
    headers = {"Authorization": f"Bearer {api_key}"}

    async with httpx.AsyncClient(timeout=45.0) as client:
        user_text = (text_input or "").strip()
        if not user_text and audio_pcm:
            wav_payload = _pcm16_to_wav(audio_pcm, sample_rate=16000)
            stt_resp = await client.post(
                f"{groq_base}/audio/transcriptions",
                headers=headers,
                files={"file": ("speech.wav", wav_payload, "audio/wav")},
                data={"model": "whisper-large-v3-turbo", "response_format": "json"},
            )
            stt_resp.raise_for_status()
            user_text = str((stt_resp.json() or {}).get("text") or "").strip()
        if not user_text:
            return "", "", b"", 24000

        messages = [
            {"role": "system", "content": system_instruction},
            *history[-12:],
            {"role": "user", "content": user_text},
        ]
        chat_resp = await client.post(
            f"{groq_base}/chat/completions",
            headers={**headers, "Content-Type": "application/json"},
            json={"model": chat_model, "messages": messages, "max_tokens": 512},
        )
        chat_resp.raise_for_status()
        choices = (chat_resp.json() or {}).get("choices") or []
        assistant_text = (
            str(((choices[0] or {}).get("message") or {}).get("content") or "").strip()
            if choices
            else ""
        )
        if not assistant_text:
            return user_text, "", b"", 24000

        combined_pcm = bytearray()
        sample_rate = 24000
        for chunk_text in split_tts_chunks(assistant_text, max_chars=180):
            tts_resp = await client.post(
                f"{groq_base}/audio/speech",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "model": tts_model,
                    "voice": voice_name,
                    "input": chunk_text,
                    "response_format": "wav",
                },
            )
            tts_resp.raise_for_status()
            pcm_part, sample_rate = _wav_bytes_to_pcm16(tts_resp.content)
            combined_pcm.extend(pcm_part)
        return user_text, assistant_text, bytes(combined_pcm), sample_rate
