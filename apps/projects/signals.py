"""Receivers of the projects app, connected in `ProjectsConfig.ready()`."""

from __future__ import annotations

from typing import Any

from django.db.models.signals import post_delete, pre_save

from .models import Project, ScreenAsset, SlugRedirect, TranscodeJob, remove_file_on_commit


def remember_old_slug(sender: type[Project], instance: Project, **kwargs: Any) -> None:
    """Before a slug changes, record the old one so `/projects/<old>/` redirects to the new page."""
    if not instance.pk:
        return
    old = Project.objects.filter(pk=instance.pk).values_list("slug", flat=True).first()
    if old and old != instance.slug:
        SlugRedirect.objects.update_or_create(old_slug=old, defaults={"project": instance})
    # A slug taken back by the project (or reused) is a page again, not a redirect.
    SlugRedirect.objects.filter(old_slug=instance.slug).delete()


def asset_deleted(sender: type[ScreenAsset], instance: ScreenAsset, **kwargs: Any) -> None:
    # Also covers cascades (a screen or a project removed): the row goes, its file follows.
    remove_file_on_commit(instance.file.name)


def job_deleted(sender: type[TranscodeJob], instance: TranscodeJob, **kwargs: Any) -> None:
    remove_file_on_commit(instance.original.name)


def connect() -> None:
    pre_save.connect(remember_old_slug, sender=Project, dispatch_uid="projects-remember-old-slug")
    post_delete.connect(asset_deleted, sender=ScreenAsset, dispatch_uid="projects-screen-asset-file")
    post_delete.connect(job_deleted, sender=TranscodeJob, dispatch_uid="projects-transcode-job-file")
