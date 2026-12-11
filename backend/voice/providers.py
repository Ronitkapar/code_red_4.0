"""Speech providers for the voice gateway (D-03).

- Sarvam AI `saarika` STT + `bulbul` TTS (raw REST via httpx) when SARVAM_API_KEY is set.
- BrowserSpeechFallbackAdapter otherwise: the client runs Web Speech recognition and sends
  `final_transcript` frames, and speaks our `tts_cue` frames with speechSynthesis. The demo
  therefore never depends on external API credits.

Any Sarvam error raises ProviderUnavailable; the gateway falls back to the browser for that turn.
"""
from __future__ import annotations

import base64
import io
import re
import time
import wave
from dataclasses import asdict, dataclass
from typing import AsyncIterator

import httpx

import config

# Stage 3 language codes -> BCP-47 for Sarvam / Web Speech. Code-mixed Hinglish is handled by hi-IN.
LANG_TO_BCP47 = {"en": "en-IN", "hi": "hi-IN", "hinglish": "hi-IN"}
# Rough speaking rates (chars/second) for duration estimates when no audio exists (browser TTS).
_CHARS_PER_SEC = {"en": 14.0, "hi": 12.0, "hinglish": 13.0}
SARVAM_ASSUMED_CONFIDENCE = 0.9  # Sarvam returns no confidence score


class ProviderUnavailable(Exception):
    pass


@dataclass
class STTResult:
    text: str
    confidence: float
    language: str | None
    provider: str
    latency_ms: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TTSSegment:
    text: str
    duration_ms: float
    provider: str
    audio_b64: str | None = None
    mime: str | None = None
    lang: str = "hi-IN"

    def to_dict(self) -> dict:
        return asdict(self)


def bcp47(lang: str | None) -> str:
    return LANG_TO_BCP47.get((lang or "").lower(), "hi-IN")


def split_sentences(text: str) -> list[str]:
    """Split a reply into speakable sentences. Joining them with single spaces gives back the
    whitespace-normalised reply, which barge-in reconciliation relies on."""
    norm = " ".join((text or "").split())
    parts = [p.strip() for p in re.split(r"(?<=[.?!।])\s+", norm) if p.strip()]
    return parts or ([norm] if norm else [])


def estimate_duration_ms(text: str, lang: str | None) -> float:
    rate = _CHARS_PER_SEC.get((lang or "").lower(), 13.0)
    return round(max(len(text), 1) / rate * 1000, 1)


def wav_duration_ms(audio: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(audio)) as w:
            return round(w.getnframes() / float(w.getframerate()) * 1000, 1)
    except Exception:  # not a WAV / truncated
        return None


# --------------------------------------------------------------------------- browser fallback

class BrowserSpeechFallbackAdapter:
    """STT: unavailable server-side (client sends Web Speech / typed transcripts).
    TTS: returns cues the browser speaks with speechSynthesis (female voice hint)."""

    name = "browser"
    available_stt = False

    async def transcribe(self, audio: bytes, mime: str | None, lang: str | None) -> STTResult:
        raise ProviderUnavailable("SERVER_STT_DISABLED")

    async def synthesize(self, text: str, lang: str | None) -> AsyncIterator[TTSSegment]:
        for sentence in split_sentences(text):
            yield TTSSegment(text=sentence, duration_ms=estimate_duration_ms(sentence, lang),
                             provider=self.name, lang=bcp47(lang))


# --------------------------------------------------------------------------- Sarvam

def _sarvam_headers() -> dict:
    return {"api-subscription-key": config.SARVAM_API_KEY}


class SarvamSTTAdapter:
    name = "sarvam"
    available_stt = True

    async def transcribe(self, audio: bytes, mime: str | None, lang: str | None) -> STTResult:
        t0 = time.perf_counter()
        mime = mime or "audio/wav"
        ext = {"audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm", "audio/ogg": "ogg",
               "audio/mpeg": "mp3", "audio/mp3": "mp3"}.get(mime.split(";")[0], "wav")
        try:
            async with httpx.AsyncClient(timeout=config.SARVAM_TIMEOUT_S) as client:
                r = await client.post(
                    f"{config.SARVAM_BASE_URL}/speech-to-text",
                    headers=_sarvam_headers(),
                    files={"file": (f"utterance.{ext}", audio, mime)},
                    data={"model": config.SARVAM_STT_MODEL, "language_code": bcp47(lang)},
                )
                r.raise_for_status()
                body = r.json()
            text = (body.get("transcript") or "").strip()
        except Exception as e:  # network, quota, auth, malformed
            raise ProviderUnavailable(f"SARVAM_STT:{type(e).__name__}") from e
        return STTResult(text=text, confidence=SARVAM_ASSUMED_CONFIDENCE if text else 0.0,
                         language=body.get("language_code"), provider=self.name,
                         latency_ms=round((time.perf_counter() - t0) * 1000, 3))


class SarvamTTSAdapter:
    name = "sarvam"

    async def synthesize(self, text: str, lang: str | None) -> AsyncIterator[TTSSegment]:
        """One request per sentence so the first sentence can play while the rest is synthesised."""
        target = bcp47(lang)
        async with httpx.AsyncClient(timeout=config.SARVAM_TIMEOUT_S) as client:
            for sentence in split_sentences(text):
                try:
                    r = await client.post(
                        f"{config.SARVAM_BASE_URL}/text-to-speech",
                        headers=_sarvam_headers(),
                        json={"text": sentence, "target_language_code": target,
                              "speaker": config.SARVAM_TTS_SPEAKER, "model": config.SARVAM_TTS_MODEL},
                    )
                    r.raise_for_status()
                    audio_b64 = r.json()["audios"][0]
                    audio = base64.b64decode(audio_b64)
                except Exception as e:
                    raise ProviderUnavailable(f"SARVAM_TTS:{type(e).__name__}") from e
                yield TTSSegment(text=sentence, audio_b64=audio_b64, mime="audio/wav",
                                 duration_ms=wav_duration_ms(audio) or estimate_duration_ms(sentence, lang),
                                 provider=self.name, lang=target)


# --------------------------------------------------------------------------- selection

_BROWSER = BrowserSpeechFallbackAdapter()


def get_stt():
    return SarvamSTTAdapter() if config.SARVAM_API_KEY else _BROWSER


def get_tts():
    return SarvamTTSAdapter() if config.SARVAM_API_KEY else _BROWSER


def browser_fallback() -> BrowserSpeechFallbackAdapter:
    return _BROWSER


def provider_names() -> dict:
    return {"stt": get_stt().name, "tts": get_tts().name}
