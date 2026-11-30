"""Optional LLM scam classifier (Groq or Ollama). Returns None if not configured or on any failure."""
from __future__ import annotations

import json
import logging

import httpx

from . import config

log = logging.getLogger("ruko.llm")
SYSTEM = (
    "You are a fraud-risk analyst for Indian family payments. Read the transcript of a voice note "
    "(Hindi, Hinglish, English or another Indian language). Return ONLY JSON with keys: "
    "scam_probability (0-1), labels (list from urgency,new_payee,secrecy,digital_arrest,accident_emergency,"
    "otp_request,benign_family), amount_inr (number or null), upi_id (string or null), "
    "claimed_identity (string or null), rationale (one short English sentence). "
    "A normal family request with no pressure, secrecy or new account should score low."
)


def _parse(content: str) -> dict | None:
    try:
        start, end = content.index("{"), content.rindex("}") + 1
        data = json.loads(content[start:end])
        p = float(data.get("scam_probability"))
        data["scam_probability"] = max(0.0, min(1.0, p))
        return data
    except Exception:  # noqa: BLE001
        return None


def classify(text: str) -> dict | None:
    s = config.settings
    if not text.strip():
        return None
    try:
        if s.groq_api_key:
            r = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {s.groq_api_key}"},
                json={"model": s.groq_model, "temperature": 0,
                      "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]},
                timeout=20,
            )
            r.raise_for_status()
            return _parse(r.json()["choices"][0]["message"]["content"])
        if s.ollama_url:
            r = httpx.post(
                s.ollama_url.rstrip("/") + "/api/chat",
                json={"model": s.ollama_model, "stream": False, "format": "json",
                      "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]},
                timeout=60,
            )
            r.raise_for_status()
            return _parse(r.json()["message"]["content"])
    except Exception as e:  # noqa: BLE001
        log.warning("LLM classify failed, using rules only: %s", e)
    return None
