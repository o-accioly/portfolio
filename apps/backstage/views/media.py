"""Screens and media: per project, every screen on every device, with what is shown and where it comes from.

One page, several writes, each with its own codename (`action_permissions`):

| `action`        | needs            | does                                                    |
|-----------------|------------------|---------------------------------------------------------|
| `upload`        | `media.upload`   | validates and stores a file; a video is queued for the   |
|                 |                  | worker (`manage.py media_worker`), which converts it     |
| `remove`        | `media.delete`   | removes an uploaded file (the static capture comes back) |
| `caption`       | `projects.edit`  | the screen's caption in three languages                 |
| `add_screen`    | `projects.edit`  | a new screen (monitor page or inside gallery)           |
| `move`          | `projects.edit`  | one step up or down in its section                       |
| `delete_screen` | `media.delete`   | the screen row and its uploaded files                    |

Every screen and asset id in a POST is looked up *inside this project*: anything else is a 404.
The request body is capped before it is parsed (`LimitedUploadHandler`), so an oversized upload is
cut off while it streams instead of filling the disk first.
"""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.uploadhandler import StopUpload, TemporaryFileUploadHandler
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q, Sum
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import override
from django.views.generic import TemplateView

from apps.projects import media as media_service
from apps.projects import uploads
from apps.projects.devices import DEVICES
from apps.projects.models import AssetKind, Project, ProjectScreen, ScreenAsset, TranscodeJob
from apps.projects.shots import _manifest

from ..audit import record_audit
from ..forms import CaptionForm, ScreenForm, UploadForm
from ..listing import BackstageListView
from ..mixins import Gated

#: Biggest request body the media page accepts (the largest file plus room for the form fields).
BODY_LIMIT = uploads.VIDEO_MAX_BYTES + 512 * 1024
KINDS_BY_SECTION = {
    ProjectScreen.Section.MONITOR: (AssetKind.FULL, AssetKind.COVER),
    ProjectScreen.Section.INSIDE: (
        AssetKind.FULL,
        AssetKind.POSTER,
        AssetKind.VIDEO_WEBM,
        AssetKind.VIDEO_MP4,
        AssetKind.SMALL_WEBM,
        AssetKind.SMALL_MP4,
    ),
}
#: Shown on the page but never uploaded by hand: the worker writes them from the uploaded video.
DERIVED_KINDS = frozenset({AssetKind.SMALL_WEBM, AssetKind.SMALL_MP4})


class LimitedUploadHandler(TemporaryFileUploadHandler):
    """Stops storing the upload once it passes `BODY_LIMIT`, whatever Content-Length said.

    The fields before the file (the action, the screen) are still parsed, so the page can say why;
    the rest of the body is read and thrown away, never written to disk.
    """

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        self.declared = content_length or 0
        self.total = 0
        return super().handle_raw_input(input_data, META, content_length, boundary, encoding)

    def receive_data_chunk(self, raw_data, start):
        self.total += len(raw_data)
        if self.declared > BODY_LIMIT or self.total > BODY_LIMIT:
            self.request._upload_too_large = True  # type: ignore[union-attr]
            raise StopUpload(connection_reset=False)
        return super().receive_data_chunk(raw_data, start)


class MediaIndexView(BackstageListView):
    """Every project with its screens and uploads, as the door to each media page."""

    module = "media"
    template_name = "backstage/media/index.html"
    partial_template_name = "backstage/media/_results.html"
    title = "Screens and media"
    nav_key = "media"
    caption = "Screens by project"
    search_fields = ("name", "slug")
    search_label = "Search projects"
    sorts = {"position": ("Position", "position"), "name": ("Name", "name"), "files": ("Files", "asset_total")}
    default_sort = "position"

    def base_queryset(self):
        return Project.objects.annotate(
            monitor_total=Count("screens", filter=Q(screens__section="monitor"), distinct=True),
            inside_total=Count("screens", filter=Q(screens__section="inside"), distinct=True),
            asset_total=Count("screens__assets", distinct=True),
            asset_bytes=Sum("screens__assets__bytes"),
        )


def _static_files(slug: str) -> dict[tuple[str, str], dict[tuple[str, str], dict[str, Any]]]:
    """What the static manifest provides, in the same shape as the uploads index."""
    from django.templatetags.static import static

    found: dict[tuple[str, str], dict[tuple[str, str], dict[str, Any]]] = {}
    entry = _manifest().get(slug, {})
    for page, devices in entry.get("pages", {}).items():
        for device, sizes in devices.items():
            files = found.setdefault(("monitor", page), {})
            if "full" in sizes:
                files[(device, "full")] = {
                    "url": static(f"shots/{slug}/{device}-{page}-full.webp"),
                    "width": sizes["full"][0],
                    "height": sizes["full"][1],
                }
            if "top" in sizes:
                files[(device, "cover")] = {
                    "url": static(f"shots/{slug}/{device}-{page}.webp"),
                    "width": sizes["top"][0],
                    "height": sizes["top"][1],
                }
    for item in entry.get("inside", []):
        files = found.setdefault(("inside", item.get("name", "")), {})
        device = item.get("device", "laptop")
        files[(device, "full")] = {
            "url": static(f"shots/{slug}/{item['file']}"),
            "width": item["size"][0],
            "height": item["size"][1],
        }
        videos = item.get("video", {})
        for kind, key in (
            ("video_webm", "webm"),
            ("video_mp4", "mp4"),
            ("small_webm", "small_webm"),
            ("small_mp4", "small_mp4"),
        ):
            if key in videos:
                files[(device, kind)] = {"url": static(f"shots/{slug}/{videos[key]}"), "width": 0, "height": 0}
    return found


class MediaView(Gated, TemplateView):
    module = "media"
    template_name = "backstage/media/project.html"
    nav_key = "media"
    action_permissions = {
        "upload": "media.upload",
        "remove": "media.delete",
        "delete_screen": "media.delete",
        "caption": "projects.edit",
        "add_screen": "projects.edit",
        "move": "projects.edit",
    }

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.method == "POST":
            request.upload_handlers = [LimitedUploadHandler(request)]
        return super().dispatch(request, *args, **kwargs)

    @property
    def project(self) -> Project:
        if not hasattr(self, "_project"):
            self._project = get_object_or_404(Project, pk=self.kwargs["pk"])
        return self._project

    def get_title(self) -> str:
        return self.project.name

    def _url(self, anchor: str = "") -> str:
        return reverse("backstage:project_media", args=[self.project.pk]) + (f"#{anchor}" if anchor else "")

    # ---- read ------------------------------------------------------------------------------------

    def screens(self, bound: dict[int, Any] | None = None) -> list[dict[str, Any]]:
        bound = bound or {}
        statics = _static_files(self.project.slug)
        open_jobs = TranscodeJob.objects.exclude(status=TranscodeJob.Status.DONE).order_by("-created_at", "-pk")
        screens = list(
            self.project.screens.prefetch_related("assets", Prefetch("jobs", queryset=open_jobs)).order_by(
                "section", "position", "pk"
            )
        )
        rows = []
        for screen in screens:
            uploaded = {(asset.device, asset.kind): asset for asset in screen.assets.all()}
            jobs: dict[str, TranscodeJob] = {}
            for job in screen.jobs.all():  # newest first: the first one per device is the one that counts
                jobs.setdefault(job.device, job)
            static_files = statics.get((screen.section, screen.key), {})
            kinds = KINDS_BY_SECTION[ProjectScreen.Section(screen.section)]
            devices = []
            for device in DEVICES:
                cells = []
                preview = None
                for kind in kinds:
                    asset = uploaded.get((device.key, kind))
                    fallback = static_files.get((device.key, kind))
                    if asset is not None:
                        cell = {
                            "source": "upload",
                            "url": asset.file.url,
                            "width": asset.width,
                            "height": asset.height,
                            "bytes": asset.bytes,
                            "asset_pk": asset.pk,
                            "updated": asset.updated_at,
                        }
                    elif fallback is not None:
                        cell = {"source": "static", **fallback}
                    else:
                        cell = {"source": ""}
                    cell.update(kind=kind, label=AssetKind(kind).label, is_video=kind in ScreenAsset.VIDEO_KINDS)
                    if preview is None and cell["source"] and not cell["is_video"]:
                        preview = cell
                    cells.append(cell)
                devices.append(
                    {
                        "key": device.key,
                        "size": f"{device.width} × {device.height}",
                        "ratio": f"{device.width} / {device.height}",
                        "cells": cells,
                        "preview": preview,
                        "video": next((c for c in cells if c["is_video"] and c["source"]), None),
                        "filled": any(c["source"] for c in cells),
                        "job": jobs.get(device.key),
                    }
                )
            rows.append(
                {
                    "screen": screen,
                    "caption_form": bound.get(screen.pk) or CaptionForm(instance=screen, prefix=f"cap-{screen.pk}"),
                    "devices": devices,
                    "kinds": [{"value": k, "label": AssetKind(k).label} for k in kinds if k not in DERIVED_KINDS],
                    "uploads": len(uploaded),
                }
            )
        return rows

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        rows = self.screens(kwargs.get("bound_captions"))
        totals = ScreenAsset.objects.filter(screen__project=self.project).aggregate(n=Count("pk"), weight=Sum("bytes"))
        jobs = [
            (row["screen"], device["key"], device["job"])
            for row in rows
            for device in row["devices"]
            if device["job"] is not None
        ]
        failed = [
            f"{screen.key} · {device}" for screen, device, job in jobs if job.status == TranscodeJob.Status.FAILED
        ]
        waiting = sum(1 for _, _, job in jobs if job.status != TranscodeJob.Status.FAILED)
        context.update(
            job_alerts=(
                [{"text": f"{len(failed)} video conversion(s) failed: {', '.join(failed)}. Upload the file again."}]
                if failed
                else []
            )
            + (
                [
                    {
                        "text": f"{waiting} video(s) waiting for the media worker or being converted. The page shows them once ready."
                    }
                ]
                if waiting
                else []
            ),
            max_attempts=TranscodeJob.MAX_ATTEMPTS,
        )
        context.update(
            project=self.project,
            monitor=[row for row in rows if row["screen"].section == ProjectScreen.Section.MONITOR],
            inside=[row for row in rows if row["screen"].section == ProjectScreen.Section.INSIDE],
            screen_form=kwargs.get("screen_form") or ScreenForm(project=self.project, prefix="new"),
            totals={"count": totals["n"] or 0, "bytes": totals["weight"] or 0},
            limits={"image": uploads.IMAGE_MAX_BYTES // uploads.MB, "video": uploads.VIDEO_MAX_BYTES // uploads.MB},
            public_url=self.public_url(),
        )
        return context

    def public_url(self) -> str:
        with override("en"):
            return reverse("projects:detail", args=[self.project.slug])

    # ---- write -----------------------------------------------------------------------------------

    def _screen(self, value: str | None) -> ProjectScreen:
        try:
            pk = int(value or "")
        except ValueError:
            raise Http404 from None
        return get_object_or_404(ProjectScreen, pk=pk, project=self.project)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        action = request.POST.get("action")
        if getattr(request, "_upload_too_large", False):
            messages.error(request, f"File too large: the limit is {uploads.VIDEO_MAX_BYTES // uploads.MB} MB.")
            return HttpResponseRedirect(self._url())
        handler = getattr(self, f"do_{action}", None)
        if handler is None:  # unreachable past the permission gate, kept as a second lock
            raise Http404
        return handler(request)

    def do_upload(self, request: HttpRequest) -> HttpResponse:
        screen = self._screen(request.POST.get("screen"))
        form = UploadForm(request.POST, request.FILES)
        allowed = {str(k) for k in KINDS_BY_SECTION[ProjectScreen.Section(screen.section)] if k not in DERIVED_KINDS}
        if not form.is_valid() or form.cleaned_data["kind"] not in allowed:
            messages.error(request, "Choose the device, the kind and the file.")
            return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))
        device, kind = form.cleaned_data["device"], form.cleaned_data["kind"]

        def audit(asset: ScreenAsset | TranscodeJob, changes: dict[str, list[Any]]) -> None:
            record_audit(
                request, "media.upload", asset, changes={"device": [None, device], "kind": [None, kind], **changes}
            )

        try:
            if kind in uploads.UPLOADED_VIDEO_KINDS:
                # Converted by the worker, never in this request: the web process has no ffmpeg.
                media_service.enqueue(screen, device, kind, form.cleaned_data["file"], request.user, then=audit)
            else:
                media_service.store(screen, device, kind, form.cleaned_data["file"], then=audit)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            if kind in uploads.UPLOADED_VIDEO_KINDS:
                messages.success(request, f"Video for {device} received: it shows on the site once it is converted.")
            else:
                messages.success(request, f"{AssetKind(kind).label} for {device} uploaded.")
        return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))

    def do_remove(self, request: HttpRequest) -> HttpResponse:
        try:
            pk = int(request.POST.get("asset") or "")
        except ValueError:
            raise Http404 from None
        asset = get_object_or_404(ScreenAsset.objects.select_related("screen"), pk=pk, screen__project=self.project)

        def audit(target: ScreenAsset, changes: dict[str, list[Any]]) -> None:
            record_audit(
                request,
                "media.delete",
                target,
                changes={"device": [target.device, None], "kind": [target.kind, None], **changes},
            )

        anchor = f"screen-{asset.screen_id}"
        media_service.remove(asset, then=audit)
        messages.success(request, "File removed. If there is a static capture, it shows again.")
        return HttpResponseRedirect(self._url(anchor))

    def do_caption(self, request: HttpRequest) -> HttpResponse:
        screen = self._screen(request.POST.get("screen"))
        before = {f: getattr(screen, f) for f in CaptionForm._meta.fields}
        form = CaptionForm(request.POST, instance=screen, prefix=f"cap-{screen.pk}")
        if not form.is_valid():
            messages.error(request, "Check the caption: English is required.")
            return self.render_to_response(self.get_context_data(bound_captions={screen.pk: form}))
        if not form.has_changed():
            messages.info(request, "Nothing changed.")
            return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))
        with transaction.atomic():
            form.save()
            changes = {f: [before[f], getattr(screen, f)] for f in form.changed_data}
            record_audit(request, "screen.edit", screen, changes=changes)
        messages.success(request, "Caption saved.")
        return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))

    def do_add_screen(self, request: HttpRequest) -> HttpResponse:
        form = ScreenForm(request.POST, project=self.project, prefix="new")
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(screen_form=form))
        with transaction.atomic():
            screen = form.save(commit=False)
            screen.project = self.project
            last = self.project.screens.filter(section=screen.section).aggregate(top=Max("position"))["top"]
            screen.position = (last or 0) + 1
            screen.save()
            record_audit(
                request, "screen.add", screen, changes={"section": [None, screen.section], "key": [None, screen.key]}
            )
        messages.success(request, "Screen created. Upload the files for each device.")
        return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))

    def do_move(self, request: HttpRequest) -> HttpResponse:
        screen = self._screen(request.POST.get("screen"))
        step = -1 if request.POST.get("direction") == "up" else 1
        with transaction.atomic():
            siblings = list(
                self.project.screens.select_for_update().filter(section=screen.section).order_by("position", "pk")
            )
            index = next(i for i, s in enumerate(siblings) if s.pk == screen.pk)
            other = index + step
            if 0 <= other < len(siblings):
                siblings[index], siblings[other] = siblings[other], siblings[index]
                before = [s.key for s in sorted(siblings, key=lambda s: (s.position, s.pk))]
                for position, item in enumerate(siblings):
                    if item.position != position:
                        item.position = position
                        item.save(update_fields=["position"])
                record_audit(request, "screen.reorder", screen, changes={"order": [before, [s.key for s in siblings]]})
        return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))

    def do_delete_screen(self, request: HttpRequest) -> HttpResponse:
        screen = self._screen(request.POST.get("screen"))
        if request.POST.get("confirm") != "1":
            messages.error(request, "Tick the confirmation to delete the screen.")
            return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))
        with transaction.atomic():
            record_audit(
                request,
                "screen.delete",
                screen,
                changes={"key": [screen.key, None], "uploads": [screen.assets.count(), 0]},
            )
            screen.delete()
        messages.success(request, "Screen deleted.")
        return HttpResponseRedirect(self._url())
