"""Clone / synthetic-voice score in [0, 1] (1 = likely synthetic).

Primary: an open-source wav2vec2 audio-deepfake classifier from the Hugging Face hub
(default mo-thecreator/Deepfake-audio-detection, Apache-2.0, ~95M params, runs on CPU),
scored on 4-second windows and averaged.  Fallback: a weak acoustic heuristic.
Detector scores are NEVER used alone to send or block money - the family callback is the source of truth."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

import numpy as np

from . import config

log = logging.getLogger("ruko.spoof")
SR = 16000
_lock = threading.Lock()
_clf = None
_load_error: str | None = None


@dataclass
class SpoofResult:
    score: float
    confident: bool
    method: str
    note: str

    def dict(self) -> dict:
        return dict(self.__dict__)


def _load():
    global _clf, _load_error
    with _lock:
        if _clf is None and _load_error is None:
            try:
                import torch
                from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

                name = config.settings.spoof_model
                fe = AutoFeatureExtractor.from_pretrained(name)
                model = AutoModelForAudioClassification.from_pretrained(name).eval()
                labels = {int(k): str(v).lower() for k, v in model.config.id2label.items()}
                fake_idx = next((i for i, l in labels.items() if any(w in l for w in ("fake", "spoof", "synthetic"))), 1)
                torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
                _clf = (fe, model, fake_idx)
                log.info("loaded spoof model %s (fake label index %s)", name, fake_idx)
            except Exception as e:  # noqa: BLE001
                _load_error = str(e)
                log.warning("spoof model unavailable, using heuristic: %s", e)
        return _clf


def model_status() -> dict:
    return {"loaded": _clf is not None, "error": _load_error, "model": config.settings.spoof_model}


def _model_score(audio: np.ndarray) -> float:
    import torch

    fe, model, fake_idx = _load()
    win = 4 * SR
    windows = [audio[i : i + win] for i in range(0, max(1, audio.size - SR), win)][:8] or [audio]
    windows = [w for w in windows if w.size >= SR] or [audio]
    probs = []
    with torch.no_grad():
        for w in windows:
            x = fe(w, sampling_rate=SR, return_tensors="pt")
            probs.append(float(model(**x).logits.softmax(-1)[0, fake_idx]))
    return float(np.mean(probs))


def heuristic_score(audio: np.ndarray) -> float:
    """Weak cues of synthetic speech: very steady pitch, very low noise floor, unnaturally even loudness."""
    import librosa

    y = audio[: SR * 30]
    f0 = librosa.yin(y, fmin=70, fmax=400, sr=SR, frame_length=1024)
    rms = librosa.feature.rms(y=y)[0]
    voiced = f0[(f0 > 75) & (f0 < 390)]
    pitch_cv = float(np.std(voiced) / (np.mean(voiced) + 1e-6)) if voiced.size > 10 else 0.3
    floor_db = 20 * np.log10(np.percentile(rms, 10) + 1e-9)
    loud_cv = float(np.std(rms[rms > np.percentile(rms, 50)]) / (np.mean(rms) + 1e-9))
    s = 0.0
    s += 0.4 * float(np.clip((0.25 - pitch_cv) / 0.2, 0, 1))
    s += 0.35 * float(np.clip((-55 - floor_db) / 20, 0, 1))
    s += 0.25 * float(np.clip((0.6 - loud_cv) / 0.5, 0, 1))
    return round(float(np.clip(s, 0, 1)), 3)


SPREAD_MAX = 0.3  # if the same voice gets scores further apart than this across codecs, the check is unreliable


def _opus_roundtrip(audio: np.ndarray, bitrate: str) -> np.ndarray | None:
    """Re-encode like a WhatsApp voice note (Opus/Ogg, mono, VoIP profile) and decode back to 16 kHz float32."""
    import subprocess

    try:
        p = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
                            "-c:a", "libopus", "-b:a", bitrate, "-application", "voip", "-f", "ogg", "pipe:1"],
                           input=audio.astype(np.float32).tobytes(), capture_output=True, timeout=30)
        if p.returncode != 0 or not p.stdout:
            return None
        from .audio import decode_bytes

        return decode_bytes(p.stdout)
    except Exception:  # noqa: BLE001
        return None


def robust_model_score(audio: np.ndarray) -> tuple[float, float, list[float]]:
    """Mitigation for codec sensitivity (the HF classifier is erratic on Opus/WhatsApp audio: in our tests the same
    synthetic clip scored 0.00 as mp3 and 0.75 after one Opus round-trip). We score the clip as received PLUS two
    Opus round-trips (24k, 12k) and return (mean, spread, scores). A large spread = the detector is unreliable here."""
    scores = [_model_score(audio)]
    for br in ("24k", "12k"):
        v = _opus_roundtrip(audio, br)
        if v is not None:
            scores.append(_model_score(v))
    return float(np.mean(scores)), float(max(scores) - min(scores)), scores


def score(audio: np.ndarray, snr_db: float | None = None) -> SpoofResult:
    dur = audio.size / SR
    short = dur < 3.0
    noisy = snr_db is not None and snr_db < 10
    if config.settings.spoof_engine == "hf" and _load() is not None:
        try:
            mean, spread, per = robust_model_score(audio)
            p = round(mean, 3)
            unstable = spread > SPREAD_MAX
            confident = not short and not noisy and not unstable and abs(p - 0.5) > 0.2
            note = f"wav2vec2 deepfake classifier, mean of {len(per)} codec variants {[round(x, 2) for x in per]}"
            if unstable:
                note += f"; scores disagree across codecs (spread {spread:.2f}) -> unreliable, family callback stays mandatory"
            if short:
                note += "; audio too short for a confident check"
            if noisy:
                note += "; audio too noisy for a confident check"
            return SpoofResult(score=p, confident=confident, method=config.settings.spoof_model, note=note)
        except Exception as e:  # noqa: BLE001
            log.warning("spoof model failed, heuristic fallback: %s", e)
    p = heuristic_score(audio)
    return SpoofResult(score=p, confident=False, method="heuristic", note="acoustic heuristic (weak); treat as unsure")
