"""Write side of the screen media: store, replace and remove a `ScreenAsset`.

Every write runs in one transaction with the caller's own bookkeeping (`then`, the backstage's audit
entry), so the row, its file and the record of who did it land together or not at all:

- the new file is written first; if anything after it fails, it is deleted before the error goes on;
- the file it replaces, or the file of a removed asset, is deleted only after the commit
  (`models.remove_file_on_commit`), so a rollback never leaves a row pointing at nothing.

An uploaded video (WebM or MP4) is only validated in the request and queued (`enqueue`): the original
waits in a `TranscodeJob` until `manage.py media_worker` converts it and calls `finish`, which writes
five assets in one transaction (the large WebM and MP4, their phone copies and a fresh poster, so the
recording and its still always match), closes the job and drops the original. `store` with a video
kind converts on the spot (needs ffmpeg; used outside the web process).
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from typing import Any

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from . import uploads
from .models import AssetKind, ProjectScreen, ScreenAsset, TranscodeJob, remove_file_on_commit

AfterWrite = Callable[[ScreenAsset, dict[str, list[Any]]], None]


def describe(asset: ScreenAsset | None) -> dict[str, Any] | None:
    """What an audit entry keeps of an asset: never the stored path, only what identifies the content."""
    if asset is None or not asset.pk:
        return None
    return {"bytes": asset.bytes, "sha256": asset.sha256[:16], "width": asset.width, "height": asset.height}


def _put(screen: ProjectScreen, device: str, kind: str, processed: uploads.ProcessedFile, written: list[str]):
    """Write one file and upsert its row (inside the caller's transaction); returns (asset, before)."""
    asset = ScreenAsset.objects.select_for_update().filter(screen=screen, device=device, kind=kind).first()
    before = describe(asset)
    old_name = asset.file.name if asset else ""
    if asset is None:
        asset = ScreenAsset(screen=screen, device=device, kind=AssetKind(kind))
    asset.extension = processed.extension
    asset.width, asset.height = processed.width, processed.height
    asset.bytes = processed.size
    asset.sha256 = processed.sha256
    asset.file.save("upload", ContentFile(processed.content), save=False)
    written.append(asset.file.name)
    asset.save()
    remove_file_on_commit(old_name)
    return asset, before


def _write(
    screen: ProjectScreen, device: str, kind: str, files: dict[AssetKind, uploads.ProcessedFile], written: list[str]
) -> tuple[ScreenAsset, dict[str, list[Any]]]:
    """Upsert the `kind` asset and, for a video, its sibling renditions and poster (caller's transaction)."""
    others = dict(files)
    asset, before = _put(screen, device, kind, others.pop(AssetKind(kind)), written)
    changes: dict[str, list[Any]] = {"file": [before, describe(asset)]}
    if others:
        was, now = {}, {}
        for other_kind, other in others.items():
            other_asset, other_before = _put(screen, device, other_kind, other, written)
            was[str(other_kind)], now[str(other_kind)] = other_before, describe(other_asset)
        changes["renditions"] = [was, now]
    return asset, changes


def _forget(written: list[str]) -> None:
    for name in written:
        with suppress(OSError):
            default_storage.delete(name)


def store(screen: ProjectScreen, device: str, kind: str, upload: UploadedFile, then: AfterWrite) -> ScreenAsset:
    """Validate `upload` and make it the `kind` file of `screen` on `device` (replacing any previous one).

    A video is converted here and also replaces the other renditions and the poster of that screen and
    device; the backstage queues videos with `enqueue` instead, so the web process never runs ffmpeg.
    """
    processed = uploads.process(upload, kind)  # ValidationError before any write
    files = {AssetKind(kind): processed}
    if kind in uploads.UPLOADED_VIDEO_KINDS:
        files = uploads.transcode(processed)  # ValidationError before any write, too
    written: list[str] = []
    try:
        with transaction.atomic():
            asset, changes = _write(screen, device, kind, files, written)
            then(asset, changes)
    except BaseException:
        _forget(written)
        raise
    return asset


JobWrite = Callable[[TranscodeJob, dict[str, list[Any]]], None]


def enqueue(
    screen: ProjectScreen, device: str, kind: str, upload: UploadedFile, user: Any, then: JobWrite
) -> TranscodeJob:
    """Validate an uploaded video and queue it for the worker (replacing a queued or failed one)."""
    if kind not in uploads.UPLOADED_VIDEO_KINDS:
        raise ValidationError("Only a WebM or MP4 video is converted.", code="kind")
    processed = uploads.process(upload, kind)  # magic bytes, extension and size, before any write
    new_name = ""
    try:
        with transaction.atomic():
            # A job of the same screen and device that has not started yet is superseded.
            for stale in TranscodeJob.objects.select_for_update().filter(
                screen=screen, device=device, status__in=[TranscodeJob.Status.PENDING, TranscodeJob.Status.FAILED]
            ):
                stale.delete()  # its original goes after the commit
            job = TranscodeJob(
                screen=screen,
                device=device,
                kind=kind,
                bytes=processed.size,
                sha256=processed.sha256,
                uploaded_by=user if getattr(user, "is_authenticated", False) else None,
            )
            job.extension = processed.extension
            job.original.save("upload", ContentFile(processed.content), save=False)
            new_name = job.original.name
            job.save()
            then(
                job, {"original": [None, {"bytes": job.bytes, "sha256": job.sha256[:16]}], "status": [None, "pending"]}
            )
    except BaseException:
        if new_name:
            with suppress(OSError):
                default_storage.delete(new_name)
        raise
    return job


def finish(job: TranscodeJob, files: dict[AssetKind, uploads.ProcessedFile], then: AfterWrite) -> ScreenAsset | None:
    """Worker side: write the converted files, close the job and drop its original, all or nothing.

    Returns None when the job vanished meanwhile (its screen was deleted, or a newer upload replaced it).
    """
    written: list[str] = []
    try:
        with transaction.atomic():
            current = TranscodeJob.objects.select_for_update().select_related("screen").filter(pk=job.pk).first()
            if current is None:
                return None
            asset, changes = _write(current.screen, current.device, current.kind, files, written)
            original = current.original.name
            current.status = TranscodeJob.Status.DONE
            current.error = ""
            current.original = ""
            current.finished_at = timezone.now()
            current.save(update_fields=["status", "error", "original", "finished_at", "updated_at"])
            remove_file_on_commit(original)
            then(asset, {**changes, "job": [current.pk, current.status]})
    except BaseException:
        _forget(written)
        raise
    return asset


def remove(asset: ScreenAsset, then: AfterWrite) -> None:
    """Delete `asset`; its file goes after the commit (see `models._asset_deleted`)."""
    with transaction.atomic():
        before = describe(asset)
        then(asset, {"file": [before, None]})
        asset.delete()


def total_bytes() -> tuple[int, int]:
    """How many uploaded files there are and how much they weigh."""
    totals = ScreenAsset.objects.aggregate(count=Count("pk"), weight=Sum("bytes"))
    return totals["count"] or 0, totals["weight"] or 0
