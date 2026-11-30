"""Audio decoding (ffmpeg), noise suppression and simple quality metrics."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

import numpy as np

SR = 16000
# ffmpeg filter chain: remove rumble, FFT denoise (afftdn), gentle loudness normalisation.
DENOISE = "highpass=f=80,lowpass=f=7600,afftdn=nr=12:nf=-30,dynaudnorm=f=150:g=15"


class AudioError(Exception):
    pass


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def decode_bytes(data: bytes, denoise: bool = False, max_seconds: int = 120) -> np.ndarray:
    """Decode any container (ogg/opus from WhatsApp, webm from browsers, mp3, wav, m4a) to 16 kHz mono float32.

    The upload is written to a private temp file that is deleted immediately after decoding."""
    if not data:
        raise AudioError("empty audio")
    if not ffmpeg_available():
        raise AudioError("ffmpeg not installed")
    fd, path = tempfile.mkstemp(prefix="ruko_", suffix=".bin")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-t", str(max_seconds), "-ac", "1", "-ar", str(SR)]
        if denoise:
            cmd += ["-af", DENOISE]
        cmd += ["-f", "f32le", "pipe:1"]
        p = subprocess.run(cmd, capture_output=True, timeout=60)
        if p.returncode != 0:
            raise AudioError("could not decode audio: " + p.stderr.decode(errors="ignore")[-200:])
        audio = np.frombuffer(p.stdout, dtype=np.float32).copy()
        if audio.size < SR * 0.3:
            raise AudioError("audio too short")
        return audio
    finally:
        try:
            os.remove(path)  # privacy: never keep the raw upload
        except OSError:
            pass


@dataclass
class Quality:
    duration_s: float
    rms_dbfs: float
    snr_db: float
    clipped_ratio: float

    def dict(self) -> dict:
        return {k: round(v, 2) for k, v in self.__dict__.items()}


def quality(audio: np.ndarray) -> Quality:
    dur = audio.size / SR
    rms = float(np.sqrt(np.mean(audio**2)) + 1e-9)
    frame = int(0.03 * SR)
    n = max(1, audio.size // frame)
    frames = audio[: n * frame].reshape(n, frame) if audio.size >= frame else audio.reshape(1, -1)
    e = np.sqrt(np.mean(frames**2, axis=1)) + 1e-9
    snr = 20 * np.log10(np.percentile(e, 90) / np.percentile(e, 15))
    clipped = float(np.mean(np.abs(audio) > 0.98))
    return Quality(duration_s=dur, rms_dbfs=20 * np.log10(rms), snr_db=float(snr), clipped_ratio=clipped)
