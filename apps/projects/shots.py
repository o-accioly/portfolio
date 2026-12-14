"""Screenshots on disk, described by `static/shots/manifest.json`, and uploads that replace them.

`scripts/capture.py` writes the manifest (image sizes per project, device and page, and a note on
where each image came from), so the site never opens an image at request time. A shot scrolls inside its device by a share of its
own height; that share depends only on the two aspect ratios, so it is computed here once.

Files uploaded in the backstage (`ScreenAsset`) arrive as an `Assets` index built by the caller
from rows it already loaded (`selectors.py`), so this module never queries: an uploaded file wins
over the static one for the same screen, device and kind, and a screen that exists only as uploads
shows up too.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from typing import Any

from django.conf import settings
from django.templatetags.static import static

from .devices import DEVICE_BY_KEY, DEVICES, Device

MANIFEST_PATH = settings.BASE_DIR / "static" / "shots" / "manifest.json"
COVER = "home"
SECONDS_PER_SCREEN = 3.6
MIN_SECONDS = 6.0


@dataclass(frozen=True)
class AssetRef:
    """An uploaded file: its public URL and, for images, its size."""

    url: str
    width: int = 0
    height: int = 0


#: `{(section, screen key): {(device, kind): AssetRef}}`, in screen order.
Assets = dict[tuple[str, str], dict[tuple[str, str], AssetRef]]
MONITOR = "monitor"
INSIDE = "inside"


@dataclass(frozen=True)
class Shot:
    device: str
    page: str
    full: str  # scrolled page
    width: int
    height: int
    pan: float  # how far the scrolled page travels, in % of its own height (negative)
    duration: float  # seconds for one pass
    top: str = ""  # first viewport, or the full capture when there is no separate thumbnail

    @property
    def pan_css(self) -> str:
        """`pan` as a CSS value (templates would localise the float's decimal mark)."""
        return f"{self.pan}%"

    @property
    def duration_css(self) -> str:
        return f"{self.duration}s"

    @property
    def ratio_css(self) -> str:
        """The capture's viewport as a CSS aspect ratio."""
        device = DEVICE_BY_KEY[self.device]
        return f"{device.width} / {device.height}"

    def as_json(self) -> dict[str, str | float]:
        return {"src": self.full, "pan": self.pan, "dur": self.duration}


@cache
def _manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {}
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _shot(slug: str, device: Device, page: str, sizes: dict[str, list[int]], uploaded: dict[str, AssetRef]) -> Shot:
    full = uploaded.get("full")
    full_width, full_height = (full.width, full.height) if full else sizes["full"]
    screens = (full_height / full_width) * device.ratio if full_width else 0.0
    travel = max(0.0, 1 - 1 / screens) if screens else 0.0
    full_url = full.url if full else static(f"shots/{slug}/{device.key}-{page}-full.webp")
    cover = uploaded.get("cover")
    if cover:
        top = cover.url
    elif full:
        # The frames crop the full capture at the top until a matching cover is supplied.
        top = full.url
    elif "top" in sizes:
        top = static(f"shots/{slug}/{device.key}-{page}.webp")
    else:
        top = full_url
    return Shot(
        device=device.key,
        page=page,
        full=full_url,
        width=full_width,
        height=full_height,
        pan=round(-travel * 100, 3),
        duration=round(max(MIN_SECONDS, (screens - 1) * SECONDS_PER_SCREEN), 1),
        top=top,
    )


def _uploaded(assets: Assets | None, section: str, key: str, device: str) -> dict[str, AssetRef]:
    """The uploaded files of one screen on one device, by kind."""
    by_file = (assets or {}).get((section, key), {})
    return {kind: ref for (dev, kind), ref in by_file.items() if dev == device}


def shots_for(slug: str, assets: Assets | None = None) -> dict[str, list[Shot]]:
    """Per device, the pages the monitor shows in order: lead example first.

    A device appears only when its cover page has a capture (static or uploaded); a page appears on
    a device when it has a full-page image there.
    """
    entry = _manifest().get(slug, {})
    pages = entry.get("pages", {})
    priority = {name: index for index, name in enumerate(entry.get("featured", []))}
    uploaded_pages = [key for section, key in (assets or {}) if section == MONITOR]
    names = [COVER] + [name for name in [*pages, *uploaded_pages] if name != COVER]
    names = list(dict.fromkeys(names))
    result: dict[str, list[Shot]] = {}
    for device in DEVICES:
        found = []
        for name in names:
            static_sizes = pages.get(name, {}).get(device.key, {})
            uploaded = _uploaded(assets, MONITOR, name, device.key)
            if "full" in uploaded or "full" in static_sizes:
                found.append(_shot(slug, device, name, static_sizes, uploaded))
        if found and found[0].page == COVER:
            # An editor's explicit home capture takes precedence on that device. Otherwise start
            # with the chosen example if available, preserving the home and every other screen.
            home_upload = _uploaded(assets, MONITOR, COVER, device.key)
            if priority and not ("full" in home_upload or "cover" in home_upload):
                found.sort(key=lambda shot: priority.get(shot.page, len(priority)))
            result[device.key] = found
    return result


#: Video keys of an inside item -> the asset kind of an upload that provides it.
VIDEO_KINDS = {"webm": "video_webm", "mp4": "video_mp4", "small_webm": "small_webm", "small_mp4": "small_mp4"}


def handset_preview(slug: str, assets: Assets) -> dict[str, str] | None:
    """Use the published phone film only while its original mobile screens are still current."""
    if not _manifest().get(slug, {}).get("handset"):
        return None
    if any(device == "phone" for files in assets.values() for device, _kind in files):
        return None
    return {kind: static(f"shots/{slug}/handset.{ext}") for kind, ext in (("poster", "webp"), ("video", "mp4"))}


def static_files(slug: str) -> dict[tuple[str, str], dict[tuple[str, str], AssetRef]]:
    """The static captures of a project in the shape of `Assets`: `{(section, screen): {(device, kind): ref}}`.

    Videos carry no size in the manifest (`width` and `height` are 0).
    """
    found: dict[tuple[str, str], dict[tuple[str, str], AssetRef]] = {}
    entry = _manifest().get(slug, {})
    for page, devices in entry.get("pages", {}).items():
        files = found.setdefault((MONITOR, page), {})
        for device, sizes in devices.items():
            if "full" in sizes:
                files[(device, "full")] = AssetRef(static(f"shots/{slug}/{device}-{page}-full.webp"), *sizes["full"])
            if "top" in sizes:
                files[(device, "cover")] = AssetRef(static(f"shots/{slug}/{device}-{page}.webp"), *sizes["top"])
    for item in entry.get("inside", []):
        files = found.setdefault((INSIDE, item.get("name", "")), {})
        device = item.get("device", "laptop")
        files[(device, "full")] = AssetRef(static(f"shots/{slug}/{item['file']}"), *item["size"])
        for key, name in item.get("video", {}).items():
            if key in VIDEO_KINDS:
                files[(device, VIDEO_KINDS[key])] = AssetRef(static(f"shots/{slug}/{name}"))
    return found


def _inside_upload(
    name: str, device: str, uploaded: dict[str, AssetRef], base: dict[str, Any]
) -> dict[str, Any] | None:
    """`base` (the static item, or an empty one) with the uploaded files of the same screen on top.

    Uploaded recordings replace the static ones as a set: a large upload is never paired with a static
    phone copy of a different recording.
    """
    image = uploaded.get("full") or uploaded.get("poster")
    if image is None and not base:
        return None
    shot = dict(base) or {"name": name, "device": device, **dict.fromkeys(VIDEO_KINDS, "")}
    if image is not None:
        shot.update(src=image.url, width=image.width, height=image.height)
    if any(kind in uploaded for kind in VIDEO_KINDS.values()):
        for key, kind in VIDEO_KINDS.items():
            shot[key] = uploaded[kind].url if kind in uploaded else ""
    return shot


def inside_shots(slug: str, assets: Assets | None = None) -> list[dict[str, Any]]:
    """Hand-picked screens from behind a login (`inside-*.webp`), when the author added any.

    A screen may come with a recording (`.webm` / `.mp4` of the same name, and `.small.webm` /
    `.small.mp4` for phones) that plays in place; the still is its poster. Uploaded files of the same
    screen replace the static ones; an inside screen that exists only as uploads is appended in screen
    order.
    """
    assets = assets or {}
    shots = []
    seen: set[str] = set()
    for item in _manifest().get(slug, {}).get("inside", []):
        video = item.get("video", {})
        name = item.get("name", "")
        device = item["device"] if item.get("device") in DEVICE_BY_KEY else "laptop"
        base = {
            "name": name,
            "src": static(f"shots/{slug}/{item['file']}"),
            "width": item["size"][0],
            "height": item["size"][1],
            "device": device,
            **{key: static(f"shots/{slug}/{video[key]}") if key in video else "" for key in VIDEO_KINDS},
        }
        shot = _inside_upload(name, device, _uploaded(assets, INSIDE, name, device), base)
        if shot is not None:  # always, with a static base
            shots.append(shot)
        seen.add(name)
    for section, name in assets:
        if section != INSIDE or name in seen:
            continue
        devices = {dev for dev, _ in assets[(section, name)]}
        device = next((d.key for d in DEVICES if d.key in devices), "laptop")
        shot = _inside_upload(name, device, _uploaded(assets, INSIDE, name, device), {})
        if shot is not None and shot.get("src"):
            shots.append(shot)
    return shots
