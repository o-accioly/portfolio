"""Untrusted files in, safe files out: the only way a `ScreenAsset` gets its bytes.

Nothing the browser says is believed. The declared content type is ignored; the extension is only
checked to *agree* with what the bytes are, so a renamed or polyglot file is refused instead of
being stored under a misleading name. Then:

- **Images** (PNG, JPEG, WebP by magic bytes) are opened by Pillow restricted to those decoders,
  `verify()`-ed, bounded in pixels *before* decoding (our own cap; the global
  `Image.MAX_IMAGE_PIXELS` is left alone and its warning is turned into an error), rotated by their
  EXIF orientation, copied pixel by pixel into a fresh image (so no EXIF, GPS, XMP, ICC or comment
  survives) and re-encoded as WebP. Covers and posters are capped at 2560 px wide; a full page keeps
  its height up to WebP's limit and a total-pixel cap.
- **Videos** are accepted only as WebM (EBML header with the `webm` doc type) or MP4 (an `ftyp` box
  with a known brand), each with its own extension. They are stored as they came: the server has no
  transcoder, and the media server sends them with `nosniff` and `default-src 'none'`.
- SVG, HTML, XML, GIF or anything else is refused. Stored names are random (`models.asset_upload_to`).
"""

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass
from pathlib import PurePath

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import AssetKind

MB = 1024 * 1024
IMAGE_MAX_BYTES = 15 * MB
VIDEO_MAX_BYTES = 25 * MB
#: Pixels an incoming image may have before it is decoded (a 2560 x 16000 full page is 41 M).
INPUT_MAX_PIXELS = 60_000_000
#: Widest stored image; full pages narrower than this keep their width.
MAX_WIDTH = 2560
#: WebP cannot encode a side longer than this.
WEBP_MAX_SIDE = 16383
#: Pixels a stored full page may have after resizing.
OUTPUT_MAX_PIXELS = 30_000_000
WEBP_QUALITY = 82

IMAGE_FORMATS = {"PNG": {"png"}, "JPEG": {"jpg", "jpeg"}, "WEBP": {"webp"}}
MP4_BRANDS = {b"isom", b"iso2", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash"}


@dataclass(frozen=True)
class ProcessedFile:
    content: bytes
    extension: str
    width: int | None
    height: int | None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()

    @property
    def size(self) -> int:
        return len(self.content)


def _extension(upload: UploadedFile) -> str:
    return PurePath(upload.name or "").suffix.lower().lstrip(".")


def _read(upload: UploadedFile, limit: int) -> bytes:
    """The whole upload, refusing it as soon as it passes `limit` (the declared size is not trusted)."""
    if upload.size is not None and upload.size > limit:
        raise ValidationError(f"Arquivo grande demais: o limite é {limit // MB} MB.", code="too_large")
    upload.seek(0)
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise ValidationError(f"Arquivo grande demais: o limite é {limit // MB} MB.", code="too_large")
    if not data:
        raise ValidationError("O arquivo está vazio.", code="empty")
    return data


def image_format(head: bytes) -> str | None:
    """PNG, JPEG or WEBP from the first bytes, or None."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if head.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    return None


def video_format(head: bytes) -> str | None:
    """`webm` or `mp4` from the first bytes, or None."""
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head[:64]:
        return "webm"
    if head[4:8] == b"ftyp" and head[8:12] in MP4_BRANDS:
        return "mp4"
    return None


def _target_size(width: int, height: int, kind: str) -> tuple[int, int]:
    scale = min(1.0, MAX_WIDTH / width)
    if kind == AssetKind.FULL:
        scale = min(scale, WEBP_MAX_SIDE / height, (OUTPUT_MAX_PIXELS / (width * height)) ** 0.5)
    else:
        scale = min(scale, WEBP_MAX_SIDE / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def process_image(upload: UploadedFile, kind: str) -> ProcessedFile:
    data = _read(upload, IMAGE_MAX_BYTES)
    detected = image_format(data[:16])
    if detected is None:
        raise ValidationError("Envie uma imagem PNG, JPEG ou WebP.", code="type")
    if _extension(upload) not in IMAGE_FORMATS[detected]:
        raise ValidationError("A extensão do arquivo não corresponde ao conteúdo.", code="mismatch")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[detected]) as probe:
                if probe.width * probe.height > INPUT_MAX_PIXELS:
                    raise ValidationError("Imagem grande demais em pixels.", code="pixels")
                probe.verify()
            # verify() leaves the image unusable: open again to decode it.
            with Image.open(io.BytesIO(data), formats=[detected]) as image:
                image.seek(0)  # an animated file contributes its first frame only
                image.load()
                image = ImageOps.exif_transpose(image)
                mode = "RGBA" if image.mode in {"RGBA", "LA", "PA"} or "transparency" in image.info else "RGB"
                pixels = image.convert(mode)
    except ValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError):
        raise ValidationError("Não foi possível ler esta imagem.", code="invalid") from None

    # A fresh image from raw pixels carries no metadata at all (EXIF, GPS, XMP, ICC, comments).
    clean = Image.frombytes(mode, pixels.size, pixels.tobytes())
    size = _target_size(*clean.size, kind)
    if size != clean.size:
        clean = clean.resize(size, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    clean.save(out, format="WEBP", quality=WEBP_QUALITY, method=4, exif=b"", icc_profile=None)
    return ProcessedFile(content=out.getvalue(), extension="webp", width=clean.width, height=clean.height)


def process_video(upload: UploadedFile, kind: str) -> ProcessedFile:
    data = _read(upload, VIDEO_MAX_BYTES)
    detected = video_format(data[:64])
    expected = {AssetKind.VIDEO_WEBM: "webm", AssetKind.VIDEO_MP4: "mp4"}[AssetKind(kind)]
    if detected != expected:
        raise ValidationError(f"Envie um vídeo {expected.upper()}.", code="type")
    if _extension(upload) != expected:
        raise ValidationError("A extensão do arquivo não corresponde ao conteúdo.", code="mismatch")
    return ProcessedFile(content=data, extension=expected, width=None, height=None)


def process(upload: UploadedFile, kind: str) -> ProcessedFile:
    """Validate and normalise an upload for an asset of `kind` (raises `ValidationError`)."""
    if kind in {AssetKind.VIDEO_WEBM, AssetKind.VIDEO_MP4}:
        return process_video(upload, kind)
    if kind in {AssetKind.FULL, AssetKind.COVER, AssetKind.POSTER}:
        return process_image(upload, kind)
    raise ValidationError("Tipo de arquivo desconhecido.", code="kind")
