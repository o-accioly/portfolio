"""Build the author's portrait in the sizes and formats the site serves.

Usage:
    .venv/bin/python scripts/portrait.py <source-image> [--name "Gabriel Accioly"]

Writes `static/brand/author/<slug>-<size>.avif` and `.webp` (240, 480 and 800 px, square, centre crop)
from the source photo, which itself never enters the repository. Every pixel is copied into a fresh
image, so EXIF, GPS, ICC comments and any other metadata are dropped (public repository).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "brand" / "author"
SIZES = (240, 480, 800)


def slugify(name: str) -> str:
    import unicodedata

    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return "-".join(part for part in "".join(c.lower() if c.isalnum() else " " for c in ascii_name).split())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("--name", default="Gabriel Accioly")
    args = parser.parse_args()

    with Image.open(args.source) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    square = image.crop((left, top, left + side, top + side))
    # A fresh image holds only pixels: no metadata survives.
    clean = Image.new("RGB", square.size)
    clean.paste(square)

    OUT.mkdir(parents=True, exist_ok=True)
    slug = slugify(args.name)
    for size in SIZES:
        resized = clean.resize((size, size), Image.Resampling.LANCZOS) if size < side else clean
        for fmt, options in (("avif", {"quality": 60}), ("webp", {"quality": 80, "method": 6})):
            target = OUT / f"{slug}-{size}.{fmt}"
            resized.save(target, fmt.upper(), **options)
            print(f"{target.relative_to(ROOT)}  {target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
