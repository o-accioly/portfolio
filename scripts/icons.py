"""Draw the oAccioly Faz mark and render every icon the site and the installed app use.

Usage:
    .venv/bin/python scripts/icons.py                  # icons only, no server needed
    .venv/bin/python scripts/icons.py --screenshots    # also the install-dialog screenshots
                                                       # (development server running; base URL
                                                       # as the next argument, default :8791)

The mark is a lowercase "o" (how the author signs, oAccioly) beside a channel fader with its red cap
pushed up: the console of the site reduced to the two pieces that still read at 16 px. The geometry
lives here, once, on a 64-unit grid; this script writes the SVGs and rasterises them with Chrome, so
the PNGs never drift from the vector.

Writes (all committed):
    static/brand/mark.svg              dark tile, for the admin and anywhere a fixed colour is safer
    static/brand/favicon.svg           tile that follows the system light (prefers-color-scheme)
    static/favicon.svg                 same file, at the old path other code references
    static/brand/favicon.ico           16, 32 and 48 px
    static/brand/icon-32.png           PNG favicon fallback
    static/brand/apple-touch-icon.png  180 px, full bleed (iOS rounds the corners itself)
    static/brand/icon-192.png, icon-512.png            "any": rounded tile, transparent corners
    static/brand/maskable-192.png, maskable-512.png    full bleed, mark inside the 80 % safe zone
    static/og/logo.png                 512 px square for the Organization logo in JSON-LD
    static/pwa/screenshots/*.jpg       with --screenshots: wide and narrow captures of the home page
Preview for review (not committed): .impeccable/review/icon-preview.png
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import Browser, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "static" / "brand"
SHOTS = ROOT / "static" / "pwa" / "screenshots"
REVIEW = ROOT / ".impeccable" / "review"

# Design tokens (DESIGN.md): the enamel panel in its two lights, the ink, the cream well ink and
# the red cap. No colour here that the site does not already use.
DARK = {"tile": "#0d2a30", "glyph": "#ece6d7", "track": "#051316", "cap": "#cf3a2b"}
LIGHT = {"tile": "#bfccd4", "glyph": "#0e1a22", "track": "#8fa3af", "cap": "#cf3a2b"}
WELL = "#0b2026"


def _round_rect(x: float, y: float, w: float, h: float, r: float) -> str:
    return (
        f"M{x + r:g},{y:g}H{x + w - r:g}A{r:g},{r:g} 0 0 1 {x + w:g},{y + r:g}V{y + h - r:g}"
        f"A{r:g},{r:g} 0 0 1 {x + w - r:g},{y + h:g}H{x + r:g}A{r:g},{r:g} 0 0 1 {x:g},{y + h - r:g}"
        f"V{y + r:g}A{r:g},{r:g} 0 0 1 {x + r:g},{y:g}Z"
    )


# The "o": a wide, heavy counter like the extended Anybody of the wordmark, sitting on a baseline.
BASELINE = 51
O_PATH = _round_rect(8, BASELINE - 25, 29, 25, 11.5) + _round_rect(16.5, BASELINE - 18, 12, 11, 5.5)
# The fader: a slot from the top to the baseline and the cap two thirds of the way up.
TRACK = (45, 11, 5, BASELINE - 11)
CAP = (39, 15, 17, 10)


def glyph(colours: dict[str, str], cls: str = "") -> str:
    """The mark without its tile, in the 64-unit grid."""
    tx, ty, tw, th = TRACK
    cx, cy, cw, ch = CAP
    c = (lambda part: f' class="{part}"') if cls else (lambda part: f' fill="{colours[part]}"')
    return (
        f'<rect{c("track")} x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="2.5"/>'
        f'<path{c("glyph")} fill-rule="evenodd" d="{O_PATH}"/>'
        f'<rect{c("cap")} x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="2.5"/>'
    )


def tile_svg(colours: dict[str, str], radius: float = 14) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" rx="{radius:g}" fill="{colours["tile"]}"/>{glyph(colours)}</svg>\n'
    )


def favicon_svg() -> str:
    """One file for the browser tab: the light panel by day, the petrol panel at night."""
    style = (
        f".tile{{fill:{LIGHT['tile']}}}.glyph{{fill:{LIGHT['glyph']}}}.track{{fill:{LIGHT['track']}}}"
        f".cap{{fill:{LIGHT['cap']}}}"
        "@media (prefers-color-scheme:dark){"
        f".tile{{fill:{DARK['tile']}}}.glyph{{fill:{DARK['glyph']}}}.track{{fill:{DARK['track']}}}}}"
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f"<style>{style}</style>"
        f'<rect class="tile" width="64" height="64" rx="14"/>{glyph(DARK, cls="on")}</svg>\n'
    )


def full_bleed_svg(colours: dict[str, str], scale: float) -> str:
    """Square background to the edge, mark scaled about the centre (maskable, apple, logo)."""
    offset = 32 * (1 - scale)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" fill="{colours["tile"]}"/>'
        f'<g transform="translate({offset:g} {offset:g}) scale({scale:g})">{glyph(colours)}</g></svg>\n'
    )


def render(browser: Browser, svg: str, size: int, scheme: str = "light") -> Image.Image:
    page = browser.new_page(viewport={"width": size, "height": size}, color_scheme=scheme)
    page.set_content(
        f"<style>html,body{{margin:0;background:transparent}}svg{{display:block;width:{size}px;height:{size}px}}</style>{svg}"
    )
    data = page.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": size, "height": size})
    page.close()
    return Image.open(io.BytesIO(data)).convert("RGBA")


def save_png(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, optimize=True)
    print(f"{path.relative_to(ROOT)}  {image.width}×{image.height}  {path.stat().st_size // 1024 or 1} KB")


def icons(browser: Browser) -> None:
    BRAND.mkdir(parents=True, exist_ok=True)
    dark_tile = tile_svg(DARK)
    for path, text in (
        (BRAND / "mark.svg", dark_tile),
        (BRAND / "favicon.svg", favicon_svg()),
        (ROOT / "static" / "favicon.svg", favicon_svg()),
    ):
        path.write_text(text, encoding="utf-8")
        print(f"{path.relative_to(ROOT)}  {len(text)} B")

    # "any" icons keep the rounded tile; the corners stay transparent.
    for size in (32, 192, 512):
        save_png(render(browser, dark_tile, size), BRAND / f"icon-{size}.png")
    # Maskable: the platform crops to its own shape; the mark stays inside the central 80 % circle.
    for size in (192, 512):
        save_png(render(browser, full_bleed_svg(DARK, 0.74), size), BRAND / f"maskable-{size}.png")
    save_png(render(browser, full_bleed_svg(DARK, 0.86), 180), BRAND / "apple-touch-icon.png")
    save_png(render(browser, full_bleed_svg(DARK, 0.8), 512), ROOT / "static" / "og" / "logo.png")

    # favicon.ico: each size drawn at its own size, not scaled down from a large one.
    frames = [render(browser, dark_tile, size) for size in (16, 32, 48)]
    ico = BRAND / "favicon.ico"
    frames[-1].save(ico, format="ICO", sizes=[(f.width, f.height) for f in frames], append_images=frames[:-1])
    print(f"{ico.relative_to(ROOT)}  16/32/48  {ico.stat().st_size // 1024 or 1} KB")


def preview(browser: Browser) -> None:
    """A sheet for the author: the mark at every size it ships, on light and dark browser chrome."""
    REVIEW.mkdir(parents=True, exist_ok=True)
    fav = favicon_svg()
    rows = ""
    for scheme, chrome, text in (("light", "#dee1e6", "#202124"), ("dark", "#202124", "#e8eaed")):
        sizes = "".join(
            f'<div class="cell"><div style="width:{s}px;height:{s}px">{fav}</div><span>{s}</span></div>'
            for s in (16, 24, 32, 48, 64, 128)
        )
        tab = (
            f'<div class="tab" style="background:{chrome};color:{text}">'
            f'<div style="width:16px;height:16px">{fav}</div>Gabriel Accioly · oAccioly Faz</div>'
        )
        rows += f'<section data-scheme="{scheme}"><h2>{scheme}</h2><div class="row">{sizes}{tab}</div></section>'
    phone = "".join(
        f'<div class="cell"><img src="data:image/svg+xml;utf8,{full_bleed_svg(DARK, 0.74).replace(chr(34), chr(39)).replace("#", "%23")}" '
        f'style="width:{s}px;height:{s}px;border-radius:{radius}"><span>{label}</span></div>'
        for s, radius, label in (
            (96, "50%", "maskable, círculo"),
            (96, "24%", "maskable, squircle"),
            (96, "0", "maskable, cheio"),
        )
    )
    html = f"""<style>
      body{{margin:0;padding:24px;font:13px system-ui;background:#fff;color:#111}}
      h2{{font-size:12px;text-transform:uppercase;letter-spacing:.08em;margin:18px 0 8px}}
      .row{{display:flex;gap:18px;align-items:end;flex-wrap:wrap}}
      .cell{{display:grid;justify-items:center;gap:6px}} .cell span{{font-size:11px;color:#666}}
      .cell svg,.tab svg{{display:block;width:100%;height:100%}}
      .tab{{display:flex;gap:8px;align-items:center;padding:8px 14px;border-radius:8px 8px 0 0;font-size:12px}}
      .big{{display:flex;gap:24px;align-items:end;margin-top:18px}}
    </style>
    {rows}
    <h2>App instalado</h2><div class="big">{phone}
      <div class="cell"><div style="width:192px;height:192px">{tile_svg(DARK)}</div><span>192, any</span></div>
      <div class="cell"><div style="width:192px;height:192px">{tile_svg(LIGHT)}</div><span>luz acesa</span></div>
    </div>"""
    for scheme in ("light", "dark"):
        page = browser.new_page(viewport={"width": 900, "height": 560}, color_scheme=scheme)
        body = html.replace("<section", "<section hidden").replace(
            f'<section hidden data-scheme="{scheme}"', "<section"
        )
        page.set_content(body)
        target = REVIEW / f"icon-preview-{scheme}.png"
        page.screenshot(path=target, full_page=True)
        page.close()
        print(f"{target.relative_to(ROOT)}")


def screenshots(browser: Browser, base: str) -> None:
    """Install-dialog screenshots: the home page as a visitor first sees it, wide and narrow."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    for name, width, height, mobile in (("wide", 1280, 800, False), ("narrow", 390, 844, True)):
        context = browser.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=1,
            is_mobile=mobile,
            has_touch=mobile,
            reduced_motion="reduce",
            color_scheme="dark",
            locale="pt-BR",
            # The capture hides the overlays with a style tag, which the strict CSP would refuse.
            bypass_csp=True,
            service_workers="block",
        )
        page = context.new_page()
        page.goto(f"{base}/pt-br/", wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        # The capture shows the site, not the cookie question or the install prompt.
        page.add_style_tag(
            content=".consent,.pwa-notice,.pwa-install,.presence,[data-presence]{display:none!important}"
        )
        page.wait_for_timeout(400)
        target = SHOTS / f"{name}-home.jpg"
        page.screenshot(path=target, type="jpeg", quality=82)
        print(f"{target.relative_to(ROOT)}  {width}×{height}  {target.stat().st_size // 1024} KB")
        context.close()


def main() -> None:
    args = sys.argv[1:]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        icons(browser)
        preview(browser)
        if "--screenshots" in args:
            rest = [arg for arg in args if not arg.startswith("--")]
            screenshots(browser, rest[0] if rest else "http://localhost:8791")
        browser.close()


if __name__ == "__main__":
    main()
