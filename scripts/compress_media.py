"""Compress the screen recordings versioned in `static/shots/` (development only).

Usage:
    .venv/bin/python scripts/compress_media.py                 # every project
    .venv/bin/python scripts/compress_media.py diapasao        # only these slugs
    .venv/bin/python scripts/compress_media.py --force diapasao  # re-encode even if up to date

For each `static/shots/<slug>/inside-<device>-<name>.webm|.mp4` it runs `apps.projects.video` (the
same encoder the backstage uses for uploads) and leaves beside it:

- `<stem>.webm` / `<stem>.mp4`: the large rendition. The new file replaces the old one only when it
  is smaller, or when the old one breaks a rule (codec, size, frame rate, audio, `faststart`): a
  recording that was already lean is not degraded by a second lossy pass;
- `<stem>.small.webm` / `<stem>.small.mp4`: the copy for phones;
- `<stem>.webp`: the poster, the first frame that is not blank (the note in `<stem>.webp.json` says so);
- `<stem>.webm.json`: what was done (settings generation, hashes, duration). When the files on disk
  still match it, the recording is skipped; `--force` re-encodes from whatever is there now.

Then `static/shots/manifest.json` is rebuilt by `scripts/capture.py`'s own writer.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil

# ffprobe from an argument list, in a development script.
import subprocess  # nosec B404
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from apps.projects import video

OUT = ROOT / "static" / "shots"
KEYS = [rendition.key for rendition in video.RENDITIONS]
LARGE_KEYS = ("webm", "mp4")
CODEC = {"webm": "vp9", "mp4": "h264"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def folder_bytes(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def recordings(slugs: list[str]) -> dict[Path, str]:
    """`{folder / stem: slug}` for every inside recording, small copies and temporary files left out."""
    found: dict[Path, str] = {}
    folders = [OUT / slug for slug in slugs] if slugs else sorted(p for p in OUT.iterdir() if p.is_dir())
    for folder in folders:
        for path in sorted([*folder.glob("inside-*.webm"), *folder.glob("inside-*.mp4")]):
            if ".small." in path.name:
                continue
            found[folder / path.name.rsplit(".", 1)[0]] = folder.name
    return found


def files_of(base: Path) -> dict[str, Path]:
    suffixes = {rendition.key: rendition.suffix for rendition in video.RENDITIONS}
    return {key: base.parent / f"{base.name}{suffix}" for key, suffix in suffixes.items()} | {
        "poster": base.parent / f"{base.name}.webp"
    }


def up_to_date(base: Path) -> bool:
    note = base.parent / f"{base.name}.webm.json"
    if not note.exists():
        return False
    data = json.loads(note.read_text(encoding="utf-8"))
    if data.get("settings") != video.SETTINGS_VERSION:
        return False
    recorded = data.get("sha256", {})
    return all(recorded.get(key) == sha256(path) for key, path in files_of(base).items())


def _faststart(path: Path) -> bool:
    """True when the MP4's index (`moov`) comes before its media (`mdat`)."""
    with open(path, "rb") as handle:
        while header := handle.read(8):
            if len(header) < 8:
                return False
            size, kind = int.from_bytes(header[:4], "big"), header[4:8]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:
                size = int.from_bytes(handle.read(8), "big") - 8
            if size < 8:
                return False
            handle.seek(size - 8, os.SEEK_CUR)
    return False


def conforms(path: Path, key: str) -> bool:
    """An existing large rendition that already follows every rule of the encoder."""
    if not path.exists():
        return False
    argv = [
        video.ffmpeg_path("ffprobe"),
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,avg_frame_rate,pix_fmt",
        "-of",
        "json",
        str(path),
    ]
    streams = json.loads(subprocess.run(argv, capture_output=True, check=True, timeout=60).stdout)["streams"]  # nosec B603
    if len(streams) != 1 or streams[0]["codec_type"] != "video":
        return False  # audio, subtitles or data ride along
    stream = streams[0]
    num, _, den = stream.get("avg_frame_rate", "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0
    width, height = video.fit(stream["width"], stream["height"], video.LARGE)
    return (
        stream["codec_name"] == CODEC[key]
        and (width, height) == (stream["width"], stream["height"])
        and fps <= video.MAX_FPS
        and stream.get("pix_fmt") == "yuv420p"
        and (key != "mp4" or _faststart(path))
    )


def note_poster(base: Path, source: Path, at: float) -> None:
    note = base.parent / f"{base.name}.webp.json"
    data = json.loads(note.read_text(encoding="utf-8")) if note.exists() else {}
    data["poster"] = f"Frame at {at:.1f} s of the recording {source.name}, taken by scripts/compress_media.py."
    note.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def compress(base: Path, force: bool) -> tuple[int, int] | None:
    """Encode one recording; returns (bytes before, bytes after) of its video files, or None if skipped."""
    files = files_of(base)
    if not force and up_to_date(base):
        print(f"  {base.relative_to(OUT)}: up to date")
        return None
    before = {key: files[key].stat().st_size for key in KEYS if files[key].exists()}
    # The larger of the two sources has been through the least loss (both are the same recording).
    source = max((files[key] for key in LARGE_KEYS if files[key].exists()), key=lambda path: path.stat().st_size)
    workdir = base.parent / f".encode-{secrets.token_hex(4)}"
    workdir.mkdir()
    try:
        result = video.transcode(source, workdir, base.name, roots=[OUT])
        kept = []
        for key in KEYS:
            new = result.renditions[key].path
            old = files[key]
            if key in LARGE_KEYS and old.exists() and old.stat().st_size <= new.stat().st_size and conforms(old, key):
                kept.append(key)
                continue
            os.replace(new, old)
        os.replace(result.poster.path, files["poster"])
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    note_poster(base, source, result.poster_at)
    after = {key: files[key].stat().st_size for key in KEYS}
    (base.parent / f"{base.name}.webm.json").write_text(
        json.dumps(
            {
                "settings": video.SETTINGS_VERSION,
                "source": source.name,
                "duration": result.duration,
                "poster_at": result.poster_at,
                "kept": kept,
                "capped": result.capped,
                "bytes": after,
                "sha256": {key: sha256(path) for key, path in files.items()},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    sizes = " ".join(f"{key} {before.get(key, 0) // 1024}->{after[key] // 1024} KB" for key in KEYS)
    extra = f" (kept: {', '.join(kept)})" if kept else ""
    print(f"  {base.relative_to(OUT)} [{result.duration:.0f} s, {result.seconds:.0f} s to encode]: {sizes}{extra}")
    return sum(before.values()), sum(after.values())


def main(arguments: list[str]) -> None:
    force = "--force" in arguments
    slugs = [argument for argument in arguments if argument != "--force"]
    unknown = [slug for slug in slugs if not (OUT / slug).is_dir()]
    if unknown:
        sys.exit(f"Unknown project folder(s): {', '.join(unknown)}")
    if not video.available():
        sys.exit("ffmpeg and ffprobe are needed (apt install ffmpeg).")
    total_before = folder_bytes(OUT)
    videos_before = videos_after = 0
    for base in recordings(slugs):
        sizes = compress(base, force)
        if sizes:
            videos_before += sizes[0]
            videos_after += sizes[1]

    from capture import write_manifest  # the manifest has a single writer

    write_manifest()
    total_after = folder_bytes(OUT)
    print(f"videos: {videos_before / 1e6:.2f} MB -> {videos_after / 1e6:.2f} MB (small copies included)")
    print(f"static/shots: {total_before / 1e6:.2f} MB -> {total_after / 1e6:.2f} MB")


if __name__ == "__main__":
    main(sys.argv[1:])
