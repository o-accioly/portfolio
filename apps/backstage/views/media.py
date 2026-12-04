"""Screens and media of one project: every screen on every device, what is shown and where it comes from.

Each POST `action` needs its own codename (`MediaView.action_permissions`); videos are queued for the
media worker, never converted in the request. Every screen and asset id in a POST is looked up inside
this project (anything else is a 404), and the request body is capped while it streams
(`LimitedUploadHandler`), so an oversized upload never reaches the disk.
"""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.uploadhandler import StopUpload, TemporaryFileUploadHandler
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q, Sum
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBase, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import override
from django.views.generic import TemplateView

from apps.projects import media as media_service
from apps.projects import uploads
from apps.projects.devices import DEVICES
from apps.projects.models import (
    DERIVED_KINDS,
    UPLOADED_VIDEO_KINDS,
    VIDEO_KINDS,
    AssetKind,
    Project,
    ProjectScreen,
    ScreenAsset,
    TranscodeJob,
)
from apps.projects.shots import AssetRef, static_files

from ..audit import diff, record_audit, snapshot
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
            self.request._upload_too_large = True  # type: ignore[union-attr]  # set for this view's request; read in post()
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


def _cell(kind: str, asset: ScreenAsset | None, static: AssetRef | None) -> dict[str, Any]:
    """One kind of file of a screen on a device: the upload when there is one, else the static capture."""
    cell: dict[str, Any] = {"kind": kind, "label": AssetKind(kind).label, "is_video": kind in VIDEO_KINDS}
    if asset is not None:
        cell.update(
            source="upload",
            url=asset.file.url,
            width=asset.width,
            height=asset.height,
            bytes=asset.bytes,
            asset_pk=asset.pk,
            updated=asset.updated_at,
        )
    elif static is not None:
        cell.update(source="static", url=static.url, width=static.width, height=static.height)
    else:
        cell.update(source="")
    return cell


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

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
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
        statics = static_files(self.project.slug)
        open_jobs = TranscodeJob.objects.exclude(status=TranscodeJob.Status.DONE).order_by("-created_at", "-pk")
        screens = self.project.screens.prefetch_related("assets", Prefetch("jobs", queryset=open_jobs)).order_by(
            "section", "position", "pk"
        )
        rows = []
        for screen in screens:
            uploaded = {(asset.device, asset.kind): asset for asset in screen.assets.all()}
            jobs: dict[str, TranscodeJob] = {}
            for job in screen.jobs.all():  # newest first: the first one per device is the one that counts
                jobs.setdefault(job.device, job)
            static = statics.get((screen.section, screen.key), {})
            kinds = KINDS_BY_SECTION[ProjectScreen.Section(screen.section)]
            devices = []
            for device in DEVICES:
                cells = [
                    _cell(kind, uploaded.get((device.key, kind)), static.get((device.key, kind))) for kind in kinds
                ]
                devices.append(
                    {
                        "key": device.key,
                        "size": f"{device.width} × {device.height}",
                        "ratio": f"{device.width} / {device.height}",
                        "cells": cells,
                        "preview": next((c for c in cells if c["source"] and not c["is_video"]), None),
                        "video": next((c for c in cells if c["source"] and c["is_video"]), None),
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

    def job_alerts(self, rows: list[dict[str, Any]]) -> list[dict[str, str]]:
        """One line for the failed conversions and one for those still waiting, when there are any."""
        failed, waiting = [], 0
        for row in rows:
            for device in row["devices"]:
                job = device["job"]
                if job is None:
                    continue
                if job.status == TranscodeJob.Status.FAILED:
                    failed.append(f"{row['screen'].key} · {device['key']}")
                else:
                    waiting += 1
        alerts = []
        if failed:
            alerts.append(
                {"text": f"{len(failed)} video conversion(s) failed: {', '.join(failed)}. Upload the file again."}
            )
        if waiting:
            alerts.append(
                {
                    "text": f"{waiting} video(s) waiting for the media worker or being converted. The page shows them once ready."
                }
            )
        return alerts

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        rows = self.screens(kwargs.get("bound_captions"))
        totals = ScreenAsset.objects.filter(screen__project=self.project).aggregate(n=Count("pk"), weight=Sum("bytes"))
        context.update(
            job_alerts=self.job_alerts(rows),
            max_attempts=TranscodeJob.MAX_ATTEMPTS,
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
            if kind in UPLOADED_VIDEO_KINDS:
                # Converted by the worker, never in this request: the web process has no ffmpeg.
                media_service.enqueue(screen, device, kind, form.cleaned_data["file"], request.user, then=audit)
            else:
                media_service.store(screen, device, kind, form.cleaned_data["file"], then=audit)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            if kind in UPLOADED_VIDEO_KINDS:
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
        fields = CaptionForm.Meta.fields
        before = snapshot(screen, fields)
        form = CaptionForm(request.POST, instance=screen, prefix=f"cap-{screen.pk}")
        if not form.is_valid():
            messages.error(request, "Check the caption: English is required.")
            return self.render_to_response(self.get_context_data(bound_captions={screen.pk: form}))
        if not form.has_changed():
            messages.info(request, "Nothing changed.")
            return HttpResponseRedirect(self._url(f"screen-{screen.pk}"))
        with transaction.atomic():
            form.save()
            record_audit(request, "screen.edit", screen, changes=diff(before, snapshot(screen, fields)))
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
