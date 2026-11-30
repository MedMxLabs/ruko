"""Drive the app headless (Playwright + Chrome) through the whole flow and save v2 screenshots.
    python scripts/screenshots.py http://127.0.0.1:8000 screenshots-ruko mobile|desktop
The server must be running on a FRESH database (so the consent screen shows).
The reply mic is fed a real audio file through Chrome's fake microphone (--use-file-for-fake-audio-capture).
Exits non-zero if the page logs any console error or uncaught exception."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "screenshots-ruko").resolve()
VP = sys.argv[3] if len(sys.argv) > 3 else "mobile"
SIZE = {"mobile": {"width": 390, "height": 844}, "desktop": {"width": 1440, "height": 900}}[VP]
OUT.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parents[1]
haan_wav = Path(tempfile.gettempdir()) / "ruko_haan_mic.wav"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ROOT / "frontend/samples/elder_haan.ogg"), "-ar", "48000",
                "-ac", "1", "-af", "apad=pad_dur=4", str(haan_wav)], check=True)
shots, errors = [], []


def snap(page, name, full=True):
    path = OUT / f"v2-{VP}-{len(shots) + 1:02d}-{name}.png"
    page.wait_for_timeout(350)
    page.screenshot(path=str(path), full_page=full)
    shots.append(path)
    print("saved", path)


def watch(pg, tag):
    pg.on("console", lambda m: m.type == "error" and errors.append(f"[{tag}] console: {m.text}"))
    pg.on("pageerror", lambda e: errors.append(f"[{tag}] pageerror: {e}"))


with sync_playwright() as p:
    exe = next((x for x in ["/usr/bin/google-chrome", "/usr/bin/chromium"] if Path(x).exists()), None)
    browser = p.chromium.launch(executable_path=exe, args=[
        "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
        f"--use-file-for-fake-audio-capture={haan_wav}", "--autoplay-policy=no-user-gesture-required"])
    ctx = browser.new_context(viewport=SIZE, device_scale_factor=2 if VP == "mobile" else 1, locale="hi-IN",
                              permissions=["microphone"], is_mobile=VP == "mobile", has_touch=VP == "mobile")
    page = ctx.new_page(); watch(page, "app")
    page.goto(f"{BASE}/?mute=1&nosw=1&record=1")
    page.wait_for_selector("#s-consent.on")
    page.evaluate("document.fonts.ready")
    snap(page, "consent")
    page.click("#consentYes")
    page.wait_for_selector("#s-lang.on")
    snap(page, "language")
    page.click("#langButtons button:first-child")
    page.wait_for_selector("#s-contact.on")
    page.click("#contactDemo")  # synthetic voice says "Rahul, 98765 43210" -> real Whisper -> digit read-back
    page.wait_for_selector("#contactConfirm.on", timeout=120000)
    snap(page, "contact-readback")
    page.click("#contactYes")
    page.wait_for_selector("#s-home.on")
    page.evaluate("fetch('/api/setup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({contact_upi:'rahul@okaxis'})})")
    page.wait_for_timeout(600)
    snap(page, "home-orb", full=False)

    # --- cloned emergency: one tap demo (family dashboard open in a second tab, polling every 2 s)
    fam = ctx.new_page(); watch(fam, "family")
    fam.goto(f"{BASE}/family")
    page.bring_to_front()
    page.click("[data-sample=clone_20000]")
    page.wait_for_selector("#s-busy.on #steps li.active", timeout=20000)
    page.wait_for_timeout(1900)
    snap(page, "analysis-staged", full=False)
    page.wait_for_selector("#s-result.on #statusBox.red", timeout=180000)
    page.wait_for_timeout(900)
    snap(page, "hold-red", full=False)
    page.wait_for_selector("#familyCard:not([hidden])")
    page.locator("#familyCard").scroll_into_view_if_needed()
    snap(page, "family-callback-ringing", full=VP == "desktop")
    fam.bring_to_front()
    fam.wait_for_selector("#open .ticket button", timeout=20000)
    snap(fam, "family-dashboard-alert")
    page.bring_to_front()
    page.wait_for_selector("#statusBox.green", timeout=60000)  # demo: family taps 'Maine nahi bheja'
    page.wait_for_timeout(1200)
    snap(page, "clone-cancelled-safe", full=False)

    # --- digital-arrest scam: HIGH, red, never "surakshit" while held
    page.click("#backHome")
    page.click("[data-sample=digital_arrest_1lakh]")
    page.wait_for_selector("#s-result.on #statusBox.red", timeout=180000)
    page.wait_for_timeout(900)
    snap(page, "digital-arrest-held")
    page.wait_for_selector("#statusBox.green", timeout=60000)

    # --- genuine: upload the note, then answer by the (fake) microphone with a real spoken "haan, bhej do"
    page.click("#backHome")
    page.set_input_files("#fileInput", str(ROOT / "frontend/samples/genuine_500.ogg"))
    page.wait_for_selector("#s-result.on #replyMic:not([hidden])", timeout=180000)
    page.wait_for_timeout(2200)
    snap(page, "genuine-ask-readback")
    page.click("#replyMic")
    page.wait_for_selector("#statusBox.green", timeout=120000)
    page.wait_for_timeout(1200)
    snap(page, "genuine-released-safe", full=False)

    # --- noisy note twice -> big tick/cross
    page.click("#backHome")
    page.click("[data-sample=noisy_unclear]")
    page.wait_for_selector("#bigButtons.on", timeout=240000)
    page.wait_for_timeout(600)
    snap(page, "noisy-unclear-buttons")
    page.click("#bigYes")
    page.wait_for_timeout(1000)

    fam.bring_to_front()
    fam.reload()
    fam.wait_for_selector("#checks tr", timeout=20000)
    fam.wait_for_timeout(1500)
    snap(fam, "family-dashboard-history")

    ab = ctx.new_page(); watch(ab, "about")
    ab.goto(f"{BASE}/about.html")
    ab.evaluate("document.fonts.ready")
    ab.wait_for_timeout(1800)
    snap(ab, "about-hero", full=False)
    ab.evaluate("document.querySelectorAll('.reveal').forEach(e=>e.classList.add('in'))")
    snap(ab, "about-full")

    page.bring_to_front()
    page.click("#backHome")
    page.click("#openSettings")
    page.wait_for_selector("#s-settings.on")
    snap(page, "settings-server", full=False)
    browser.close()
print(f"{len(shots)} screenshots in {OUT}")
if errors:
    print("CONSOLE ERRORS:\n" + "\n".join(errors)); sys.exit(1)
print("console errors: 0")
