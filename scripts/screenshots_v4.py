"""v4 shots: desktop home light, desktop hold dark, mobile Hindi light, about.
   python scripts/screenshots_v4.py http://127.0.0.1:8000 screenshots-ruko
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "screenshots-ruko").resolve()
OUT.mkdir(parents=True, exist_ok=True)
errors = []


def watch(pg, tag):
    pg.on("console", lambda m: m.type == "error" and errors.append(f"[{tag}] console: {m.text}"))
    pg.on("pageerror", lambda e: errors.append(f"[{tag}] pageerror: {e}"))


def api(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"} if body else {},
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def ensure_setup():
    prof = api("/api/profile")
    if not prof.get("consented"):
        api("/api/consent", {"agree": True})
    if not prof.get("setup_done"):
        api("/api/setup", {"language": "hi", "contact_name": "Rahul",
                           "contact_phone": "9876543210", "contact_upi": "rahul@okaxis"})


def launch(p, width, height, mobile=False):
    exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium") if Path(x).exists()), None)
    browser = p.chromium.launch(executable_path=exe, args=["--autoplay-policy=no-user-gesture-required", "--no-sandbox"])
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2 if mobile else 1,
        locale="hi-IN",
        is_mobile=mobile,
        has_touch=mobile,
    )
    return browser, ctx


def goto_home(page, theme, ui):
    page.goto(f"{BASE}/?mute=1&nosw=1&theme={theme}&ui={ui}")
    page.wait_for_selector("#s-home.on", timeout=20000)
    page.evaluate("document.fonts.ready")
    page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === '%s'" % theme)
    page.wait_for_function("() => document.documentElement.getAttribute('data-lang') === '%s'" % ui)
    page.wait_for_timeout(600)


ensure_setup()

with sync_playwright() as p:
    browser, ctx = launch(p, 1440, 900)
    page = ctx.new_page(); watch(page, "desk-home-light")
    goto_home(page, "light", "hi")
    path = OUT / "v4-desktop-home-light.png"
    page.screenshot(path=str(path), full_page=False)
    print("saved", path, path.stat().st_size)
    browser.close()

    browser, ctx = launch(p, 1440, 900)
    page = ctx.new_page(); watch(page, "desk-hold-dark")
    goto_home(page, "dark", "hi")
    page.click("[data-sample=clone_20000]")
    page.wait_for_selector("#s-result.on #statusBox.red", timeout=180000)
    page.wait_for_timeout(1200)
    path = OUT / "v4-desktop-hold-dark.png"
    page.screenshot(path=str(path), full_page=False)
    print("saved", path, path.stat().st_size)
    browser.close()

    browser, ctx = launch(p, 390, 844, mobile=True)
    page = ctx.new_page(); watch(page, "mob-hi-light")
    goto_home(page, "light", "hi")
    path = OUT / "v4-mobile-hindi-light.png"
    page.screenshot(path=str(path), full_page=False)
    print("saved", path, path.stat().st_size)
    browser.close()

    browser, ctx = launch(p, 1440, 900)
    page = ctx.new_page(); watch(page, "about")
    page.goto(f"{BASE}/about?mute=1&nosw=1&theme=light&ui=hi")
    page.wait_for_selector("#h-hero")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(700)
    path = OUT / "v4-about.png"
    page.screenshot(path=str(path), full_page=False)
    print("saved", path, path.stat().st_size)
    browser.close()

if errors:
    print("CONSOLE ERRORS:\n" + "\n".join(errors))
    sys.exit(1)
print("console errors: 0")
