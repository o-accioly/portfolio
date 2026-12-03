"""The video queue: upload queues a job, the worker claims, retries, fails or publishes it."""

from __future__ import annotations

import io
import shutil
import tempfile
import threading
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.backstage.models import AuditLog
from apps.backstage.tests.base import BackstageTestCase, make_user
from apps.projects import media, uploads, video, worker
from apps.projects.models import Project, ProjectScreen, ScreenAsset, TranscodeJob

WEBM = (
    b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04\x42\xf3\x81\x08\x42\x82\x84webm"
    + b"\x00" * 200
)
Status = TranscodeJob.Status


def webp() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 40), (20, 90, 160)).save(buffer, format="WEBP")
    return buffer.getvalue()


def converted(*args) -> dict:
    """What a successful conversion hands back (the real one is covered by test_video.py)."""
    files = {
        kind: uploads.ProcessedFile(content=WEBM + kind.encode(), extension=ext, width=1280, height=800)
        for kind, ext in [("video_webm", "webm"), ("video_mp4", "mp4"), ("small_webm", "webm"), ("small_mp4", "mp4")]
    }
    files["poster"] = uploads.ProcessedFile(content=webp(), extension="webp", width=64, height=40)
    return files


def broken(job) -> dict:
    raise ValidationError("ffmpeg could not convert this video.")


class MediaRootMixin:
    def use_media_root(self) -> None:
        cache.clear()
        root = tempfile.mkdtemp(prefix="portfolio-worker-")
        override = override_settings(MEDIA_ROOT=root)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, root, True)
        self.root = Path(root)

    def queue(self, screen: ProjectScreen, user=None, device: str = "laptop") -> TranscodeJob:
        with self.captureOnCommitCallbacks(execute=True):
            return media.enqueue(
                screen, device, "video_webm", SimpleUploadedFile("a.webm", WEBM), user, then=lambda job, c: None
            )


class QueueTests(MediaRootMixin, TestCase):
    def setUp(self) -> None:
        self.use_media_root()
        self.project = Project.objects.get(slug="zipzap")
        self.screen = ProjectScreen.objects.create(project=self.project, section="inside", key="rec", caption="Rec")
        self.user = make_user("uploader", "editor")

    def test_upload_stores_the_original_privately_and_writes_no_asset(self) -> None:
        job = self.queue(self.screen, self.user)
        self.assertEqual((job.status, job.attempts, job.uploaded_by), (Status.PENDING, 0, self.user))
        self.assertRegex(job.original.name, r"^transcode/[0-9a-f]{32}\.webm$")  # not under projects/
        self.assertTrue(default_storage.exists(job.original.name))
        self.assertFalse(ScreenAsset.objects.exists())
        with self.assertRaises(ValidationError):  # images and bad bytes never reach the queue
            media.enqueue(self.screen, "laptop", "full", SimpleUploadedFile("a.png", b"x"), None, lambda j, c: None)
        with self.assertRaises(ValidationError):
            media.enqueue(self.screen, "laptop", "video_webm", SimpleUploadedFile("a.webm", b"<html>"), None, None)

    def test_a_new_upload_replaces_the_waiting_one(self) -> None:
        first = self.queue(self.screen)
        with self.captureOnCommitCallbacks(execute=True):
            second = self.queue(self.screen)
        self.assertEqual(list(TranscodeJob.objects.values_list("pk", flat=True)), [second.pk])
        self.assertFalse(default_storage.exists(first.original.name))

    def test_success_writes_five_assets_drops_the_original_and_audits_as_the_uploader(self) -> None:
        job = self.queue(self.screen, self.user)
        original = job.original.name
        claimed = worker.claim()
        self.assertEqual((claimed.pk, claimed.status, claimed.attempts), (job.pk, Status.RUNNING, 1))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(worker.run(claimed, converter=converted), Status.DONE)
        kinds = set(ScreenAsset.objects.filter(screen=self.screen, device="laptop").values_list("kind", flat=True))
        self.assertEqual(kinds, {"video_webm", "video_mp4", "small_webm", "small_mp4", "poster"})
        job.refresh_from_db()
        self.assertEqual((job.status, job.original.name), (Status.DONE, ""))
        self.assertFalse(default_storage.exists(original))
        entry = AuditLog.objects.get(action="media.upload")
        self.assertEqual(entry.actor, self.user)
        self.assertEqual(entry.target_id, str(ScreenAsset.objects.get(screen=self.screen, kind="video_webm").pk))
        self.assertIn("renditions", entry.changes)
        self.assertIsNone(worker.claim())  # nothing left

    def test_retries_with_backoff_then_fails_after_three_attempts(self) -> None:
        job = self.queue(self.screen)
        now = timezone.now()
        delays = []
        for attempt in (1, 2, 3):
            claimed = worker.claim(now)
            self.assertEqual(claimed.attempts, attempt)
            failed_at = timezone.now()
            with self.captureOnCommitCallbacks(execute=True):
                status = worker.run(claimed, converter=broken)
            job.refresh_from_db()
            if attempt < 3:
                self.assertEqual(status, Status.PENDING)
                delays.append(int((job.run_after - failed_at).total_seconds()))
                self.assertIsNone(worker.claim(now))  # not due yet
                now = job.run_after + timedelta(seconds=1)
        self.assertEqual(delays, [30, 120])
        self.assertEqual(job.status, Status.FAILED)
        self.assertIn("could not convert", job.error)
        self.assertEqual(job.original.name, "")
        self.assertFalse(ScreenAsset.objects.exists())
        self.assertIsNone(worker.claim(now + timedelta(days=1)))

    def test_a_job_left_converting_by_a_dead_worker_is_taken_again(self) -> None:
        job = self.queue(self.screen)
        start = timezone.now()
        self.assertEqual(worker.claim(start).pk, job.pk)
        self.assertIsNone(worker.claim(start + timedelta(minutes=1)))  # another worker has it
        again = worker.claim(start + worker.STALE_AFTER + timedelta(seconds=1))
        self.assertEqual((again.pk, again.attempts), (job.pk, 2))

    def test_a_job_whose_screen_was_deleted_vanishes_quietly(self) -> None:
        job = self.queue(self.screen)
        claimed = worker.claim()
        with self.captureOnCommitCallbacks(execute=True):
            self.screen.delete()
        self.assertEqual(worker.run(claimed, converter=converted), "")
        self.assertFalse(ScreenAsset.objects.exists())
        self.assertFalse(default_storage.exists(job.original.name))

    def test_command_once_and_missing_ffmpeg(self) -> None:
        self.queue(self.screen)
        with (
            mock.patch.object(video, "available", return_value=False),
            self.assertRaisesMessage(CommandError, "not installed"),
        ):
            call_command("media_worker", "--once")
        out = io.StringIO()
        with (
            mock.patch.object(video, "available", return_value=True),
            mock.patch.object(worker, "convert", side_effect=converted),
            self.captureOnCommitCallbacks(execute=True),
        ):
            call_command("media_worker", "--once", stdout=out)
        self.assertIn("done", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("media_worker", "--healthy")  # no loop ran here


class SkipLockedTests(MediaRootMixin, TransactionTestCase):
    """Two workers at once: the second one skips the job the first holds and takes the next."""

    serialized_rollback = True

    def setUp(self) -> None:
        self.use_media_root()
        project = Project.objects.get(slug="zipzap")
        self.screen = ProjectScreen.objects.create(project=project, section="inside", key="rec", caption="Rec")

    def queue(self, screen, user=None, device="laptop") -> TranscodeJob:
        return media.enqueue(
            screen, device, "video_webm", SimpleUploadedFile("a.webm", WEBM), user, then=lambda job, c: None
        )

    def test_two_workers_never_take_the_same_job(self) -> None:
        older = self.queue(self.screen, device="laptop")
        newer = self.queue(self.screen, device="phone")
        holding, release = threading.Event(), threading.Event()
        seen: list[int] = []

        def first_worker() -> None:
            try:
                with transaction.atomic():
                    job = TranscodeJob.objects.select_for_update(skip_locked=True).order_by("created_at").first()
                    seen.append(job.pk)
                    holding.set()
                    release.wait(10)
            finally:
                connection.close()

        thread = threading.Thread(target=first_worker)
        thread.start()
        self.assertTrue(holding.wait(10))
        try:
            second = worker.claim()
        finally:
            release.set()
            thread.join(10)
        self.assertEqual(seen, [older.pk])
        self.assertEqual(second.pk, newer.pk)


class UploadViewTests(MediaRootMixin, BackstageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.use_media_root()
        self.user = self.sign_in("editor")
        self.project = Project.objects.get(slug="zipzap")
        self.screen = ProjectScreen.objects.create(project=self.project, section="inside", key="rec", caption="Rec")
        self.url = reverse("backstage:project_media", args=[self.project.pk])

    def post(self, kind: str):
        upload = SimpleUploadedFile("a.webm", WEBM, content_type="video/webm")
        data = {"action": "upload", "screen": self.screen.pk, "device": "laptop", "kind": kind, "file": upload}
        return self.client.post(self.url, data)

    def test_upload_returns_at_once_with_a_pending_job_and_the_page_shows_it(self) -> None:
        with mock.patch.object(uploads, "transcode") as transcode:
            response = self.post("video_webm")
        transcode.assert_not_called()  # the web process never converts
        self.assertEqual(response.status_code, 302)
        job = TranscodeJob.objects.get()
        self.assertEqual((job.status, job.uploaded_by, job.device), (Status.PENDING, self.user, "laptop"))
        self.assertFalse(ScreenAsset.objects.exists())
        self.assertEqual(AuditLog.objects.filter(action="media.upload", target_id=str(job.pk)).count(), 1)
        page = self.client.get(self.url).content.decode()
        self.assertIn('data-job="pending"', page)
        TranscodeJob.objects.filter(pk=job.pk).update(status=Status.FAILED, error="Video too long.")
        page = self.client.get(self.url).content.decode()
        self.assertIn('data-job="failed"', page)
        self.assertIn("Video too long.", page)

    def test_phone_copies_are_listed_but_not_uploadable(self) -> None:
        page = self.client.get(self.url).content.decode()
        self.assertIn("WebM video for phones", page)
        self.assertNotIn('<option value="small_webm"', page)
        self.post("small_webm")
        self.assertFalse(TranscodeJob.objects.exists())
        self.assertFalse(ScreenAsset.objects.exists())
