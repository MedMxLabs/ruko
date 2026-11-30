"""Runtime configuration. Everything works with NO API keys; keys only switch on optional providers."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _flag(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    db_path: Path = field(default_factory=lambda: Path(_env("RUKO_DB", str(ROOT / "data" / "ruko.sqlite3"))))
    frontend_dir: Path = field(default_factory=lambda: ROOT / "frontend")
    # ASR: "whisper" (faster-whisper, local, default), "sarvam" (needs SARVAM_API_KEY), "mock" (tests)
    asr_engine: str = field(default_factory=lambda: _env("RUKO_ASR", "whisper"))
    whisper_model: str = field(default_factory=lambda: _env("RUKO_WHISPER_MODEL", "small"))
    whisper_compute: str = field(default_factory=lambda: _env("RUKO_WHISPER_COMPUTE", "float32"))
    asr_min_conf: float = field(default_factory=lambda: float(_env("RUKO_ASR_MIN_CONF", "0.45")))
    # Clone / synthetic voice detector: "hf" (Hugging Face wav2vec2 classifier) or "heuristic"
    spoof_engine: str = field(default_factory=lambda: _env("RUKO_SPOOF", "hf"))
    spoof_model: str = field(default_factory=lambda: _env("RUKO_SPOOF_MODEL", "mo-thecreator/Deepfake-audio-detection"))
    # Optional LLM for scam intent (rules always run). Groq or Ollama.
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "openai/gpt-oss-20b"))
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "qwen2.5:3b"))
    sarvam_api_key: str = field(default_factory=lambda: _env("SARVAM_API_KEY"))
    # Server TTS: "edge" (edge-tts, free, needs internet), "sarvam", or "off" (browser Web Speech only)
    tts_engine: str = field(default_factory=lambda: _env("RUKO_TTS", "edge"))
    # Origins allowed to call the API from another origin (the Android app's WebView is https://localhost).
    cors_origins: str = field(default_factory=lambda: _env(
        "RUKO_CORS", "https://localhost,http://localhost,capacitor://localhost"))
    # Policy
    high_risk: float = field(default_factory=lambda: float(_env("RUKO_HIGH_RISK", "0.6")))
    medium_risk: float = field(default_factory=lambda: float(_env("RUKO_MEDIUM_RISK", "0.4")))
    callback_amount: int = field(default_factory=lambda: int(_env("RUKO_CALLBACK_AMOUNT", "2000")))
    reply_timeout_s: int = field(default_factory=lambda: int(_env("RUKO_REPLY_TIMEOUT", "15")))
    allow_text_analyze: bool = field(default_factory=lambda: _flag("RUKO_ALLOW_TEXT_ANALYZE", True))
    preload_models: bool = field(default_factory=lambda: _flag("RUKO_PRELOAD", True))


settings = Settings()


def reload_settings() -> Settings:
    global settings
    settings = Settings()
    return settings
