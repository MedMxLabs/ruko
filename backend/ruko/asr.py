"""Speech-to-text. Default: faster-whisper (open source, CPU int8) with explicit language detection.
Optional: Sarvam Saaras (code-mix) if SARVAM_API_KEY is set; falls back to Whisper on any error."""
from __future__ import annotations

import io
import logging
import math
import re
import threading
import wave
from dataclasses import dataclass, field

import numpy as np

from . import config

log = logging.getLogger("ruko.asr")
SUPPORTED = {"hi", "en", "ta", "bn", "mr", "te", "kn", "ml", "gu", "pa", "ur"}
_lock = threading.Lock()
_model = None


@dataclass
class Transcript:
    text: str
    language: str
    language_prob: float
    confidence: float
    engine: str
    languages: list[str] = field(default_factory=list)
    segments: list[dict] = field(default_factory=list)


def get_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel

            s = config.settings
            log.info("loading faster-whisper %s (%s)", s.whisper_model, s.whisper_compute)
            _model = WhisperModel(s.whisper_model, device="cpu", compute_type=s.whisper_compute)
        return _model


def mixed_languages(text: str, base: str) -> list[str]:
    """Code-mix tag: Devanagari + Latin words in one transcript = Hinglish."""
    has_dev = bool(re.search(r"[\u0900-\u097F]", text))
    latin_words = re.findall(r"[A-Za-z]{2,}", text)
    langs = [base]
    if base != "en" and len(latin_words) >= 2:
        langs.append("en")
    if base == "en" and has_dev:
        langs.append("hi")
    return langs


def _confidence(segments) -> float:
    total, acc = 0.0, 0.0
    for s in segments:
        d = max(0.2, s.end - s.start)
        c = math.exp(s.avg_logprob) * (1.0 - s.no_speech_prob)
        if s.compression_ratio > 2.4:  # repetitive hallucination
            c *= 0.4
        acc += c * d
        total += d
    return round(acc / total, 3) if total else 0.0


def transcribe_whisper(audio: np.ndarray, hint: str | None = None, detect: bool = True) -> Transcript:
    m = get_model()
    lang, prob = hint or "hi", 0.0
    if detect:
        try:
            lang, prob, _ = m.detect_language(audio)
        except Exception:  # noqa: BLE001
            lang, prob = hint or "hi", 0.0
        if lang == "ur" and (hint in (None, "hi")):
            lang = "hi"  # spoken Hindi/Urdu are close; Devanagari output is what the elder app needs
        if lang not in SUPPORTED or prob < 0.5:
            lang = hint or "hi"
    # temperature=0 only: Whisper's sampling fallback produces random garbage on Hindi (tested).
    # No initial_prompt: domain prompts leak words like "bhej do" into silence (tested) - unsafe for consent.
    segs, _info = m.transcribe(audio, language=lang, beam_size=5, vad_filter=False,
                               condition_on_previous_text=False, temperature=0.0)
    segs = list(segs)
    text = " ".join(s.text.strip() for s in segs).strip()
    conf = _confidence(segs)
    words = re.findall(r"\w+", text)
    if len(words) < 2 and not detect:
        conf = min(conf, 0.5)  # short replies ("haan") are fine, but keep them below "very sure"
    elif len(words) < 2:
        conf = min(conf, 0.3)
    if len(words) >= 6 and len(set(words)) / len(words) < 0.35:
        conf = min(conf, 0.2)  # repetitive hallucination on noise
    if re.search(r"(.{1,4})\1{6,}", text):
        conf = min(conf, 0.2)
    return Transcript(text=text, language=lang, language_prob=round(float(prob), 3), confidence=conf,
                      engine=f"faster-whisper-{config.settings.whisper_model}", languages=mixed_languages(text, lang),
                      segments=[{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                                 "conf": round(math.exp(s.avg_logprob), 3)} for s in segs])


def _wav_bytes(audio: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def transcribe_sarvam(audio: np.ndarray) -> Transcript:
    import httpx

    r = httpx.post("https://api.sarvam.ai/speech-to-text",
                   headers={"api-subscription-key": config.settings.sarvam_api_key},
                   files={"file": ("note.wav", _wav_bytes(audio[: 16000 * 29]), "audio/wav")},
                   data={"model": "saaras:v4", "mode": "codemix"}, timeout=60)
    r.raise_for_status()
    d = r.json()
    text = d.get("transcript", "")
    lang = (d.get("language_code") or "hi-IN").split("-")[0]
    return Transcript(text=text, language=lang, language_prob=float(d.get("language_probability") or 0.9),
                      confidence=0.9 if text.strip() else 0.0, engine="sarvam-saaras", languages=mixed_languages(text, lang))


def transcribe(audio: np.ndarray, hint: str | None = None, detect: bool = True) -> Transcript:
    s = config.settings
    if s.asr_engine == "mock":
        return Transcript(text="", language=hint or "hi", language_prob=0.0, confidence=0.0, engine="mock")
    # Only use Sarvam when explicitly selected; a leftover SARVAM_API_KEY must not override RUKO_ASR=whisper.
    if s.asr_engine == "sarvam" and s.sarvam_api_key:
        try:
            return transcribe_sarvam(audio)
        except Exception as e:  # noqa: BLE001
            log.warning("Sarvam ASR failed, falling back to Whisper: %s", e)
    return transcribe_whisper(audio, hint=hint, detect=detect)
