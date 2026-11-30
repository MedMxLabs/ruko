"""Test the Android app's web bundle (mobile/www) the way the WebView runs it: served from its OWN origin,
calling the Ruko API cross-origin (CORS), with RUKO_NATIVE=true (so it records audio for Whisper instead of
using browser speech recognition). Also checks the "server not reachable -> Settings" path.
    python scripts/mobile_web_check.py http://127.0.0.1:8791 http://127.0.0.1:8765 screenshots-ruko"""
import subprocess, sys, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

WWW, API, OUT = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
ROOT = Path(__file__).resolve().parents[1]
wav = Path(tempfile.gettempdir()) / "ruko_haan_mic.wav"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ROOT / "frontend/samples/elder_haan.ogg"), "-ar", "48000", "-ac", "1",
                "-af", "apad=pad_dur=4", str(wav)], check=True)
errors, checks = [], []
def ok(name, cond):
    checks.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                          f"--use-file-for-fake-audio-capture={wav}", "--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, permissions=["microphone"])
    pg = ctx.new_page()
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.on("pageerror", lambda e: errors.append(str(e)))
    # 1) default server (10.0.2.2, the emulator host) is unreachable here -> app must fall back to Settings
    pg.goto(f"{WWW}/index.html?mute=1")
    pg.wait_for_selector("#s-settings.on", timeout=20000)
    ok("unreachable default server -> Settings screen", pg.is_visible("#apiBase"))
    ok("native flag on (no SpeechRecognition path)", pg.evaluate("window.RUKO_NATIVE === true"))
    errors.clear()   # the failed request to 10.0.2.2 is expected
    pg.fill("#apiBase", API); pg.click("#apiSave")
    pg.wait_for_selector("#s-consent.on, #s-home.on, #s-contact.on", timeout=20000)
    ok("server saved in localStorage", pg.evaluate("localStorage.getItem('ruko.api')") == API)
    if pg.is_visible("#consentYes"):
        pg.click("#consentYes"); pg.wait_for_selector("#s-lang.on"); pg.click("#langButtons button:first-child")
        pg.wait_for_selector("#s-contact.on"); pg.click("#contactDemo")
        pg.wait_for_selector("#contactConfirm.on", timeout=120000); pg.click("#contactYes")
    pg.wait_for_selector("#s-home.on", timeout=20000)
    ok("samples listed from API", pg.locator("#sampleList button").count() == 4)
    pg.click("[data-sample=clone_20000]")
    pg.wait_for_selector("#s-result.on #statusBox.red", timeout=180000)
    ok("clone -> HOLD (red) over CORS", True)
    pg.wait_for_selector("#statusBox.green", timeout=60000)
    ok("family not_me -> cancelled (green)", "सुरक्षित" in pg.inner_text("#statusTitle"))
    pg.screenshot(path=str(OUT / "v2-android-bundle-cancelled.png"))
    pg.click("#backHome")
    pg.set_input_files("#fileInput", str(ROOT / "frontend/samples/genuine_500.ogg"))
    pg.wait_for_selector("#s-result.on #replyMic:not([hidden])", timeout=180000)
    pg.click("#replyMic")  # records 6 s from the (fake) mic -> server Whisper hears "haan, bhej do"
    pg.wait_for_selector("#statusBox.green", timeout=120000)
    ok("genuine -> recorded 'haan' via MediaRecorder -> released", "released" in pg.text_content("#details").lower())
    pg.screenshot(path=str(OUT / "v2-android-bundle-released.png"))
    fam = ctx.new_page(); fam.on("console", lambda m: m.type == "error" and errors.append("family: " + m.text))
    fam.goto(f"{WWW}/family.html"); fam.wait_for_selector("#checks tr", timeout=20000)
    ok("family dashboard works cross-origin", fam.locator("#checks tr").count() >= 2)
    b.close()
ok("no console errors after server configured", not errors)
if errors: print("\n".join(errors))
print(f"{sum(c for _, c in checks)}/{len(checks)} mobile-bundle checks passed")
sys.exit(0 if all(c for _, c in checks) else 1)
