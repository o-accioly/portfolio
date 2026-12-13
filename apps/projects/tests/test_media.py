"""Uploaded screen media: the validation pipeline, storage, and how the site picks it up."""

from __future__ import annotations

import io
import shutil
import tempfile
from pathlib import Path

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import translation
from PIL import Image

from apps.core import seed
from apps.projects import media, selectors, uploads
from apps.projects.models import Project, ProjectScreen, ScreenAsset

GPS_EXIF_TAG = 0x8825


def image_bytes(fmt: str = "PNG", size: tuple[int, int] = (120, 80), *, exif: bool = False, mode: str = "RGB") -> bytes:
    image = Image.new(mode, size, (200, 40, 40) if mode == "RGB" else (200, 40, 40, 128))
    buffer = io.BytesIO()
    kwargs = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "Camera Maker"  # Make
        data[0x0131] = "Secret Software"  # Software
        data[GPS_EXIF_TAG] = {2: (22.0, 54.0, 0.0), 4: (43.0, 12.0, 0.0)}
        kwargs["exif"] = data.tobytes()
    image.save(buffer, format=fmt, **kwargs)
    return buffer.getvalue()


def upload(name: str, content: bytes, content_type: str = "image/png") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=content_type)


WEBM = (
    b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04\x42\xf3\x81\x08\x42\x82\x84webm"
    + b"\x00" * 200
)
MP4 = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + b"\x00" * 200


class ImagePipelineTests(TestCase):
    def test_png_jpeg_webp_become_webp(self) -> None:
        for fmt, name in (("PNG", "a.png"), ("JPEG", "a.jpg"), ("WEBP", "a.webp")):
            with self.subTest(fmt=fmt):
                result = uploads.process(upload(name, image_bytes(fmt)), "full")
                self.assertEqual(result.extension, "webp")
                self.assertEqual(uploads.image_format(result.content[:16]), "WEBP")
                self.assertEqual((result.width, result.height), (120, 80))

    def test_metadata_is_stripped(self) -> None:
        source = image_bytes("JPEG", exif=True)
        self.assertIn(b"Secret Software", source)
        result = uploads.process(upload("photo.jpg", source), "cover")
        self.assertNotIn(b"Secret Software", result.content)
        self.assertNotIn(b"Camera Maker", result.content)
        with Image.open(io.BytesIO(result.content)) as stored:
            self.assertEqual(len(stored.getexif()), 0)
            self.assertNotIn("icc_profile", stored.info)
            self.assertNotIn("xmp", stored.info)

    def test_wide_covers_are_capped_and_full_pages_keep_their_height(self) -> None:
        cover = uploads.process(upload("c.png", image_bytes(size=(5120, 2000))), "cover")
        self.assertEqual(cover.width, uploads.MAX_WIDTH)
        page = uploads.process(upload("p.png", image_bytes(size=(1440, 9000))), "full")
        self.assertEqual((page.width, page.height), (1440, 9000))

    def test_full_pages_fit_webp_and_the_pixel_cap(self) -> None:
        page = uploads.process(upload("p.png", image_bytes(size=(2000, 20000))), "full")
        self.assertLessEqual(page.height, uploads.WEBP_MAX_SIDE)
        self.assertLessEqual(page.width * page.height, uploads.OUTPUT_MAX_PIXELS)

    def test_transparency_survives(self) -> None:
        result = uploads.process(upload("t.png", image_bytes(mode="RGBA")), "full")
        with Image.open(io.BytesIO(result.content)) as stored:
            self.assertEqual(stored.mode, "RGBA")

    def test_refused(self) -> None:
        svg = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'
        html = b"<!doctype html><script>alert(1)</script>"
        gif = b"GIF89a" + b"\x00" * 64
        polyglot = image_bytes("PNG") + b"<script>alert(1)</script>"
        cases = {
            "svg": upload("x.svg", svg, "image/svg+xml"),
            "svg renamed to png": upload("x.png", svg, "image/png"),
            "html renamed to png": upload("x.png", html, "image/png"),
            "gif": upload("x.gif", gif, "image/gif"),
            "png renamed to jpg": upload("x.jpg", image_bytes("PNG"), "image/jpeg"),
            "png without extension": upload("x", image_bytes("PNG")),
            "truncated png": upload("x.png", image_bytes("PNG")[:60]),
            "empty": upload("x.png", b""),
        }
        for label, file in cases.items():
            with self.subTest(case=label), self.assertRaises(ValidationError):
                uploads.process(file, "full")
        # A PNG with trailing bytes is decoded and re-encoded: the extra bytes never reach the disk.
        result = uploads.process(upload("poly.png", polyglot), "full")
        self.assertNotIn(b"<script>", result.content)

    def test_oversized_bytes(self) -> None:
        big = image_bytes() + b"\x00" * (uploads.IMAGE_MAX_BYTES + 1)
        with self.assertRaises(ValidationError) as caught:
            uploads.process(upload("big.png", big), "full")
        self.assertEqual(caught.exception.code, "too_large")

    def test_decompression_bomb(self) -> None:
        # A tiny PNG that claims 20000 x 20000 pixels.
        bomb = image_bytes("PNG", size=(20000, 20000))
        self.assertLess(len(bomb), uploads.IMAGE_MAX_BYTES)
        with self.assertRaises(ValidationError):
            uploads.process(upload("bomb.png", bomb), "full")

    def test_global_pillow_limit_is_untouched(self) -> None:
        before = Image.MAX_IMAGE_PIXELS
        uploads.process(upload("a.png", image_bytes()), "full")
        self.assertEqual(Image.MAX_IMAGE_PIXELS, before)


class VideoPipelineTests(TestCase):
    def test_magic_bytes_and_extension_must_agree(self) -> None:
        self.assertEqual(uploads.process(upload("a.webm", WEBM, "video/webm"), "video_webm").extension, "webm")
        self.assertEqual(uploads.process(upload("a.mp4", MP4, "video/mp4"), "video_mp4").extension, "mp4")
        cases = {
            "mp4 as webm": (upload("a.webm", MP4), "video_webm"),
            "webm as mp4": (upload("a.mp4", WEBM), "video_mp4"),
            "renamed": (upload("a.mp4", MP4.replace(b"ftyp", b"free")), "video_mp4"),
            "html": (upload("a.webm", b"<html>" + b"\x00" * 64), "video_webm"),
            "wrong extension": (upload("a.mov", MP4), "video_mp4"),
            "matroska that is not webm": (upload("a.webm", WEBM.replace(b"webm", b"mkvx")), "video_webm"),
        }
        for label, (file, kind) in cases.items():
            with self.subTest(case=label), self.assertRaises(ValidationError):
                uploads.process(file, kind)

    def test_video_size_cap(self) -> None:
        big = WEBM + b"\x00" * uploads.VIDEO_MAX_BYTES
        with self.assertRaises(ValidationError):
            uploads.process(upload("big.webm", big), "video_webm")


class StorageTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.root = tempfile.mkdtemp(prefix="portfolio-media-")
        self.override = override_settings(MEDIA_ROOT=self.root)
        self.override.enable()
        self.project = Project.objects.get(slug="zipzap")
        self.screen = self.project.screens.filter(section="monitor", key="home").first()
        self.audited: list[dict] = []

    def tearDown(self) -> None:
        self.override.disable()
        shutil.rmtree(self.root, ignore_errors=True)

    def record(self, asset, changes) -> None:
        self.audited.append(changes)

    def store(self, kind: str = "full", device: str = "laptop", size=(1440, 3000)) -> ScreenAsset:
        with self.captureOnCommitCallbacks(execute=True):
            return media.store(self.screen, device, kind, upload("a.png", image_bytes(size=size)), then=self.record)

    def test_random_name_under_the_project_folder(self) -> None:
        asset = self.store()
        path = Path(asset.file.path)
        self.assertTrue(path.exists())
        self.assertTrue(asset.file.name.startswith("projects/zipzap/"))
        self.assertRegex(path.name, r"^[0-9a-f]{32}\.webp$")
        self.assertEqual(asset.bytes, path.stat().st_size)
        self.assertEqual(len(asset.sha256), 64)

    def test_replacing_deletes_the_old_file_after_commit(self) -> None:
        first = Path(self.store().file.path)
        second = self.store(size=(1440, 1800))
        self.assertFalse(first.exists())
        self.assertTrue(Path(second.file.path).exists())
        self.assertEqual(ScreenAsset.objects.count(), 1)
        self.assertEqual(self.audited[-1]["file"][0]["height"], 3000)

    def test_failure_after_writing_removes_the_new_file(self) -> None:
        def boom(asset, changes):
            raise RuntimeError("audit failed")

        with self.assertRaises(RuntimeError):
            media.store(self.screen, "laptop", "full", upload("a.png", image_bytes()), then=boom)
        self.assertFalse(ScreenAsset.objects.exists())
        self.assertEqual(list(Path(self.root).rglob("*.webp")), [])

    def test_removing_and_cascades_delete_files(self) -> None:
        asset = self.store()
        path = Path(asset.file.path)
        with self.captureOnCommitCallbacks(execute=True):
            media.remove(asset, then=self.record)
        self.assertFalse(path.exists())
        other = Path(self.store().file.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.screen.delete()
        self.assertFalse(other.exists())

    def test_one_file_per_screen_device_and_kind(self) -> None:
        asset = self.store()
        with self.assertRaises(IntegrityError), transaction.atomic():
            ScreenAsset.objects.create(screen=self.screen, device="laptop", kind="full", file="x", bytes=1, sha256="0")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ScreenAsset.objects.create(screen=self.screen, device="fridge", kind="full", file="x", bytes=1, sha256="0")
        self.assertTrue(asset.pk)

    def test_uploaded_file_wins_over_the_static_capture(self) -> None:
        with translation.override("en"):
            before = selectors.project_detail("zipzap")["shots"]["laptop"][0]
        self.assertIn("/static/", before.full)
        asset = self.store(size=(1440, 2880))
        cover = self.store(kind="cover", size=(1440, 900))
        with translation.override("en"):
            card = selectors.project_detail("zipzap")
        shot = card["shots"]["laptop"][0]
        self.assertEqual(shot.full, asset.file.url)
        self.assertEqual((shot.width, shot.height), (1440, 2880))
        self.assertEqual(shot.top, cover.file.url)
        # Other devices still use the static captures.
        self.assertIn("/static/", card["shots"]["phone"][0].full)

    def test_full_only_upload_replaces_the_old_home_cover_in_mockups(self) -> None:
        asset = self.store()
        response = self.client.get("/en/projects/zipzap/")
        shot = response.context["project"]["shots"]["laptop"][0]
        self.assertEqual(shot.full, asset.file.url)
        self.assertEqual(shot.top, asset.file.url)
        self.assertNotContains(response, "/static/shots/zipzap/laptop-home.webp")
        self.assertContains(response, f'src="{asset.file.url}"')

    def test_a_screen_that_exists_only_as_uploads_shows_up(self) -> None:
        screen = ProjectScreen.objects.create(project=self.project, section="inside", key="novo", caption="Novo")
        # The real conversion is covered by test_video.py; here only how the site picks the files up.
        converted = {
            kind: uploads.ProcessedFile(content=WEBM if ext == "webm" else MP4, extension=ext, width=1280, height=800)
            for kind, ext in [
                ("video_webm", "webm"),
                ("video_mp4", "mp4"),
                ("small_webm", "webm"),
                ("small_mp4", "mp4"),
            ]
        }
        converted["poster"] = uploads.ProcessedFile(content=image_bytes("WEBP"), extension="webp", width=120, height=80)
        with self.captureOnCommitCallbacks(execute=True):
            asset = media.store(screen, "laptop", "full", upload("a.png", image_bytes()), then=self.record)
            job = media.enqueue(
                screen, "laptop", "video_webm", upload("a.webm", WEBM, "video/webm"), None, then=self.record
            )
            video = media.finish(job, converted, then=self.record)
        with translation.override("en"):
            inside = selectors.project_detail("zipzap")["inside"]
        item = next(shot for shot in inside if shot["name"] == "novo")
        self.assertEqual(item["src"], asset.file.url)
        self.assertEqual(item["webm"], video.file.url)
        self.assertEqual(item["caption"], "Novo")

    def test_listing_query_count_is_unchanged_by_uploads(self) -> None:
        self.store()
        self.store(device="phone", size=(390, 2000))
        cache.clear()
        with translation.override("en"), self.assertNumQueries(4):
            selectors.project_cards()

    def test_warm_pages_stay_query_free_and_edits_show_next_request(self) -> None:
        self.client.get("/en/projects/zipzap/")
        with self.assertNumQueries(0):
            self.client.get("/en/projects/zipzap/")
        asset = self.store()
        self.assertContains(self.client.get("/en/projects/zipzap/"), asset.file.url)

    def test_loading_the_seed_keeps_uploads(self) -> None:
        asset = self.store()
        module = seed.module("projects")
        from django.apps import apps as django_apps

        module.load(seed.getter("projects", django_apps.get_model), seed.read(module.FILE))
        self.assertTrue(ScreenAsset.objects.filter(pk=asset.pk).exists())
