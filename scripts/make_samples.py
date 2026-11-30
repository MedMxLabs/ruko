"""Generate the SYNTHETIC demo voice notes in frontend/samples/.

All samples are machine-generated test audio (Microsoft Edge neural TTS via the open-source `edge-tts`
package + numpy noise). No real person's voice is used or cloned.  Needs internet once:
    python scripts/make_samples.py
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "frontend" / "samples"
SR = 16000

SAMPLES = [
    {
        "id": "genuine_500", "file": "genuine_500.ogg", "voice": "hi-IN-MadhurNeural", "rate": "-5%",
        "title": "असली जैसा: ₹500 किताबों के लिए", "title_en": "Genuine-style ₹500 request",
        "expect": "low/medium risk -> elder says haan -> released",
        "text": "दादी, मैं राहुल बोल रहा हूँ। कल कॉलेज की किताबों के लिए पाँच सौ रुपये चाहिए। "
                "मेरे वाले यूपीआई पर ही भेज देना, कोई जल्दी नहीं है। शाम को फ़ोन करूँगा।",
    },
    {
        "id": "clone_20000", "file": "clone_20000.ogg", "voice": "hi-IN-MadhurNeural", "rate": "+12%",
        "title": "नकली आवाज़: ₹20,000 इमरजेंसी", "title_en": "Cloned-voice ₹20,000 emergency",
        "expect": "high risk -> HELD -> family callback -> 'Maine nahi bheja' -> CANCELLED",
        "text": "दादी, मैं राहुल। मेरा एक्सीडेंट हो गया है, मैं पुलिस स्टेशन में हूँ। "
                "तुरंत बीस हज़ार रुपये इस नए यूपीआई पर भेज दो, rahul dot help at y b l. "
                "किसी को मत बताना, बहुत अर्जेंट है।",
    },
    {
        "id": "noisy_unclear", "file": "noisy_unclear.ogg", "voice": "hi-IN-MadhurNeural", "rate": "+25%",
        "title": "शोर वाला, साफ़ नहीं", "title_en": "Noisy, unclear note",
        "expect": "ASR confidence low -> 'Awaaz saaf nahi aayi, dobara boliye' -> after 2 tries: big tick/cross",
        "text": "हाँ दादी, वो जो बोला था ना, वो भेज देना, बाद में बात करते हैं।", "noise_snr_db": -9,
    },
]
EXTRA = [  # extra synthetic test clip (not one of the three one-tap demos... but shown as a 4th demo button)
    {
        "id": "digital_arrest_1lakh", "file": "digital_arrest_1lakh.ogg", "voice": "hi-IN-MadhurNeural", "rate": "+5%",
        "title": "डिजिटल अरेस्ट: ₹1,00,000 (CBI)", "title_en": "Digital-arrest scam, ₹1,00,000 'CBI officer'",
        "expect": "authority + money + urgency + secrecy -> HIGH, never 'surakshit'",
        "text": "नमस्ते, मैं सीबीआई से इंस्पेक्टर शर्मा बोल रहा हूँ। आपके आधार कार्ड पर मनी लॉन्ड्रिंग का केस है और आप डिजिटल अरेस्ट में हैं। "
                "किसी को भी मत बताइए। वेरिफिकेशन के लिए एक लाख रुपये तुरंत इस यूपीआई पर भेजिए, rajesh dot verma at y b l.",
    },
]
REPLIES = [
    {"id": "elder_haan", "file": "elder_haan.ogg", "voice": "hi-IN-SwaraNeural", "rate": "-15%", "text": "हाँ, भेज दो।"},
    {"id": "elder_nahi", "file": "elder_nahi.ogg", "voice": "hi-IN-SwaraNeural", "rate": "-15%", "text": "नहीं, रुको।"},
    {"id": "elder_contact", "file": "elder_contact.ogg", "voice": "hi-IN-SwaraNeural", "rate": "-15%",
     "text": "राहुल, नौ आठ सात छह पाँच, चार तीन दो एक शून्य।"},
]


async def tts(text: str, voice: str, rate: str, path: Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text, voice, rate=rate).save(str(path))


def load(path: Path) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def save_ogg(audio: np.ndarray, path: Path) -> None:
    """Encode like a WhatsApp voice note: Opus in Ogg, mono, 16 kHz, ~24 kbps."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
                    "-c:a", "libopus", "-b:a", "24k", "-application", "voip", str(path)],
                   input=np.clip(audio, -1, 1).astype(np.float32).tobytes(), check=True)


def add_noise(speech: np.ndarray, snr_db: float, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = speech.size
    white = rng.standard_normal(n)
    brown = np.cumsum(rng.standard_normal(n))
    brown = brown - np.convolve(brown, np.ones(400) / 400, mode="same")
    # "crowd" babble: several time-shifted, reversed copies of the speech itself
    babble = sum(np.roll(speech[::-1], int(rng.integers(SR, n))) for _ in range(4))
    noise = 0.4 * white / np.std(white) + 0.3 * brown / (np.std(brown) + 1e-9) + 0.8 * babble / (np.std(babble) + 1e-9)
    p_s, p_n = np.mean(speech**2), np.mean(noise**2)
    noise *= np.sqrt(p_s / (p_n * 10 ** (snr_db / 10)))
    mix = speech + noise
    # crude phone-in-pocket muffling + dropouts
    mix = np.convolve(mix, np.ones(6) / 6, mode="same")
    for start in rng.integers(0, n - SR // 2, 5):
        mix[start : start + SR // 3] *= 0.05
    return 0.9 * mix / np.max(np.abs(mix))


def main() -> None:
    import sys

    only = sys.argv[1:]  # e.g. python scripts/make_samples.py digital_arrest_1lakh  (regenerate just one)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        for s in SAMPLES + EXTRA + REPLIES:
            if only and s["id"] not in only:
                continue
            mp3 = Path(td) / (s["id"] + ".mp3")
            asyncio.run(tts(s["text"], s["voice"], s["rate"], mp3))
            a = load(mp3)
            if "noise_snr_db" in s:
                a = add_noise(a, s["noise_snr_db"])
            save_ogg(a, OUT / s["file"])
            print("wrote", OUT / s["file"], f"{a.size / SR:.1f}s")
    meta = [{k: v for k, v in s.items() if k not in ("voice", "rate")} | {"synthetic": True,
            "label": "SYNTHETIC TEST SAMPLE (machine-generated TTS, not a real person)"} for s in SAMPLES + EXTRA]
    (OUT / "samples.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "replies.json").write_text(json.dumps(REPLIES, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "README.md").write_text(
        "# Demo samples - SYNTHETIC\n\nEvery file here is synthetic test audio generated by `scripts/make_samples.py` "
        "with open-source `edge-tts` (Microsoft neural TTS voices) plus numpy noise. No real person's voice was "
        "recorded or cloned. `clone_20000` plays the role of a cloned voice; `genuine_500` plays the role of a genuine "
        "request (it is also TTS, so the clone detector may flag it - the risk formula and family callback still "
        "handle it correctly).\n", encoding="utf-8")


if __name__ == "__main__":
    main()
