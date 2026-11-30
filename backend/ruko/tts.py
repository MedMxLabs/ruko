"""Optional server-side TTS. The browser's Web Speech API is always the fallback, so this may return None.
Engines: edge-tts (free neural Indian voices, needs internet, no key) or Sarvam Bulbul (SARVAM_API_KEY)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
from pathlib import Path

from . import config

log = logging.getLogger("ruko.tts")
EDGE_VOICES = {"hi": "hi-IN-SwaraNeural", "en": "en-IN-NeerjaNeural", "ta": "ta-IN-PallaviNeural",
               "bn": "bn-IN-TanishaaNeural", "mr": "mr-IN-AarohiNeural"}


def _cache_path(text: str, lang: str, engine: str) -> Path:
    h = hashlib.sha256(f"{engine}|{lang}|{text}".encode()).hexdigest()[:24]
    d = Path(config.settings.db_path).parent / "tts_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{h}.mp3"


async def _edge(text: str, lang: str, out: Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text, EDGE_VOICES.get(lang, EDGE_VOICES["hi"]), rate="-10%").save(str(out))


def synthesize(text: str, lang: str = "hi") -> bytes | None:
    s = config.settings
    engine = "sarvam" if s.sarvam_api_key and s.tts_engine in ("sarvam", "edge") else s.tts_engine
    if engine == "off" or not text.strip():
        return None
    path = _cache_path(text, lang, engine)
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes()
    try:
        if engine == "sarvam":
            import httpx

            r = httpx.post("https://api.sarvam.ai/text-to-speech",
                           headers={"api-subscription-key": s.sarvam_api_key},
                           json={"text": text[:1500], "target_language_code": f"{lang}-IN", "model": "bulbul:v2"},
                           timeout=30)
            r.raise_for_status()
            data = base64.b64decode(r.json()["audios"][0])
            path.with_suffix(".wav").write_bytes(data)
            return data
        if engine == "edge":
            asyncio.run(asyncio.wait_for(_edge(text, lang, path), timeout=15))
            return path.read_bytes()
    except Exception as e:  # noqa: BLE001
        log.info("server TTS unavailable (%s); the browser will speak instead", e)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    return None
