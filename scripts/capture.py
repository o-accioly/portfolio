"""Capture public pages of each project at five device sizes.

Usage:
    .venv/bin/python scripts/capture.py                 # every project
    .venv/bin/python scripts/capture.py diapasao duetto # only these slugs
    .venv/bin/python scripts/capture.py --force duetto  # replace what is already on disk
    .venv/bin/python scripts/capture.py --manifest      # only rebuild manifest.json

Output: static/shots/<slug>/<device>-<page>.webp (first viewport) and
        static/shots/<slug>/<device>-<page>-full.webp (scrolled page, capped); `manifest.json`
        describes them, with a note per image (`sources`) saying where it came from.

Only public URLs are listed here. Screens behind a login come from a demonstration environment
and follow the same names (see README > Prints); `capture_page` and `new_context` can be imported
by a one-off script that drives such an environment.
"""

from __future__ import annotations

import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "shots"
MANIFEST = OUT / "manifest.json"

# name -> (viewport width, viewport height, device scale factor, mobile?)
DEVICES: dict[str, tuple[int, int, float, bool]] = {
    "ultrawide": (2560, 1080, 1, False),
    "desktop": (1920, 1080, 1, False),
    "laptop": (1440, 900, 1, False),
    "tablet": (820, 1180, 1.5, True),
    "phone": (390, 844, 2, True),
}

# slug -> {page name: url}. "home" is the project's cover; the other pages are what the
# monitor navigates to after it (in this order), so they only need the scrolled capture.
SITES: dict[str, dict[str, str]] = {
    "diapasao": {
        "home": "https://diapasao.com/",
        "crm": "https://diapasao.com/crm/",
        "loja": "https://diapasao.com/loja-virtual/",
        "assistente": "https://diapasao.com/assistente-de-ia/",
    },
    "trx-energia": {
        "home": "https://www.trxenergia.com.br/",
        "manutencao": "https://www.trxenergia.com.br/pagina/manutencao-de-geradores/",
        "visita": "https://www.trxenergia.com.br/pagina/visita-tecnica/",
    },
    "kayadoc": {
        "home": "https://kayadoc.com.br/",
        "funcionalidades": "https://kayadoc.com.br/recursos/",
        "planos": "https://kayadoc.com.br/planos/",
    },
    "kaya-board": {"home": "https://kayabiz.com/"},
    "kayaeducation": {"home": "https://kayaeducation.com.br/"},
    "kayamind": {
        "home": "https://kayamind.com/",
        "relatorios": "https://kayamind.com/relatorios/",
    },
    "duetto": {
        "home": "https://duettomusical.com.br/",
        "categoria": "https://duettomusical.com.br/categoria/mesa-de-som/",
    },
    "optimum": {
        "home": "https://optimumcapital.com.br/",
        "documentos": "https://optimumcapital.com.br/documentos/",
        "calculadora": "https://optimumcapital.com.br/calculadora/",
    },
    "explorando-gramado": {
        "home": "https://explorandogramado.diapasao.com/",
        "roteiros": "https://explorandogramado.diapasao.com/pagina/roteiros/",
        "transfers": "https://explorandogramado.diapasao.com/pagina/transfers/",
        "passeio": "https://explorandogramado.diapasao.com/produto/matria-parque-das-flores/",
        "busca": "https://explorandogramado.diapasao.com/busca/?q=matria",
        "diario": "https://explorandogramado.diapasao.com/blog/",
        "hospedagem": "https://explorandogramado.diapasao.com/blog/gramado-ou-canela/",
    },
}

# Page order of the projects captured (partly) by hand from a demonstration environment; it wins
# over SITES.
# Their screens come from local demonstrations with fictional companies (docs/content.md).
DEMO_ORDER: dict[str, list[str]] = {
    "diapasao": ["home", "crm", "loja", "assistente", "locacao", "prospeccao"],
    "kayadoc": ["home", "agenda", "indicadores", "funcionalidades", "planos"],
    "kayamind": ["home", "relatorios"],
    "desbravador": ["home", "extrator", "execucoes", "dados", "caixa-de-entrada", "assistente"],
    "kaya-board": ["home", "panorama", "sabo", "ambiente", "precos", "console", "eventos"],
    "kayaeducation": ["home", "sala-ao-vivo", "aluno", "aula", "trilha", "painel", "engajamento", "conteudo"],
    "kaya-flash": ["home", "videos", "busca", "anuarios"],
    "sabo": ["home", "consultas", "custo"],
    "standup": ["home", "reuniao", "transcricao", "operacional", "daily", "ata"],
    "zipzap": ["home", "conversas", "instancia", "webhooks"],
}

# Order of the "inside" gallery (recordings and stills); names not listed follow, alphabetically.
INSIDE_ORDER: dict[str, list[str]] = {
    "diapasao": ["pdv", "locacao", "prospeccao", "atendimento", "crm", "produtos", "fatura", "mercadolivre", "loja"],
    "kayadoc": ["agenda", "prontuario", "indicadores", "landing"],
    "kaya-board": ["painel", "sabo", "filtro", "backstage", "landing"],
    "kayaeducation": ["sala-ao-vivo", "metricas", "aula", "landing"],
    "kayamind": ["consultoria", "landing"],
    "duetto": ["guitarras", "produto"],
    "optimum": ["simulacao"],
    "kaya-flash": ["vertical", "feed", "busca", "acervo"],
    "explorando-gramado": ["landing", "catalogo", "diario"],
    "kaya-receitas": ["receita-3d", "vitamina", "forno"],
    "standup": ["reuniao", "transcricao", "daily"],
}

# The page that best illustrates the product in a device. Unlisted projects open on home.
FEATURED_PAGES: dict[str, list[str]] = {
    "diapasao": ["pdv", "entrega-propria", "crm"],
    "kayadoc": ["agenda", "prontuario", "funcionalidades"],
    "kayaeducation": ["sala-ao-vivo", "metricas", "aula"],
    "kayamind": ["consultoria", "relatorios"],
    "kaya-flash": ["videos", "home"],
    "kaya-board": ["profissionais", "panorama"],
    "kaya-receitas": ["modelagem", "receita-3d"],
    "desbravador": ["extrator"],
    "standup": ["reuniao", "daily"],
    "duetto": ["guitarras", "categoria"],
    "trx-energia": ["visita"],
    "zipzap": ["conversas"],
    "optimum": ["comparativo"],
    "sabo": ["consultas"],
}

# Per project, what a capture leaves out or settles first: `capture_sites/<slug>.css` is injected
# into the page, and `capture_sites/<slug>.js` (a function of the page name) runs once it settled.
SITE_HOOKS = Path(__file__).resolve().parent / "capture_sites"


def site_hook(slug: str, kind: str) -> str:
    path = SITE_HOOKS / f"{slug}.{kind}"
    return path.read_text(encoding="utf-8") if path.exists() else ""


# Devices whose layout the product itself breaks: never captured, so the selector disables them.
SKIP_DEVICES: dict[str, set[str]] = {"duetto": {"tablet"}}

# Resolves once every video poster has loaded and every video with a source shows a frame.
WAIT_MEDIA = """
timeout => new Promise(resolve => {
  const posters = [...document.querySelectorAll('video[poster]')].map(video => new Promise(ok => {
    const image = new Image(); image.onload = ok; image.onerror = ok; image.src = video.poster;
  }));
  const frames = [...document.querySelectorAll('video')].filter(v => !v.poster && (v.currentSrc || v.querySelector('source')))
    .map(video => new Promise(ok => {
      video.preload = 'auto';
      if (video.readyState >= 2) return ok();
      video.addEventListener('loadeddata', ok, { once: true }); video.addEventListener('error', ok, { once: true });
      try { video.load(); } catch (e) { ok(); }
    }));
  Promise.all([...posters, ...frames]).then(() => resolve(posters.length + frames.length));
  setTimeout(() => resolve(-1), timeout);
})
"""

# Images on screen that failed or never loaded: a capture with a broken-image icon is not kept quietly.
BROKEN_IMAGES = """
() => [...document.images].filter(image => {
  const box = image.getBoundingClientRect();
  const shown = box.width > 4 && box.height > 4 && getComputedStyle(image).visibility !== 'hidden';
  return shown && image.currentSrc && !/\\.svg($|\\?)/.test(image.currentSrc) && (!image.complete || image.naturalWidth === 0);
}).map(image => image.currentSrc.slice(0, 120))
"""

COVER = "home"
FULL_PAGE_MAX_SCREENS = 5  # the cover
INNER_PAGE_MAX_SCREENS = 3  # pages the monitor navigates to
WEBP_QUALITY = {"top": 80, "full": 74}  # the scrolled page is seen moving and smaller
IMAGE_WAIT_MS = 10000

REJECT_LABELS = (
    "Recusar",
    "Recusar todos",
    "Rejeitar",
    "Rejeitar todos",
    "Apenas necessários",
    "Só os necessários",
    "Somente necessários",
    "Apenas essenciais",
    "Somente essenciais",
    "Usar apenas cookies necessários",
    "Reject all",
    "Decline",
    "Only necessary",
)

# Newsletter and promo pop-ups cover the page they sit on; a capture should show the page.
HIDE_OVERLAYS = """
.elementor-popup-modal, .dialog-widget.dialog-lightbox-widget, .pum-overlay, .modal-backdrop,
[class*="mf-modal"], [class*="mf-bar"], [class*="mf-notification"],
[class*="newsletter-popup"], [id*="popup-modal"] { display: none !important; }
"""

# Consent banners that kept showing after the reject click (no answer is the private one),
# and chat widgets, which float over whatever is under them.
HIDE_WIDGETS = """
#onetrust-consent-sdk, #CybotCookiebotDialog, .cmplz-cookiebanner, .cky-consent-container,
#cookie-notice, #cookie-law-info-bar, #moove_gdpr_cookie_info_bar, #cookiescript_injected,
.cc-window, .cookie-banner, [id*="cookie-consent"], [class*="cookie-consent"],
[id*="cookie-banner"], [class*="cookie-banner"], [data-cookie-banner],
#chatwoot_live_chat_widget, .woot-widget-holder, .woot--bubble-holder, #tawkchat-container,
.tawk-min-container, #jivo-iframe-container, jdiv, #crisp-chatbox, .intercom-lightweight-app,
#hubspot-messages-iframe-container, .joinchat, #wa-widget, .wa__btn_popup,
[class*="whatsapp-float"], [class*="floating-whatsapp"], [class*="whatsapp-flutuante"],
iframe[title*="chat" i] { display: none !important; }
"""

# Reduced motion is asked for in the context; sites that ignore it still end their animations
# at once, so every capture shows the same frame.
FREEZE_MOTION = """
*, *::before, *::after {
  animation-delay: -1ms !important; animation-duration: 1ms !important;
  animation-iteration-count: 1 !important; transition-duration: 0s !important;
  transition-delay: 0s !important; caret-color: transparent !important;
}
html { scroll-behavior: auto !important; }
"""

# A page wider than a phone or tablet makes the browser zoom out and shift what it shows.
# The capture keeps the device's own width, the way the page is meant to be seen.
CLAMP_WIDTH = "html, body { overflow-x: hidden !important; max-width: 100vw !important; }"

# Resolves once every image that has a source is loaded (or failed), or after the timeout.
WAIT_IMAGES = """
timeout => new Promise(resolve => {
  const pending = [...document.images].filter(image => image.currentSrc && !image.complete);
  const done = pending.map(image => new Promise(ok => {
    image.addEventListener('load', ok, { once: true });
    image.addEventListener('error', ok, { once: true });
  }));
  Promise.all(done).then(() => resolve(pending.length));
  setTimeout(() => resolve(-1), timeout);
})
"""


def _dismiss_consent(page: Page) -> bool:
    """Pick the privacy-preserving answer on a consent banner, when one shows."""
    for label in REJECT_LABELS:
        button = page.get_by_role("button", name=label, exact=False)
        try:
            if button.count() and button.first.is_visible():
                # A scripted click: the banner may sit outside the visible area on a page that
                # is wider than its viewport.
                button.first.evaluate("element => element.click()")
                page.wait_for_timeout(400)
                return True
        except Exception:  # noqa: S112 - a banner that will not close is not fatal
            continue
    return False


# Titles of the pages a bot protection shows instead of the site; such a capture is never saved.
BLOCK_TITLES = ("Attention Required", "Just a moment", "Access denied", "Sorry, you have been blocked")


def _blocked(page: Page) -> bool:
    title = page.title()
    heading = page.evaluate("(document.querySelector('h1, h2') || {}).textContent || ''")
    return any(marker.lower() in f"{title} {heading}".lower() for marker in BLOCK_TITLES)


def _clamp_width(page: Page, width: int) -> bool:
    wider = page.evaluate("document.documentElement.scrollWidth") > width + 2
    if wider:
        print(f"  page is wider than {width}px; capturing at the device width")
        page.add_style_tag(content=CLAMP_WIDTH)
        page.wait_for_timeout(300)
    return wider


def _settle(page: Page, height: int, screens: int) -> None:
    """Load what a visitor would see: fonts, lazy images and scroll reveals, then back to the top."""
    page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(image => image.loading = 'eager')")
    total = page.evaluate("document.documentElement.scrollHeight")
    limit = min(total, height * (screens + 1))
    position = 0
    while position < limit:
        position += height // 2
        page.evaluate("y => window.scrollTo(0, y)", position)
        page.wait_for_timeout(200)
    page.evaluate("document.fonts.ready.then(() => true)")
    if page.evaluate(WAIT_IMAGES, IMAGE_WAIT_MS) == -1:
        print("  some images did not load in time")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(600)


def read_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}


def save_manifest(manifest: dict) -> None:
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")


def note(target: Path, prompt: str = "", **extra: str) -> None:
    """Say where an image came from: its entry in the project's `sources` of the manifest.

    A `prompt` replaces the note and stamps it; `extra` fields (a poster's frame) are added to it.
    """
    manifest = read_manifest()
    project = manifest.setdefault(target.parent.name, {"pages": {}, "inside": []})
    entry = project.setdefault("sources", {}).setdefault(target.name, {})
    if prompt:
        created = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        entry.clear()
        entry.update(prompt=prompt, createdAt=created)
    entry.update(extra)
    save_manifest(manifest)


def save_webp(png: bytes, target: Path, max_width: int, quality: int) -> None:
    image = Image.open(io.BytesIO(png)).convert("RGB")
    if image.width > max_width:
        ratio = max_width / image.width
        image = image.resize((max_width, round(image.height * ratio)), Image.Resampling.LANCZOS)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, "WEBP", quality=quality, method=6)
    print(f"  {target.relative_to(ROOT)}  {image.width}x{image.height}  {target.stat().st_size // 1024} KB")


def launch(playwright) -> Browser:
    try:
        return playwright.chromium.launch()
    except Exception:
        return playwright.chromium.launch(channel="chrome")


def new_context(browser: Browser, device: str, **options) -> BrowserContext:
    width, height, scale, mobile = DEVICES[device]
    return browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=scale,
        is_mobile=mobile,
        has_touch=mobile,
        locale="pt-BR",
        reduced_motion="reduce",
        **options,
    )


def capture_page(
    page: Page, url: str, slug: str, device: str, name: str, source: str = "", stretch: bool = False
) -> None:
    """Open `url` and save `<device>-<name>-full.webp` (and the first viewport for the cover).

    `source` describes where the page came from in the note beside the image; by default, a
    public page. `stretch` grows the viewport to the captured height instead of stitching a
    full-page screenshot, so a fixed bar (an app's bottom tab bar) stays at the bottom.
    """
    width, height, scale, _mobile = DEVICES[device]
    base = OUT / slug / f"{device}-{name}"
    print(f"{slug} / {device} / {name}")
    try:
        page.goto(url, wait_until="networkidle", timeout=45000)
    except Exception as error:
        print(f"  load did not go idle ({type(error).__name__}); capturing what rendered")
    if _blocked(page):
        print("  the site answered with a bot-protection page; keeping what is on disk")
        return
    _dismiss_consent(page)
    page.add_style_tag(content=HIDE_OVERLAYS + HIDE_WIDGETS + FREEZE_MOTION + site_hook(slug, "css"))
    clamped = _clamp_width(page, width)
    screens = FULL_PAGE_MAX_SCREENS if name == COVER else INNER_PAGE_MAX_SCREENS
    script = site_hook(slug, "js")
    if script:
        page.evaluate(script, name)
    _settle(page, height, screens)
    if page.evaluate(WAIT_MEDIA, IMAGE_WAIT_MS) == -1:
        print("  some video posters did not load in time")
    if script:
        page.evaluate(script, name)  # content revealed by the scroll gets the same treatment
        _settle(page, height, screens)
    _dismiss_consent(page)  # some banners only show after the first scroll
    broken = page.evaluate(BROKEN_IMAGES)
    if broken:
        print(f"  BROKEN images, check this capture: {broken}")
    today = datetime.now(UTC).date().isoformat()
    origin = source or f"screenshot of the public page {url}"
    detail = ", clamped to the device width because the page overflows it" if clamped else ""
    if name == COVER or name in FEATURED_PAGES.get(slug, []):
        target = base.with_suffix(".webp")
        save_webp(page.screenshot(type="png"), target, int(width * min(scale, 1.5)), WEBP_QUALITY["top"])
        note(target, f"Sourced, not generated: {origin} captured on {today} at the {device} viewport{detail}.")
    total = page.evaluate("document.documentElement.scrollHeight")
    clip = {"x": 0, "y": 0, "width": width, "height": min(total, height * screens)}
    if stretch:
        page.set_viewport_size({"width": width, "height": clip["height"]})
        page.wait_for_timeout(800)
        png = page.screenshot(type="png")
        page.set_viewport_size({"width": width, "height": height})
    else:
        png = page.screenshot(type="png", full_page=True, clip=clip)
    full_target = base.with_name(base.name + "-full.webp")
    save_webp(png, full_target, min(width, 1600), WEBP_QUALITY["full"])
    note(full_target, f"Sourced, not generated: {origin} captured on {today} at the {device} viewport{detail}.")


def capture(slugs: list[str], force: bool = False) -> None:
    with sync_playwright() as playwright:
        browser = launch(playwright)
        for slug in slugs:
            for device in DEVICES:
                if device in SKIP_DEVICES.get(slug, set()):
                    continue
                context = new_context(browser, device)
                page = context.new_page()
                for name, url in SITES[slug].items():
                    if (OUT / slug / f"{device}-{name}-full.webp").exists() and not force:
                        continue  # already captured; pass --force to replace
                    capture_page(page, url, slug, device, name)
                context.close()
        browser.close()


VIDEO_FILES = {"webm": ".webm", "mp4": ".mp4", "small_webm": ".small.webm", "small_mp4": ".small.mp4"}


def inside_videos(folder: Path, stem: str) -> dict:
    """The recordings of one inside screen: file names, their weight and, once compressed, the duration."""
    found = {key: f"{stem}{suffix}" for key, suffix in VIDEO_FILES.items() if (folder / f"{stem}{suffix}").exists()}
    if not found:
        return {}
    videos: dict = dict(found)
    videos["bytes"] = {key: (folder / name).stat().st_size for key, name in found.items()}
    note = folder / f"{stem}.webm.json"  # written by scripts/compress_media.py
    if note.exists():
        duration = json.loads(note.read_text(encoding="utf-8")).get("duration")
        if duration:
            videos["duration"] = duration
    return videos


def write_manifest() -> None:
    """Describe what is on disk, so the site never opens an image at request time.

    `<device>-<page>.webp` and `<device>-<page>-full.webp` are captured pages;
    `inside-<device>-<name>.webp` are screens the author dropped in by hand, optionally with
    a recording beside them (`inside-<device>-<name>.webm` / `.mp4`). The notes on where each
    image came from (`sources`) are kept for the files still on disk.
    """
    previous = read_manifest()
    manifest: dict[str, dict] = {}
    for folder in sorted(path for path in OUT.iterdir() if path.is_dir()):
        pages: dict[str, dict[str, dict[str, list[int]]]] = {}
        inside: list[dict] = []
        for file in sorted(folder.glob("*.webp")):
            with Image.open(file) as image:
                size = [image.width, image.height]
            stem = file.stem
            if stem.startswith("inside-"):
                _, device, *rest = stem.split("-")
                entry = {"file": file.name, "size": size, "device": device, "name": "-".join(rest)}
                # A screen recording with the same name plays in place of the still, with lighter
                # copies for phones (`<stem>.small.webm` / `.small.mp4`, see scripts/compress_media.py).
                videos = inside_videos(folder, stem)
                if videos:
                    entry["video"] = videos
                inside.append(entry)
                continue
            kind = "full" if stem.endswith("-full") else "top"
            device, _, page = stem.removesuffix("-full").partition("-")
            if device in DEVICES and page:
                pages.setdefault(page, {}).setdefault(device, {})[kind] = size
        # Every page needs its scrolled capture; the cover also needs its first viewport.
        for name, page in pages.items():
            needed = {"top", "full"} if name == COVER else {"full"}
            for device in [key for key, sizes in page.items() if not needed <= set(sizes)]:
                del page[device]
        # Keep the order of DEMO_ORDER (or SITES), so the monitor navigates the pages as listed there.
        order = DEMO_ORDER.get(folder.name) or list(SITES.get(folder.name, {}))
        pages = dict(sorted(pages.items(), key=lambda item: order.index(item[0]) if item[0] in order else len(order)))
        order = INSIDE_ORDER.get(folder.name, [])
        inside.sort(key=lambda item: order.index(item["name"]) if item["name"] in order else len(order))
        notes = previous.get(folder.name, {}).get("sources", {})
        sources = {name: notes[name] for name in sorted(notes) if (folder / name).exists()}
        manifest[folder.name] = {"pages": pages, "inside": inside, "sources": sources}
        if (folder / "handset.mp4").is_file() and (folder / "handset.webp").is_file():
            manifest[folder.name]["handset"] = True
        if folder.name in FEATURED_PAGES:
            manifest[folder.name]["featured"] = FEATURED_PAGES[folder.name]
    save_manifest(manifest)
    print(f"manifest: {MANIFEST.relative_to(ROOT)} ({len(manifest)} projects)")


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments == ["--manifest"]:
        write_manifest()
        sys.exit(0)
    force = "--force" in arguments
    wanted = [argument for argument in arguments if argument != "--force"] or list(SITES)
    unknown = [slug for slug in wanted if slug not in SITES]
    if unknown:
        sys.exit(f"Unknown project(s): {', '.join(unknown)}. Known: {', '.join(SITES)}")
    capture(wanted, force=force)
    write_manifest()
