# Ruko (रुको) — *"Ruko. Pehle confirm karo."*

**A voice-first guard against voice-clone payment scams for Indian elders.**
Scaler × Wispr Flow **"India Runs on Voice"** hackathon · Theme: *Everyday access for all* · Built by Arnav Singh.

An elder gets a WhatsApp voice note - *"Dadi, accident ho gaya, turant 20,000 naye UPI pe bhej do, kisi ko mat batana"* - in what sounds like her grandson's voice.  
Ruko listens to the note, transcribes it (Hindi / Hinglish / Indic), scores how synthetic the voice sounds, scores how scam-like the request is, pulls out the amount, UPI ID and payee, and **puts the payment on hold**. It then places a (simulated) callback to the grandson's *saved* number, alerts the family dashboard, and **speaks a warning in the elder's language**. The elder decides **by voice** — *haan / nahi / ruko*. No typing, no reading.

> ⚠️ **The payment hold is simulated** (mock UPI wallet). A real hold needs a bank / TPAP / PSP partner. All demo audio is **synthetic test audio** generated with TTS — no real person's voice was recorded or cloned.

| Home: the listening orb | Staged analysis | Cloned ₹20,000 note → HOLD | Family says "not me" → safe |
|---|---|---|---|
| ![](screenshots-ruko/v2-mobile-04-home-orb.png) | ![](screenshots-ruko/v2-mobile-05-analysis-staged.png) | ![](screenshots-ruko/v2-mobile-06-hold-red.png) | ![](screenshots-ruko/v2-mobile-09-clone-cancelled-safe.png) |

Pages: elder app `/` · family dashboard `/family` · about / landing `/about`. Android app: [`mobile/`](mobile/README.md).

---

## Quick start (one command)

No API keys and no `.env` file. From the repo root:

```bash
docker compose up
```

Then open **http://localhost:8000** — that is the Ruko main (elder) screen, not a default placeholder. Family dashboard: `/family`. About: `/about`.

The first start downloads two open-source models into a Docker volume (~850 MB total, cached afterwards). The website itself is served immediately; models load in the background. Optional keys (Groq, Sarvam) stay unset: `/api/health` reports `"key not set"` for those features, and the app keeps using the local/rules path.

Copy `.env.example` to `.env` only if you want to change a default. Never commit `.env`.

**Without Docker** (Python 3.10+ and ffmpeg):

```bash
./run.sh                 # creates .venv, installs CPU-only deps, starts http://localhost:8000
```

Models are `Systran/faster-whisper-small` (ASR) and `mo-thecreator/Deepfake-audio-detection` (clone check). Weights are **not** in the repo.

Then open the app on a phone (same Wi-Fi: `http://<laptop-ip>:8000`; mic access needs HTTPS or localhost — use `cloudflared tunnel --url http://localhost:8000` or ngrok for a phone).

### Try the demo in 30 seconds

1. Accept consent → pick हिन्दी → tap **"डेमो: राहुल, 98765 43210"** (a synthetic voice says the name and number; Ruko reads the digits back; tap ✓).
2. Open **/family** in another tab.
3. Tap **"नकली आवाज़: ₹20,000 इमरजेंसी"** → red **पैसा रोका गया** + spoken warning → simulated callback appears on the dashboard → (demo auto-taps **"Maine nahi bheja"** after 4 s, or tap it yourself) → green **आप सुरक्षित हैं**.
4. Tap **"असली जैसा: ₹500"** → *"राहुल ने पाँच सौ रुपये माँगे हैं। भेजना है?"* → a synthetic elder voice says *"हाँ, भेज दो"* → real Whisper hears it → **released (demo wallet)**.
5. Tap **"शोर वाला"** → *"आवाज़ साफ़ नहीं आई, दोबारा बोलिए"* → second try → big ✓ / ✗ buttons.
6. Press the red **✋ रुको** button (or say *ruko / cancel karo*) any time to stop everything.

---

## How it works

```mermaid
flowchart LR
  A[Elder: record / upload<br/>WhatsApp voice note] --> B[FastAPI /api/analyze]
  B --> C[ffmpeg decode 16 kHz<br/>+ afftdn noise suppression<br/>audio deleted right after]
  C --> D[ASR: faster-whisper small<br/>language detect hi/en/ta/bn/mr<br/>Hinglish tag + confidence]
  C --> E[Clone check: wav2vec2<br/>deepfake classifier, 4 s windows<br/>heuristic fallback]
  D --> F[Scam intent: rules + keywords<br/>Hindi / Hinglish / English<br/>+ optional Groq / Ollama LLM]
  D --> G[Extract amount, UPI ID, payee<br/>Hindi number words, read-back]
  E --> H{Risk = 0.4 clone<br/>+ 0.4 scam + 0.2 new payee}
  F --> H
  G --> H
  H -->|> 0.6 or medium and > ₹2,000| I[Mock UPI wallet: HELD → VERIFYING]
  I --> J[Simulated callback to saved number<br/>+ family dashboard alert]
  H -->|low / medium ≤ ₹2,000| K[Read amount + payee back:<br/>'Paanch sau rupaye, bhejna hai?']
  J --> L[Family: 'Maine nahi bheja' / 'Haan maine bheja']
  L -->|not me| M[CANCELLED · 'Aap surakshit hain']
  L -->|me| K
  K --> N[Elder speaks: haan / nahi / ruko]
  N -->|clear YES| O[RELEASED]
  N -->|NO / ruko| M
  N -->|unclear / silence / 15 s| P[stays HELD → after 2 tries: big ✓ / ✗]
  B -. spoken first, shown second .-> Q[TTS: edge-tts / Sarvam Bulbul<br/>→ browser Web Speech fallback]
```

### Wallet state machine (`backend/ruko/wallet.py`)

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> held: high risk / unclear reply / timeout
  pending --> released: elder YES after read-back (low/medium risk)
  pending --> cancelled: elder NO / ruko
  held --> verifying: callback placed
  held --> released: elder YES (only if family check not required)
  held --> cancelled
  verifying --> cancelled: family "Maine nahi bheja" / elder NO / ruko
  verifying --> released: family "Haan maine bheja" AND elder YES
  released --> [*]
  cancelled --> [*]
```

Money is released **only** on a clear YES after the amount and payee were read back, and — when the family check was required — only after the family confirmed. A YES given *before* the family answers does not count later. Silence, unclear replies and the 15-second timeout never send money.

### Voice understanding (`backend/ruko/voice_intent.py`)

* **YES:** haan, ha, haanji, ji haan, yes, ok, theek hai, ho/hoy (Marathi), aamaam/ஆமாம் (Tamil), হ্যাঁ (Bengali), हाँ, हां जी …
* **NO:** nahi, na, mat bhejo, no, vendaam/வேண்டாம், না, नको …
* **STOP (always wins):** ruko, rok do, cancel, stop, band karo, रुको …
* yes + no together, silence, or anything else → **UNCLEAR** (stays held).
* Amounts: digits (`20,000`, `₹1,20,000`, `2k`), Hindi/Hinglish number words (`bees hazaar`, `पाँच सौ`, `dedh lakh`, ASR spellings like `पाज्सो`) → read back as *"बीस हज़ार रुपये"* / *"bees hazaar rupaye"*.
* Phone numbers: spoken digits in Hindi/English (`nau aath saat…`, `98765 43210`) → digit-by-digit read-back.

### Risk policy (`backend/ruko/risk.py`)

`risk = 0.4 × clone + 0.4 × scam + 0.2 × new_payee` · **> 0.6 = HIGH** → hold + callback + family alert ·
**0.4–0.6 = MEDIUM** → callback if amount > ₹2,000, otherwise spoken confirmation ·
**< 0.4 = LOW** → spoken confirmation with read-back · a **low-confidence clone check** (short/noisy audio) is treated as at least MEDIUM ·
ASR confidence < 0.45 → *"Awaaz saaf nahi aayi, dobara boliye"* (no payment created) · pipeline failure → *"Abhi check nahi ho paaya, paise mat bhejiye."*

---

## API

| Method | Path | What |
|---|---|---|
| GET | `/api/health` | model status, engines, `payment_hold: SIMULATED` |
| GET | `/api/profile` · POST `/api/setup` | language, trusted contact (name, phone, usual UPI) |
| POST | `/api/setup/parse` | spoken "Rahul, 98…" (audio or text) → name, phone, digit read-back |
| POST | `/api/consent` | `{agree}` or `{text:"haan"}` — required before any audio is analysed |
| POST | `/api/analyze` | multipart `audio` (ogg/opus, webm, mp3, wav, m4a) or `sample=<demo file>` → transcript, language(s), clone, scam, payee/UPI/amount, risk, wallet state, speech |
| POST | `/api/payment` | mock wallet `create / hold / release / cancel` (release is refused without an elder YES) |
| GET | `/api/payments/{id}` | wallet state + the latest message for the elder |
| POST | `/api/verify` | family `{payment_id, verdict: "me" \| "not_me"}` |
| POST | `/api/voice-reply` | elder's reply: `audio` (server Whisper) or `text` (browser speech recognition) or `via=button` |
| POST | `/api/payments/{id}/timeout` | 15 s silence → stays held |
| POST | `/api/stop` | "Ruko / cancel karo" → cancel every open payment |
| POST | `/api/escalate` | after 2 unclear notes: green = alert family, red = ignore |
| POST | `/api/intent` | generic yes/no for consent/setup screens |
| GET | `/api/dashboard` | checks (transcript, language, scores, risk, payment state), alerts, stats |
| GET | `/api/tts?text=&lang=` | server TTS mp3 (edge-tts / Sarvam) or `204` → browser speaks |
| GET | `/api/samples` | the 3 synthetic demo notes |

Interactive docs: `http://localhost:8000/docs`.

---

## Open-source pieces used

| Layer                   | Default (no keys)                                                                                                            | Optional                                                                                                  |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| ASR                     | **faster-whisper** `small` (CTranslate2 Whisper, MIT) on CPU, float32, explicit language detection, temperature 0            | Sarvam Saaras (`SARVAM_API_KEY`)                                                                          |
| Clone / synthetic voice | `mo-thecreator/Deepfake-audio-detection` (wav2vec2, Apache-2.0, ~95 M params) via 🤗 Transformers, averaged over 4 s windows | any HF audio-classification model via `RUKO_SPOOF_MODEL`; heuristic fallback (pitch/noise-floor/loudness) |
| Scam intent             | transparent rules + keyword scorer (Hindi Devanagari + romanised, Hinglish, English, some Tamil/Bengali/Marathi)             | Groq (`openai/gpt-oss-20b`) or Ollama, blended 50/50                                                      |
| TTS                     | **edge-tts** Indian neural voices (free, needs internet) → browser **Web Speech API** fallback                               | Sarvam Bulbul                                                                                             |
| Noise suppression       | **ffmpeg** `highpass + afftdn + dynaudnorm`                                                                                  | —                                                                                                         |
| App                     | **FastAPI** + SQLite + plain HTML/JS **PWA** (no build step)                                                                 | —                                                                                                         |
| Demo audio              | **edge-tts** + numpy noise (`scripts/make_samples.py`)                                                                       | —                                                                                                         |

**How we picked the clone model (tested on this machine, Nov 2026):** we ran 4 HF deepfake classifiers on Hindi TTS clips and real LibriSpeech human clips. `garystafford/wav2vec2-deepfake-voice-detector` and `MelodyMachine/Deepfake-audio-detection-V2` flagged at least one real human clip as fake (0.98 / 0.998); `Gustking/wav2vec2-large-xlsr…` scored everything ~0.1 (no signal). `mo-thecreator/Deepfake-audio-detection` rated all three human clips real and flagged most TTS as fake, so it is the default — but it is **not reliable on its own**, which is why Ruko never sends or blocks money on the detector score alone: the family callback is the source of truth.

---

## Testing

```bash
pip install -r requirements-dev.txt
pytest -m "not slow"            # 139 fast tests: risk scorer, yes/no + amount parser, wallet, scam scorer, spoken UPI, regressions, every API endpoint
pytest -m slow -s               # 6 tests: real faster-whisper + wav2vec2 on the demo audio (downloads models on first run)
python scripts/e2e_live.py http://127.0.0.1:8000     # 30 live checks against a running server, every endpoint, real audio
python scripts/screenshots.py http://127.0.0.1:8000 screenshots-ruko mobile    # 390x844, whole flow, fails on any console error
python scripts/screenshots.py http://127.0.0.1:8000 screenshots-ruko desktop   # 1440x900
python scripts/mobile_web_check.py http://127.0.0.1:8797 http://127.0.0.1:8000 screenshots-ruko  # Android bundle, cross-origin
```

The screenshot script feeds a real audio file ("हाँ, भेज दो") into Chrome's fake microphone, so the reply really goes mic → MediaRecorder → Whisper → yes/no parser → wallet.
Results from our run are in [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md).

---

## Design (v4)

A clean, minimal interface: lots of whitespace, a precise grid, hairline borders, and 12–20px radii. Original work in this style — no third-party site's code or assets.

* **Type** (SIL OFL, subset and self-hosted in `frontend/fonts/`): **Inter** for Latin (with `-apple-system` / system-ui as fallback) and **Noto Sans Devanagari** for Hindi. Large tight headlines, generous body line-height, fine weights. Licences sit beside the fonts.
* **Palette:** near-white paper `#F7F7F8` and soft gray in light mode; true deep gray/black (`#0B0B0D` / `#161618`) in dark. One blue-violet accent `#5348E8` for primary actions. Semantic red `#C63B32` is reserved for HOLD / stop, and green `#1F7A4F` for safe — both a little quieter than before. All text pairs pass WCAG AA.
* **Icons:** a self-made 24px line set (`frontend/icons.svg`), 1.5px stroke, round caps, no emoji or icon font.
* **Motion** (CSS + Web Animations + Canvas + View Transitions, zero dependencies): smooth easing, a soft gradient mesh/glow only in the hero, a refined mic orb, staged analysis cards, scroll-reveal fades on About. `prefers-reduced-motion` turns all of it off. An inline boot script prevents a theme flash.
* **Elder-first:** tap targets of 64px or more (yes/no stay large), body text of 20px or more, everything spoken (edge-tts, falling back to Web Speech), Hindi first.

## Language and theme

* A header toggle **EN ⇄ हिं** on `/`, `/family` and `/about` (repeated in Settings) switches every UI string between Hindi and English. The dictionary is `frontend/i18n.js` (251 keys, parity is tested). The choice is stored as `localStorage.ruko.uiLang`, sets `<html lang>`, and stays Hindi-first by default. Spoken warnings and "you are safe" follow the UI language (`X-Ruko-UI-Lang`); scam analysis itself still works on Hindi, English or Hinglish audio.
* A header sun/moon toggle follows `prefers-color-scheme` on first visit, then `localStorage.ruko.theme`. Both buttons are keyboard-accessible (`aria-pressed`, `aria-label`) and ship in the Capacitor Android app, which shares this frontend.
* Lighthouse accessibility **100** on all three pages, in both light and dark themes.

## Safety rules (enforced in code, covered by regression tests)

* "आप सुरक्षित हैं" is spoken only when risk is LOW, no safety floor fired, and there is no money ask to a new payee (`pipeline.safe_to_say_safe`).
* Floors: authority + money + (urgency or secrecy) → HIGH; OTP/PIN + money → HIGH; a strong scam score with money → at least MEDIUM; a look-alike of a saved UPI → MEDIUM.
* A low-confidence clone check is never LOW. The family callback is mandatory above ₹2,000.
* The callback always goes to the **saved** contact, never to a name heard in the note.
* Silence, timeouts, unclear speech and errors never release money.

## Privacy & safety

* Consent screen (spoken + buttons) before any audio is analysed; the API refuses `/api/analyze` without consent.
* Uploaded audio is written to a private temp file only for ffmpeg decoding and **deleted immediately**; SQLite stores **only transcripts, scores and payment states** (`audio_deleted = 1` on every check).
* Fail closed: unclear speech, silence, timeouts, model errors → no money moves.
* Clearly labelled **simulated** payment hold and **simulated** callback.
* No secrets in the repo; `.env` is git-ignored; everything runs without keys.

## How Wispr Flow was used to build Ruko (build by voice)

> ✏️ *Arnav: swap these for your real dictated prompts and add 2–3 screen clips of Wispr Flow in the demo video before submitting.*

Wispr Flow is the **keyboard** for this project, not a runtime dependency — Ruko itself does not call Wispr. Prompts and docs are dictated in Hinglish into Cursor / the AI coding agents:

* **Prompts to the coding agent**, e.g. *"FastAPI mein ek mock UPI wallet state machine banao — pending, held, verifying, released, cancelled — aur release sirf tab ho jab elder ne amount read-back ke baad clear haan bola ho."*
* **The yes/no lexicon and Hindi microcopy** — speaking the phrases elders actually say (*haanji, ho, aamaam, vendaam, rok do*) was faster and more natural than typing Devanagari/Tamil.
* **Test cases by voice** — *"add a test: elder says haan before the family confirms, money must stay held."*
* **README, pitch-deck notes and the 3-minute demo script** were drafted by talking, then edited.

The point of the hackathon is the same as the product's: for people who can't or don't want to type, voice is the interface.

## Limitations (honest)

* **Payment hold and callback are simulated.** Real holds need a bank/TPAP/PSP partner (e.g. new-payee delay + DoT Financial Fraud Risk Indicator); real calls need Exotel or similar.
* **Clone detection is weak out-of-domain.** Open detectors trained on ASVspoof-style data misjudge new TTS engines, WhatsApp Opus compression and Indian-language audio. In our demo both notes are TTS; the detector scores the "genuine" one 0.75 too (correctly synthetic) and the formula still rates it LOW because there is no scam intent and the payee is the saved UPI.
* **ASR:** Whisper-small on CPU handles Hindi TTS well but will struggle with heavy dialects, very noisy rooms and long notes (only the first ~2 minutes are processed). Tamil/Bengali/Marathi UI messages and yes/no words are included, but scam keywords are deepest for Hindi/Hinglish/English. Sarvam Saaras (optional) is better for code-mix.
* **Latency:** ~7–11 s per 15 s note on an 8-core CPU (ASR and clone check run in parallel).
* **Demo samples are synthetic** (edge-tts), labelled as such; no real person's voice was used.
* **Android app:** the debug APK builds on our box, but the Android emulator would not boot there (nested KVM hung), so the APK has not been run on a device. Its web bundle was tested in Chrome from its own origin with the native code path on (cross-origin API, MediaRecorder → Whisper).
* Single-elder, single-family-contact prototype; no auth on the family dashboard (add before any real deployment).

## Repo layout

```
backend/ruko/   main.py (API) · pipeline.py · asr.py · spoof.py · scam_intent.py · llm.py · voice_intent.py
                risk.py · wallet.py · tts.py · messages.py (hi/en/ta/bn/mr) · audio.py · db.py · config.py
frontend/       index.html + app.js (elder PWA) · family.html + family.js · about.html · style.css · icons.svg
                config.js (API base) · fonts/ (OFL) · sw.js · samples/ (synthetic)
mobile/         Capacitor 8 Android app wrapping frontend/ (see mobile/README.md)
scripts/        make_samples.py · e2e_live.py · screenshots.py · mobile_web_check.py
tests/          139 fast + 6 slow pytest tests
docs/           TEST_RESULTS.md · demo-script.md
```

MIT License © 2026 Arnav Singh.
