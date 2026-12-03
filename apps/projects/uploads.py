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
  with a known brand), each with its own extension. They are never published as they came: the
  original waits, outside the public media path, in a `TranscodeJob`, and `manage.py media_worker`
  (the only process with ffmpeg) runs it through `video.py` (forced demuxer, video track only, metadata
  dropped, a length cap and a hard time budget) into a large and a phone rendition in both formats plus
  a poster. The media server sends them with `nosniff` and `default-src 'none'`.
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

from . import video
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

#: Longest recording the worker converts.
VIDEO_MAX_SECONDS = 120
#: Wall-clock budget for one conversion: probe, four renditions and the poster.
TRANSCODE_TIMEOUT = 15 * 60
#: Rendition key of `video.RENDITIONS` -> the asset kind that stores it.
RENDITION_KINDS = {
    "webm": AssetKind.VIDEO_WEBM,
    "mp4": AssetKind.VIDEO_MP4,
    "small_webm": AssetKind.SMALL_WEBM,
    "small_mp4": AssetKind.SMALL_MP4,
}
UPLOADED_VIDEO_KINDS = frozenset({AssetKind.VIDEO_WEBM, AssetKind.VIDEO_MP4})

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
        raise ValidationError(f"File too large: the limit is {limit // MB} MB.", code="too_large")
    upload.seek(0)
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise ValidationError(f"File too large: the limit is {limit // MB} MB.", code="too_large")
    if not data:
        raise ValidationError("The file is empty.", code="empty")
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
        raise ValidationError("Upload a PNG, JPEG or WebP image.", code="type")
    if _extension(upload) not in IMAGE_FORMATS[detected]:
        raise ValidationError("The file extension does not match its content.", code="mismatch")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[detected]) as probe:
                if probe.width * probe.height > INPUT_MAX_PIXELS:
                    raise ValidationError("Image too large in pixels.", code="pixels")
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
        raise ValidationError("Could not read this image.", code="invalid") from None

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
        raise ValidationError(f"Upload a {expected.upper()} video.", code="type")
    if _extension(upload) != expected:
        raise ValidationError("The file extension does not match its content.", code="mismatch")
    return ProcessedFile(content=data, extension=expected, width=None, height=None)


def converted(result: video.Result) -> dict[AssetKind, ProcessedFile]:
    """The files `video.transcode` wrote, read back as the assets they become (renditions and poster)."""
    files: dict[AssetKind, ProcessedFile] = {}
    for key, output in result.renditions.items():
        if output.bytes > VIDEO_MAX_BYTES:
            raise ValidationError("The converted video is too large.", code="too_large")
        files[RENDITION_KINDS[key]] = ProcessedFile(
            content=output.path.read_bytes(),
            extension=video.RENDITION_BY_KEY[key].container,
            width=output.width,
            height=output.height,
        )
    files[AssetKind.POSTER] = ProcessedFile(
        content=result.poster.path.read_bytes(),
        extension="webp",
        width=result.poster.width,
        height=result.poster.height,
    )
    return files


def transcode(
    content: bytes | ProcessedFile,
    extension: str = "",
    *,
    speed: video.Speed = video.ARCHIVE,
    timeout: float = TRANSCODE_TIMEOUT,
) -> dict[AssetKind, ProcessedFile]:
    """A validated video as its four renditions and a poster, by asset kind (needs ffmpeg).

    Runs in `manage.py media_worker`, never in a web request: the web process has no ffmpeg.
    """
    if isinstance(content, ProcessedFile):
        content, extension = content.content, content.extension
    with video.workspace() as folder:
        source = folder / f"source.{extension}"
        source.write_bytes(content)
        try:
            result = video.transcode(source, folder, "out", speed=speed, timeout=timeout, max_seconds=VIDEO_MAX_SECONDS)
        except video.VideoError as error:
            raise ValidationError(str(error), code="video") from None
        return converted(result)


def process(upload: UploadedFile, kind: str) -> ProcessedFile:
    """Validate and normalise an upload for an asset of `kind` (raises `ValidationError`).

    A video comes back validated but not yet converted: the worker does that (`media.enqueue`).
    """
    if kind in {AssetKind.SMALL_WEBM, AssetKind.SMALL_MP4}:
        raise ValidationError("This file is made from the uploaded video; upload the video instead.", code="kind")
    if kind in UPLOADED_VIDEO_KINDS:
        return process_video(upload, kind)
    if kind in {AssetKind.FULL, AssetKind.COVER, AssetKind.POSTER}:
        return process_image(upload, kind)
    raise ValidationError("Unknown file type.", code="kind")
