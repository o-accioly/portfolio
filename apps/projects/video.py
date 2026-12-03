"""Screen recordings in, light web video out: the one place that runs ffmpeg.

Used by `scripts/compress_media.py` (the recordings versioned in `static/shots/`) and by the backstage
upload pipeline (`uploads.transcode`). From one source it writes:

- four renditions, all without audio, at most 30 fps, with even dimensions:
  `<stem>.webm` / `<stem>.mp4` (large: up to 1280 px wide; a portrait capture fits 720 x 1600) and
  `<stem>.small.webm` / `<stem>.small.mp4` (phones: up to 640 px wide; portrait fits 480 x 1066);
- a WebP poster from the first frame that is not blank (so the still and the moving picture match).

Settings were picked by measuring the repository's recordings (SSIM against the source and a look at
text crops): VP9 at CRF 46 with `tune-content screen` keeps interface text crisp at about a third less
than the previous files; H.264 at CRF 30 is the fallback for browsers without VP9. A busy recording
(animated landing pages) can blow past the budget at constant quality, so each output has a bitrate
ceiling: x264 through its VBV, VP9 through a second encode in constrained-quality mode, only for the
output that went over (the "two passes only when worth it").

Every call is an argument list (never a shell) with `-nostdin`, a forced demuxer chosen from the magic
bytes, `file` as the only protocol, metadata and every non-video stream dropped, and a hard timeout.
Paths must resolve inside the media or static roots, or a workspace this module created; outputs are
written to temporary names and renamed into place only when everything succeeded.
"""

from __future__ import annotations

import io
import json
import os
import secrets
import shutil

# ffmpeg runs from an argument list with an executable resolved by shutil.which, never a shell.
import subprocess  # nosec B404
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

MAX_FPS = 30
#: Encoder generation: bump it when the settings below change, so `compress_media.py` re-encodes.
SETTINGS_VERSION = 1


@dataclass(frozen=True)
class Box:
    """The largest frame a rendition may have, for landscape and for portrait sources."""

    landscape: tuple[int, int]
    portrait: tuple[int, int]


@dataclass(frozen=True)
class Rendition:
    key: str  # manifest / asset key
    suffix: str  # file name after the stem
    container: str  # ffmpeg muxer
    codec: str  # "vp9" or "h264"
    box: Box
    crf: int
    max_kbps: int  # ceiling for a busy recording


LARGE = Box(landscape=(1280, 1280), portrait=(720, 1600))
SMALL = Box(landscape=(640, 640), portrait=(480, 1066))

RENDITIONS: tuple[Rendition, ...] = (
    Rendition("webm", ".webm", "webm", "vp9", LARGE, crf=46, max_kbps=320),
    Rendition("mp4", ".mp4", "mp4", "h264", LARGE, crf=30, max_kbps=450),
    Rendition("small_webm", ".small.webm", "webm", "vp9", SMALL, crf=42, max_kbps=160),
    Rendition("small_mp4", ".small.mp4", "mp4", "h264", SMALL, crf=30, max_kbps=200),
)
RENDITION_BY_KEY = {rendition.key: rendition for rendition in RENDITIONS}

POSTER_QUALITY = 75
#: Seconds tried, in order, for the poster; the first frame that is not blank wins.
POSTER_TIMES = (0.0, 0.5, 1.0, 2.0)
#: Grey-level standard deviation under which a frame counts as blank (black, white, a flat fade).
BLANK_STDDEV = 6.0

#: Demuxer forced for each detected container (never let ffmpeg guess from untrusted bytes).
DEMUXERS = {"webm": "matroska", "mp4": "mov"}
MAX_SOURCE_SIDE = 4096


@dataclass(frozen=True)
class Speed:
    """How hard the encoder works: the repository can wait, a web request cannot."""

    vp9_cpu_used: int
    vp9_tile_columns: int
    x264_preset: str


#: Measured on a 37 s, 1280 x 800 recording: `cpu-used 3` without tiles is the smallest file; on two
#: cores `cpu-used 4` with one tile column encodes it in about 35 s (`cpu-used 5` was slower there,
#: and the realtime deadline doubles the size).
ARCHIVE = Speed(vp9_cpu_used=3, vp9_tile_columns=0, x264_preset="slow")
UPLOAD = Speed(vp9_cpu_used=4, vp9_tile_columns=1, x264_preset="medium")


class VideoError(Exception):
    """The video could not be read or converted (the message is safe to show to the author)."""


@dataclass(frozen=True)
class Probe:
    width: int
    height: int
    fps: float
    duration: float


@dataclass(frozen=True)
class Output:
    path: Path
    width: int
    height: int
    bytes: int


@dataclass
class Result:
    renditions: dict[str, Output]
    poster: Output
    poster_at: float
    duration: float
    seconds: float = 0.0
    capped: list[str] = field(default_factory=list)


# ---- paths ---------------------------------------------------------------------------------------

_workspaces: set[Path] = set()


@contextmanager
def workspace() -> Iterator[Path]:
    """A private temporary directory that counts as an allowed root while it exists."""
    path = Path(tempfile.mkdtemp(prefix="portfolio-video-")).resolve()
    _workspaces.add(path)
    try:
        yield path
    finally:
        _workspaces.discard(path)
        shutil.rmtree(path, ignore_errors=True)


def default_roots() -> list[Path]:
    from django.conf import settings

    return [Path(settings.MEDIA_ROOT), Path(settings.BASE_DIR) / "static"]


def checked(path: Path, roots: Sequence[Path] | None = None) -> Path:
    """`path` resolved (symlinks followed), refused unless it lies inside one of the allowed roots."""
    resolved = Path(path).resolve()
    allowed = [Path(root).resolve() for root in (default_roots() if roots is None else roots)]
    allowed += list(_workspaces)
    if not any(resolved.is_relative_to(root) for root in allowed):
        raise VideoError("Path outside the media and static folders.")
    return resolved


def ffmpeg_path(name: str = "ffmpeg") -> str:
    found = shutil.which(name)
    if not found:
        raise VideoError(f"{name} is not installed on this server, so videos cannot be converted.")
    return found


def available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def sniff(path: Path) -> str:
    """`webm` or `mp4` from the file's first bytes (the same test as the upload pipeline)."""
    with open(path, "rb") as handle:
        head = handle.read(64)
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head:
        return "webm"
    if head[4:8] == b"ftyp":
        return "mp4"
    raise VideoError("Not a WebM or MP4 video.")


# ---- running ffmpeg ------------------------------------------------------------------------------


def _run(argv: list[str], deadline: float) -> subprocess.CompletedProcess[bytes]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise VideoError("Converting this video took too long.")
    try:
        # Fixed executable from shutil.which, argument list built in this module, no shell.
        result = subprocess.run(argv, capture_output=True, timeout=remaining, check=False)  # noqa: S603  # nosec B603
    except subprocess.TimeoutExpired:
        raise VideoError("Converting this video took too long.") from None
    if result.returncode != 0:
        raise VideoError("ffmpeg could not convert this video.")
    return result


def _input(source: Path, container: str) -> list[str]:
    return ["-protocol_whitelist", "file", "-f", DEMUXERS[container], "-i", str(source)]


def probe_argv(source: Path, container: str) -> list[str]:
    return [
        ffmpeg_path("ffprobe"),
        "-v",
        "error",
        "-hide_banner",
        *_input(source, container),
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,avg_frame_rate,r_frame_rate:format=duration",
        "-of",
        "json",
    ]


def probe(source: Path, container: str, deadline: float) -> Probe:
    data = json.loads(_run(probe_argv(source, container), deadline).stdout or b"{}")
    streams = data.get("streams") or []
    if not streams:
        raise VideoError("The file has no video track.")
    stream = streams[0]
    try:
        width, height = int(stream["width"]), int(stream["height"])
        duration = float(data.get("format", {}).get("duration") or 0)
    except (KeyError, TypeError, ValueError):
        raise VideoError("Could not read this video.") from None
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        with suppress(ValueError, ZeroDivisionError):
            fps = float(Fraction(stream.get(key) or "0/1"))
        if fps > 0:
            break
    if not (0 < width <= MAX_SOURCE_SIDE and 0 < height <= MAX_SOURCE_SIDE) or duration <= 0:
        raise VideoError("Video size or length not supported.")
    return Probe(width=width, height=height, fps=fps or 25.0, duration=duration)


def fit(width: int, height: int, box: Box) -> tuple[int, int]:
    """The largest even size inside `box` that keeps the aspect ratio (never upscales)."""
    max_w, max_h = box.portrait if height > width else box.landscape
    scale = min(1.0, max_w / width, max_h / height)
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


def _filter(source: Probe, rendition: Rendition) -> str:
    width, height = fit(source.width, source.height, rendition.box)
    steps = [f"scale={width}:{height}:flags=lanczos"]
    if source.fps > MAX_FPS:
        steps.insert(0, f"fps={MAX_FPS}")
    steps.append("format=yuv420p")
    return ",".join(steps)


def _codec(rendition: Rendition, speed: Speed, gop: int, *, capped: bool) -> list[str]:
    if rendition.codec == "vp9":
        # Constant quality; when `capped`, constrained quality with the ceiling as target.
        rate = f"{rendition.max_kbps}k" if capped else "0"
        return [
            "-c:v",
            "libvpx-vp9",
            "-crf",
            str(rendition.crf),
            "-b:v",
            rate,
            "-row-mt",
            "1",
            "-tile-columns",
            str(speed.vp9_tile_columns),
            "-deadline",
            "good",
            "-cpu-used",
            str(speed.vp9_cpu_used),
            "-tune-content",
            "screen",
            "-g",
            str(gop),
        ]
    return [
        "-c:v",
        "libx264",
        "-crf",
        str(rendition.crf),
        "-maxrate",
        f"{rendition.max_kbps}k",
        "-bufsize",
        f"{rendition.max_kbps * 2}k",
        "-preset",
        speed.x264_preset,
        "-profile:v",
        "high",
        "-g",
        str(gop),
        "-movflags",
        "+faststart",
    ]


def encode_argv(
    source: Path,
    container: str,
    info: Probe,
    outputs: dict[str, Path],
    speed: Speed = ARCHIVE,
    capped: Sequence[str] = (),
) -> list[str]:
    """One ffmpeg call: decode once, write every rendition in `outputs` (keys of `RENDITIONS`)."""
    gop = round(min(info.fps, MAX_FPS) * 10)  # a keyframe every 10 s: loops only ever seek to 0
    argv = [ffmpeg_path(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *_input(source, container)]
    for key, target in outputs.items():
        rendition = RENDITION_BY_KEY[key]
        argv += [
            "-map",
            "0:v:0",
            "-vf",
            _filter(info, rendition),
            *_codec(rendition, speed, gop, capped=key in capped),
            "-an",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-f",
            rendition.container,
            str(target),
        ]
    return argv


def frame_argv(source: Path, container: str, at: float, size: tuple[int, int]) -> list[str]:
    """One frame at `at` seconds, scaled, as PNG on stdout."""
    return [
        ffmpeg_path(),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{at:.2f}",
        *_input(source, container),
        "-map",
        "0:v:0",
        "-frames:v",
        "1",
        "-vf",
        f"scale={size[0]}:{size[1]}:flags=lanczos",
        "-map_metadata",
        "-1",
        "-f",
        "image2pipe",
        "-c:v",
        "png",
        "pipe:1",
    ]


def _poster(source: Path, container: str, info: Probe, target: Path, deadline: float) -> tuple[Output, float]:
    from PIL import Image, ImageStat

    size = fit(info.width, info.height, LARGE)
    times = [at for at in POSTER_TIMES if at < info.duration] + [info.duration / 2]
    chosen = None
    for at in times:
        png = _run(frame_argv(source, container, at, size), deadline).stdout
        if not png:
            continue
        with Image.open(io.BytesIO(png), formats=["PNG"]) as frame:
            frame.load()
            picture = frame.convert("RGB")
        if chosen is None:
            chosen = (picture, at)  # fall back to the first frame if every one is blank
        if ImageStat.Stat(picture.convert("L")).stddev[0] >= BLANK_STDDEV:
            chosen = (picture, at)
            break
    if chosen is None:
        raise VideoError("Could not read a frame of this video.")
    picture, at = chosen
    buffer = io.BytesIO()
    picture.save(buffer, format="WEBP", quality=POSTER_QUALITY, method=6, exif=b"", icc_profile=None)
    target.write_bytes(buffer.getvalue())
    return Output(target, picture.width, picture.height, target.stat().st_size), at


def _kbps(output: Path, duration: float) -> float:
    return output.stat().st_size * 8 / 1000 / max(duration, 0.1)


def transcode(
    source: Path,
    dest_dir: Path,
    stem: str,
    *,
    roots: Sequence[Path] | None = None,
    speed: Speed = ARCHIVE,
    timeout: float = 600.0,
    max_seconds: float | None = None,
) -> Result:
    """Write the four renditions and the poster of `source` as `dest_dir/<stem>…`.

    Raises `VideoError` (nothing is left behind) when the source is unreadable, too long, outside the
    allowed roots, or when ffmpeg is missing or runs past `timeout` seconds in total.
    """
    started = time.monotonic()
    deadline = started + timeout
    source = checked(source, roots)
    dest_dir = checked(dest_dir, roots)
    if not source.is_file():
        raise VideoError("The source video does not exist.")
    if not stem or Path(stem).name != stem or stem.startswith("."):
        raise VideoError("Invalid output name.")
    container = sniff(source)
    info = probe(source, container, deadline)
    if max_seconds is not None and info.duration > max_seconds:
        raise VideoError(f"Video too long: the limit is {max_seconds:g} seconds.")

    token = secrets.token_hex(4)
    temps = {r.key: dest_dir / f".{stem}.{token}{r.suffix}" for r in RENDITIONS}
    poster_temp = dest_dir / f".{stem}.{token}.webp"
    try:
        _run(encode_argv(source, container, info, temps, speed), deadline)
        capped = [
            key for key, path in temps.items() if _kbps(path, info.duration) > RENDITION_BY_KEY[key].max_kbps * 1.05
        ]
        capped = [key for key in capped if RENDITION_BY_KEY[key].codec == "vp9"]  # x264 already has its VBV
        if capped:
            _run(encode_argv(source, container, info, {k: temps[k] for k in capped}, speed, capped=capped), deadline)
        poster, poster_at = _poster(source, container, info, poster_temp, deadline)

        outputs: dict[str, Output] = {}
        for rendition in RENDITIONS:
            final = dest_dir / f"{stem}{rendition.suffix}"
            width, height = fit(info.width, info.height, rendition.box)
            os.replace(temps[rendition.key], final)
            outputs[rendition.key] = Output(final, width, height, final.stat().st_size)
        final_poster = dest_dir / f"{stem}.webp"
        os.replace(poster_temp, final_poster)
    finally:
        for path in [*temps.values(), poster_temp]:
            with suppress(FileNotFoundError):
                path.unlink()
    return Result(
        renditions=outputs,
        poster=Output(final_poster, poster.width, poster.height, poster.bytes),
        poster_at=poster_at,
        duration=round(info.duration, 2),
        seconds=round(time.monotonic() - started, 1),
        capped=capped,
    )
