"""UI language coverage and theme/language persistence (no models needed)."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ruko.main import app

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"

I18N_RE = re.compile(r"window\.RUKO_I18N\s*=\s*(\{.*?\n\});", re.S)
DATA_I18N_RE = re.compile(r"""data-i18n(?:-html|-aria|-placeholder|-title)?=["']([^"']+)["']""")


def load_i18n() -> dict:
    src = (FRONT / "i18n.js").read_text(encoding="utf-8")
    m = I18N_RE.search(src)
    assert m, "RUKO_I18N dictionary not found in frontend/i18n.js"
    return json.loads(m.group(1))


def test_i18n_key_parity():
    data = load_i18n()
    hi, en = set(data["hi"]), set(data["en"])
    assert hi, "Hindi dictionary is empty"
    assert hi == en, f"missing in en: {sorted(hi - en)}; missing in hi: {sorted(en - hi)}"
    empty = [f"{lang}:{k}" for lang, pack in data.items() for k, v in pack.items() if not str(v).strip()]
    assert not empty, f"empty strings: {empty}"


@pytest.mark.parametrize("page", ["index.html", "family.html", "about.html"])
def test_html_i18n_keys_exist(page):
    data = load_i18n()
    html = (FRONT / page).read_text(encoding="utf-8")
    keys = DATA_I18N_RE.findall(html)
    assert keys, f"no data-i18n attributes in {page}"
    missing = sorted({k for k in keys if k not in data["hi"]})
    assert not missing, f"{page} references missing keys: {missing}"


def test_pages_have_toggles_and_boot_script():
    for page in ("index.html", "family.html", "about.html"):
        html = (FRONT / page).read_text(encoding="utf-8")
        assert 'class="tog tog-lang"' in html, page
        assert 'class="tog tog-theme"' in html, page
        assert "ruko.theme" in html and "ruko.uiLang" in html, page
        assert 'prefers-color-scheme: dark' in html, page
        assert "icons.svg#sun" in html and "icons.svg#moon" in html, page
        assert "EN" in html and "हिं" in html, page


def test_index_settings_repeats_toggles():
    html = (FRONT / "index.html").read_text(encoding="utf-8")
    assert html.count('class="tog tog-lang"') >= 2
    assert html.count('class="tog tog-theme"') >= 2
    assert "s-settings" in html


def test_static_api_still_mentions_brand():
    c = TestClient(app)
    assert "Ruko" in c.get("/").text
    assert "Family" in c.get("/family").text
    assert c.get("/app.js").status_code == 200
    assert c.get("/i18n.js").status_code == 200
    assert c.get("/prefs.js").status_code == 200


def test_ui_lang_header_changes_warning_language(client):
    """A Hindi scam script is still analysed; the warning is spoken in the UI language."""
    text = (
        "नमस्ते, मैं सीबीआई से इंस्पेक्टर शर्मा बोल रहा हूँ। आपके आधार पर केस है।"
        " एक लाख रुपये तुरंत rajesh.verma@ybl पर भेजिए, किसी को मत बताइए।"
    )
    hi = client.post("/api/analyze", data={"transcript": text, "source": "text"}, headers={"X-Ruko-UI-Lang": "hi"}).json()
    en = client.post("/api/analyze", data={"transcript": text, "source": "text"}, headers={"X-Ruko-UI-Lang": "en"}).json()
    assert hi["check"]["level"] == "high"
    assert en["check"]["level"] == "high"
    assert hi["speech"]["lang"] == "hi"
    assert en["speech"]["lang"] == "en"
    assert "रुको" in hi["speech"]["text"] or "पैसा" in hi["speech"]["text"]
    assert re.search(r"\b(hold|money|safe|stop|send|call|family)\b", en["speech"]["text"], re.I)


CHROME = next((p for p in ("/usr/bin/google-chrome", "/usr/bin/chromium") if Path(p).exists()), None)


@pytest.mark.skipif(not CHROME, reason="Google Chrome not installed")
def test_theme_and_language_persist(fresh_db):
    """Click the header toggles, reload, and both choices must still be applied (and shared with /family)."""
    import socket, time, uvicorn
    from playwright.sync_api import sync_playwright

    sock = socket.socket(); sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]; sock.close()
    server = uvicorn.Server(uvicorn.Config("ruko.main:app", host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(80):
        if server.started:
            break
        time.sleep(0.1)
    assert server.started, "uvicorn did not start"
    url = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--headless=new", "--no-sandbox"])
            page = browser.new_page()
            page.goto(f"{url}/?mute=1&nosw=1")
            page.wait_for_selector(".mast .tog-lang")
            page.evaluate("() => { localStorage.setItem('ruko.theme','light'); localStorage.setItem('ruko.uiLang','hi'); }")
            page.reload()
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme')==='light' && document.documentElement.getAttribute('data-lang')==='hi'")
            page.locator(".mast .tog-theme").click()
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme')==='dark'")
            page.locator(".mast .tog-lang").click()
            page.wait_for_function("() => document.documentElement.getAttribute('data-lang')==='en'")
            page.wait_for_function("() => document.body.innerText.includes('Hello') || document.body.innerText.includes('permission')")
            assert page.evaluate("document.documentElement.getAttribute('aria-pressed') || document.querySelector('.mast .tog-theme').getAttribute('aria-pressed')") == "true"
            assert page.evaluate("document.querySelector('.mast .tog-lang').getAttribute('aria-pressed')") == "true"
            page.reload()
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme')==='dark' && document.documentElement.getAttribute('data-lang')==='en'")
            assert page.evaluate("localStorage.getItem('ruko.theme')") == "dark"
            assert page.evaluate("localStorage.getItem('ruko.uiLang')") == "en"
            page.goto(f"{url}/family?mute=1&nosw=1")
            page.wait_for_selector(".mast .tog-lang")
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme')==='dark' && document.documentElement.getAttribute('data-lang')==='en'")
            assert "last word" in page.inner_text("h1").lower() or "you" in page.inner_text("h1").lower()
            browser.close()
    finally:
        server.should_exit = True


def test_icon_sprite_contains_toggles():
    svg = (ROOT / "frontend/icons.svg").read_text()
    close = svg.rfind("</svg>")
    assert close > 0
    for name in ("sun", "moon"):
        i = svg.find(f'id="{name}"')
        assert 0 < i < close, f"{name} missing or outside the SVG sprite"
