"""Render Ruko's launcher icons + splash screens for Android from our own SVG/HTML (no third-party art).
   python assets-src/make_icons.py   (needs playwright + Chrome, Pillow)"""
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "android/app/src/main/res"
FONTS = (ROOT.parent / "frontend/fonts").as_uri()
HAND = ('<g fill="none" stroke="{c}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M8.2 11.4V5.1a1.55 1.55 0 0 1 3.1 0v5.6"/><path d="M11.3 10.4V3.7a1.55 1.55 0 0 1 3.1 0v6.9"/>'
        '<path d="M14.4 10.9V5.2a1.55 1.55 0 0 1 3.1 0v7.4"/>'
        '<path d="M17.5 12.4v-2a1.5 1.5 0 0 1 3 0v4.1c0 4-3.2 7.3-7.2 7.3h-.9c-2.4 0-4.3-1-5.6-3.1L4 13.9a1.6 1.6 0 0 1 2.6-1.8l1.6 2.1"/></g>')
RED, CREAM = "#B3261E", "#F6EFE3"


def svg_icon(size, round_=False, bg=True, scale=0.62):
    hand = HAND.format(c=CREAM)
    inner = size * scale
    off = (size - inner) / 2
    shape = (f'<circle cx="{size/2}" cy="{size/2}" r="{size/2}" fill="{RED}"/>' if round_ else
             f'<rect width="{size}" height="{size}" rx="{size*0.22}" fill="{RED}"/>') if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">{shape}'
            f'<g transform="translate({off} {off}) scale({inner/24})">{hand}</g></svg>')


def render(page, html, w, h, out, transparent=True):
    page.set_viewport_size({"width": w, "height": h})
    page.set_content(f"<html><body style='margin:0;background:transparent'>{html}</body></html>")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(100)
    page.screenshot(path=str(out), omit_background=transparent, clip={"x": 0, "y": 0, "width": w, "height": h})


def splash_html(w, h):
    m = min(w, h)
    return f"""<style>@font-face{{font-family:D;src:url('{FONTS}/noto-serif-deva-var.woff2')}}
    @font-face{{font-family:M;src:url('{FONTS}/mukta-semibold.woff2')}}</style>
    <div style="width:{w}px;height:{h}px;background:#F4EDE0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:{m*0.02}px">
      <div style="font:800 {m*0.16}px/1 D;color:{RED}">रुको</div>
      <div style="font:600 {m*0.035}px/1 M;color:#62574A;letter-spacing:.04em">पहले confirm करो</div></div>"""


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page()
    for d, s in {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}.items():
        folder = RES / f"mipmap-{d}"
        render(pg, svg_icon(s), s, s, folder / "ic_launcher.png")
        render(pg, svg_icon(s, round_=True), s, s, folder / "ic_launcher_round.png")
        fg = int(s * 108 / 48)
        render(pg, svg_icon(fg, bg=False, scale=0.40), fg, fg, folder / "ic_launcher_foreground.png")
    for f in RES.glob("drawable*/splash.png"):
        w, h = Image.open(f).size
        render(pg, splash_html(w, h), w, h, f, transparent=False)
    render(pg, svg_icon(1024), 1024, 1024, ROOT / "assets-src/icon-1024.png")
    b.close()
(RES / "values/ic_launcher_background.xml").write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n    <color name="ic_launcher_background">#B3261E</color>\n</resources>\n')
print("icons + splash written")
