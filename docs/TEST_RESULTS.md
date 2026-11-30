# Test results (v4 clean-minimal UI, run 30 Nov 2026 IST, 8-core CPU box, no API keys)

## pytest: 155 passed (149 fast + 6 slow real-model tests)
Same suite as v3, including `tests/test_i18n_theme.py` (10). Health now also asserts `/api/health` reports `"key not set"` for `GROQ_API_KEY` and `SARVAM_API_KEY` when no keys are present.

## Live server, real audio, every endpoint (`scripts/e2e_live.py`): 30/30 passed
Clone risk 0.938 held; genuine 0.304 released on spoken "haan"; digital arrest 0.767 held and never said "आप सुरक्षित हैं". Dashboard: 7 checks, 4 cancelled, 1 released, ₹1,21,000 "saved".

## Lighthouse 12 accessibility (both themes)
| Page | Theme | Accessibility |
|---|---|---|
| `/` | light | 100 |
| `/` | dark | 100 |
| `/family` | light | 100 |
| `/family` | dark | 100 |
| `/about` | light | 100 |
| `/about` | dark | 100 |

## Screenshots (v4)
`screenshots-ruko/v4-desktop-home-light.png`, `v4-desktop-hold-dark.png`, `v4-mobile-hindi-light.png`, `v4-about.png`. 0 console errors.

## Docker
`docker compose up` is the one-command start (port 8000, main elder screen, no `.env` or keys). Docker was **not installed** on this box, so the compose file and Dockerfile were validated by inspection and the app was run locally with the same uvicorn command the image uses. `/api/health` reports `"key not set"` for optional Groq and Sarvam keys.

---

# Test results (v3 language + theme, run 29 Nov 2026 IST, 8-core CPU box, no API keys)

## pytest: 155 passed (149 fast + 6 slow real-model tests)
The previous 145, plus `tests/test_i18n_theme.py` (10): dictionary key parity, every `data-i18n*` key exists in both languages, every page has both toggles and the no-flash boot script, Settings repeats the toggles, `X-Ruko-UI-Lang` changes warning speech, sun/moon symbols live inside the SVG sprite, and Playwright checks that theme + language persist across reload and `/family`.

## Live server, real audio, every endpoint (`scripts/e2e_live.py`): 30/30 passed
Same 30 checks as v2, against a running server with faster-whisper and the spoof model loaded. Clone risk 0.938 held; genuine 0.304 released on spoken "haan"; digital arrest 0.767 held and never said "आप सुरक्षित हैं". Dashboard: 7 checks, 4 cancelled, 1 released, ₹1,21,000 "saved".

## Lighthouse 12 accessibility (both themes)
Only the accessibility category was re-measured (the requirement for v3). All six runs scored **100**.

| Page | Theme | Accessibility |
|---|---|---|
| `/` | light | 100 |
| `/` | dark | 100 |
| `/family` | light | 100 |
| `/family` | dark | 100 |
| `/about` | light | 100 |
| `/about` | dark | 100 |

## Screenshots (v3)
`screenshots-ruko/v3-desktop-dark-hold.png`, `v3-desktop-english-light.png`, `v3-mobile-hindi-dark.png`, and `v3-mobile-hindi-dark-hold.png`. 0 console errors.

---

# Test results (v2 redesign, run 29 Nov 2026 IST, 8-core CPU box, no API keys)

## pytest: 145 passed (139 fast + 6 slow real-model tests)
`tests/test_risk.py`, `test_voice_intent.py`, `test_wallet.py`, `test_scam_intent.py`, `test_api.py`, `test_upi_spoken_patch.py`, `test_regressions.py` (34 cases), `test_e2e_audio.py` (slow: real faster-whisper + wav2vec2).

## Live server, real audio, every endpoint (`scripts/e2e_live.py`): 30/30 passed
```
PASS GET /api/health  {'asr': 'not loaded', 'spoof': 'not loaded'}
PASS POST /api/consent
PASS POST /api/setup (language)
PASS POST /api/setup/parse (spoken name+number)  राहुल, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 9
PASS POST /api/setup (save contact)
PASS GET /api/profile
PASS GET /api/samples
PASS clone note -> high risk  0.938
PASS clone note -> payment held + verifying
PASS simulated callback + family alert created
PASS family 'Maine nahi bheja' -> CANCELLED  राहुल ठीक हैं, उन्होंने यह मैसेज नहीं भेजा। पैसा नहीं गया। आप सुरक्षित हैं।
PASS GET /api/payments/{id}
PASS GET /api/tts (server TTS or 204 -> browser speech)
PASS genuine note -> low risk, asks elder with read-back  0.304
PASS POST /api/voice-reply (spoken 'haan, bhej do') -> RELEASED  हा, बेज दो.
PASS spoken 'nahi, ruko' -> CANCELLED  नहीं, रुको
PASS 15s timeout -> stays HELD
PASS 2nd unclear reply -> big tick/cross buttons
PASS POST /api/stop ('Ruko') cancels open payments
PASS noisy note -> 'Awaaz saaf nahi aayi, dobara boliye'
PASS noisy note twice -> big tick/cross
PASS POST /api/escalate (green = ask family)
PASS digital arrest clip -> HIGH, hold, amount found  0.767
PASS digital arrest clip never says 'आप सुरक्षित हैं'
PASS digital arrest: family 'not me' -> CANCELLED
PASS POST /api/payment create
PASS POST /api/payment release without elder yes -> 409
PASS POST /api/intent (Tamil aamaam)
PASS GET /api/dashboard  {'checks': 7, 'held_or_verifying': 0, 'cancelled': 4, 'released': 1, 'money_saved': 121000}
PASS frontend pages served
```

## Browser flows (Playwright + Chrome, fake mic fed a real spoken "हाँ, भेज दो")
* `scripts/screenshots.py ... mobile` (390×844) runs the whole flow and saves 17 screenshots with **0 console errors**:
  consent → language → spoken contact → home → clone (staged analysis, HOLD, ringing callback, family dashboard, cancelled/safe) → digital arrest → genuine (upload + voice "haan" → released) → noisy ×2 → buttons → family history → about → settings.
* `... desktop` (1440×900): the same 17 steps, **0 console errors**.
* `scripts/mobile_web_check.py` (the Android `www/` bundle served from its own origin, native code path on): **9/9**.
  It covers CORS, the Settings fallback, MediaRecorder → Whisper, and no console errors.
* Screenshots are in `screenshots-ruko/v2-*`.

## Lighthouse 12
| Page | Accessibility | Best practices | SEO | Performance (mobile, slow 4G sim) | Performance (desktop) |
|---|---|---|---|---|---|
| `/` | 100 | 100 | 100 | 88 | 99 |
| `/family` | 100 | 100 | 100 | 66 | 97 |
| `/about.html` | 100 | 100 | 100 | 73 | 98 |

Mobile performance is held back by about 1 MB of self-hosted fonts (Devanagari + Latin variable fonts) on a simulated slow-4G link.
CLS is 0 on `/` and `/family` (fonts use `font-display: optional` and are preloaded).

## Android
* `./gradlew assembleDebug` builds `ruko-debug.apk` (package `in.ruko.app`, targetSdk 36, RECORD_AUDIO + MODIFY_AUDIO_SETTINGS).
* The emulator hung at boot on this box (nested KVM), so the APK has **not** been run on a device.
