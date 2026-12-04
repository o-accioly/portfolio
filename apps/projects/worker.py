"""The video queue: claim a `TranscodeJob`, convert it, record the result (`manage.py media_worker`).

Several workers may run at once: a job is claimed with `SELECT … FOR UPDATE SKIP LOCKED`, so two of
them never take the same one. A failed attempt goes back to the queue with a growing delay, up to
`TranscodeJob.MAX_ATTEMPTS`; a job left "converting" by a worker that died is taken again once it is
older than `STALE_AFTER`. Only this module (and the process running it) needs ffmpeg.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import request_audit

from . import media, uploads
from .models import AssetKind, ScreenAsset, TranscodeJob, remove_file_on_commit

log = logging.getLogger(__name__)

#: Seconds before the second and the third attempt.
BACKOFF = (30, 120)
#: A job "converting" for longer than this was left behind by a worker that stopped.
STALE_AFTER = timedelta(seconds=uploads.TRANSCODE_TIMEOUT + 300)
Status = TranscodeJob.Status


def claim(now=None) -> TranscodeJob | None:
    """Take the oldest job that is due, or None. Jobs locked by another worker are skipped."""
    now = now or timezone.now()
    stale = now - STALE_AFTER
    with transaction.atomic():
        # Left behind too many times: give up on it.
        TranscodeJob.objects.filter(
            status=Status.RUNNING, started_at__lt=stale, attempts__gte=TranscodeJob.MAX_ATTEMPTS
        ).update(status=Status.FAILED, error="The conversion stopped before finishing.", finished_at=now)
        due = Q(status=Status.PENDING, run_after__lte=now) | Q(status=Status.RUNNING, started_at__lt=stale)
        job = (
            TranscodeJob.objects.select_for_update(skip_locked=True)
            .filter(due)
            .order_by("run_after", "created_at", "pk")
            .first()
        )
        if job is None:
            return None
        job.status = Status.RUNNING
        job.attempts += 1
        job.started_at = now
        job.save(update_fields=["status", "attempts", "started_at", "updated_at"])
    return job


def fail(job: TranscodeJob, message: str, now=None) -> str:
    """Back to the queue with a delay, or failed for good after the last attempt; returns the status."""
    now = now or timezone.now()
    with transaction.atomic():
        current = TranscodeJob.objects.select_for_update().filter(pk=job.pk).first()
        if current is None:
            return ""
        current.error = message[:200]
        if current.attempts >= TranscodeJob.MAX_ATTEMPTS:
            current.status = Status.FAILED
            current.finished_at = now
            remove_file_on_commit(current.original.name)  # nothing will read it again
            current.original = ""
        else:
            current.status = Status.PENDING
            current.run_after = now + timedelta(seconds=BACKOFF[min(current.attempts, len(BACKOFF)) - 1])
        current.save()
    return current.status


def convert(job: TranscodeJob) -> dict[AssetKind, uploads.ProcessedFile]:
    name = job.original.name
    if not name:
        raise ValidationError("The uploaded original is gone.", code="missing")
    with default_storage.open(name, "rb") as handle:
        content = handle.read(uploads.VIDEO_MAX_BYTES + 1)
    if len(content) > uploads.VIDEO_MAX_BYTES:
        raise ValidationError("File too large.", code="too_large")
    return uploads.transcode(content, name.rsplit(".", 1)[-1])


def audit(job: TranscodeJob) -> Callable[[ScreenAsset, dict[str, list[Any]]], None]:
    """The audit entry of a finished conversion, in the uploader's name."""

    def record(asset: ScreenAsset, changes: dict[str, list[Any]]) -> None:
        request_audit(
            None,
            "media.upload",
            asset,
            changes={"device": [None, job.device], "kind": [None, job.kind], **changes},
            actor=job.uploaded_by,
        )

    return record


def run(job: TranscodeJob, converter: Callable[[TranscodeJob], dict] | None = None) -> str:
    """Convert one claimed job and record the outcome; returns the job's status afterwards."""
    try:
        files = (converter or convert)(job)
        asset = media.finish(job, files, then=audit(job))
    except ValidationError as error:
        log.warning("video job %s failed (attempt %s): %s", job.pk, job.attempts, " ".join(error.messages))
        return fail(job, " ".join(error.messages))
    except Exception:
        log.exception("video job %s failed (attempt %s)", job.pk, job.attempts)
        return fail(job, "Unexpected error while converting the video.")
    if asset is None:
        log.info("video job %s vanished while converting", job.pk)
        return ""
    log.info("video job %s done", job.pk)
    return Status.DONE
